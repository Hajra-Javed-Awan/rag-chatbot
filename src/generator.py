import json
import re

import requests

from src.config import LLM_MODEL, OLLAMA_URL

URDU_SCRIPT = re.compile(r"[؀-ۿ]")
# Chinese / Japanese / Korean / Russian / Hindi / Thai: qwen model kabhi beech mein inmein likhne lagta hai
FOREIGN_SCRIPT = re.compile(r"[\u0400-\u04FF\u0900-\u0EFF\u1100-\u11FF\u2E80-\u9FFF\uAC00-\uD7AF\uF900-\uFAFF]")


def detect_language(text: str) -> str:
    """'urdu' (Urdu script mein likha sawal) ya 'english' wapas karta hai."""
    return "urdu" if URDU_SCRIPT.search(text) else "english"


LANG_RULES = {
    "english": "Write the answer in English.",
    "urdu": (
        "Write the ENTIRE answer in Urdu using Urdu script (اردو). "
        "Keep names, numbers and technical terms exactly as they appear in the context."
    ),
}

NOT_FOUND = {
    "english": "I could not find this in the documents.",
    "urdu": "مجھے یہ جواب دستاویزات میں نہیں ملا۔",
}

FALLBACK_NOTE = {
    "english": "(The LLM is not connected, so here are the most relevant passages from your documents:)",
    "urdu": "(LLM منسلک نہیں ہے، اس لیے آپ کی دستاویزات کے سب سے متعلقہ حصے یہ ہیں:)",
}


TASK_RULES = {
    "summary": "Write a summary of the whole document using the excerpts. Answer in only 3-4 lines. Do not repeat the same sentence.",
    "key_points": "List the 5 most important points of the document as a numbered list, one short line each. Do not repeat any point.",
    "compare": (
        "Compare the two documents named in the question. Excerpts from both are given with their file names. "
        "First write one short line on what they have in common. Then write 3 bullet points on the main "
        "differences, each saying which file it is about. Do not repeat any point."
    ),
    "questions": "Write exactly 5 different questions that this document can answer, as a numbered list. Write only the questions. Do not repeat any question.",
}


def build_system_prompt(lang: str, task=None) -> str:
    if task in TASK_RULES:
        return (
            "You are a helpful assistant. "
            + ("The excerpts below come from TWO documents, labelled with their file names. "
               if task == "compare" else "The excerpts below come from ONE document, in order. ")
            + "Use only them. Do not make things up. "
            + TASK_RULES[task] + " " + LANG_RULES[lang]
        )
    return (
        "You are a helpful assistant that answers questions ONLY using the provided context. "
        "The context may be in English even when the question is not. "
        f"If the answer is not in the context, reply exactly: \"{NOT_FOUND[lang]}\" "
        "Do not make things up. Keep the answer short and clear. "
        "Never use Chinese or any other script. "
        + LANG_RULES[lang]
    )


def build_context(hits):
    parts = []
    for i, h in enumerate(hits, start=1):
        m = h["metadata"]
        parts.append(f"[{i}] ({m['source']}, page {m['page']})\n{h['text']}")
    return "\n\n".join(parts)


def extractive_answer(hits, lang="english"):
    """LLM na chale to sab se relevant chunks seedha dikha deta hai."""
    lines = [FALLBACK_NOTE[lang], ""]
    for h in hits[:2]:
        m = h["metadata"]
        lines.append(f"[{m['source']}, page {m['page']}]")
        lines.append(h["text"].strip())
        lines.append("")
    return "\n".join(lines)


def _ollama(messages, options):
    payload = {"model": LLM_MODEL, "stream": False, "options": options, "messages": messages}
    resp = requests.post(OLLAMA_URL, json=payload, timeout=300)
    resp.raise_for_status()
    return resp.json()["message"]["content"]


# True: Urdu jawab ke neeche asli English jawab bhi dikhao (English jawab hamesha accurate hota hai).
# False: sirf tarjuma dikhao.
SHOW_ENGLISH_TOO = True

ENGLISH_LABEL = {
    "urdu": "انگریزی جواب (اصل):",
}

TRANSLATE_FAIL = {
    "urdu": "(اردو ترجمہ نہیں ہو سکا، اس لیے انگریزی جواب:)",
}

TRANSLATE_SYSTEM = {
    "urdu": (
        "You translate English text into simple, correct Urdu written in Urdu script. "
        "Keep technical terms, names, file names and numbers in English letters. "
        "Translate faithfully: do not add, remove or change any information. "
        "Output only the translation."
    ),
}

TRANSLATE_EXAMPLES = {
    "urdu": [
        ("The cat is sleeping on the sofa.",
         "بلی صوفے پر سو رہی ہے۔"),
    ],
}


def _looks_right(text, lang):
    """Urdu tarjume ki jaanch: Urdu script mein ho, Chinese wagaira na ho, misaal ki copy na ho."""
    if not text.strip() or FOREIGN_SCRIPT.search(text):
        return False
    # Chhota model kabhi misaal ka tarjuma hi copy kar deta hai: aisa jawab rad karo
    if any(tr.lower() in text.lower() for _, tr in TRANSLATE_EXAMPLES[lang]):
        return False
    return len(URDU_SCRIPT.findall(text)) >= max(3, len(text) // 6)


def translate_answer(english_text, lang):
    """English jawab ko Urdu mein badalta hai. Na ho sake to None."""
    msgs = [{"role": "system", "content": TRANSLATE_SYSTEM[lang]}]
    for en, tr in TRANSLATE_EXAMPLES[lang]:
        msgs += [{"role": "user", "content": f"Translate this text:\n\n{en}"}, {"role": "assistant", "content": tr}]
    msgs.append({"role": "user", "content": f"Translate this text:\n\n{english_text}"})
    for temp in (0.1, 0.4):  # pehli koshish sakht, doosri thodi alag
        try:
            out = _ollama(msgs, {"temperature": temp, "num_ctx": 4096, "repeat_penalty": 1.1}).strip()
        except Exception:
            return None
        if _looks_right(out, lang) and 0.4 <= len(out) / max(len(english_text), 1) <= 2.5:
            return out
    return None


def _build_messages(question, hits, task, english_question):
    """Ollama ke liye messages + options (English mein jawab ke liye)."""
    asked = english_question or question
    rule = LANG_RULES["english"]
    if task in TASK_RULES:
        rule = TASK_RULES[task] + " " + rule
    user_msg = (
        f"Context:\n{build_context(hits)}\n\n"
        f"Question: {asked}\n\n"
        f"Instruction: {rule}"
    )
    options = {"temperature": 0.2, "num_ctx": 4096, "repeat_penalty": 1.15 if task else 1.1}
    if task:
        options["num_predict"] = 400
    messages = [
        {"role": "system", "content": build_system_prompt("english", task)},
        {"role": "user", "content": user_msg},
    ]
    return messages, options


def _finish(english, lang):
    """English jawab ko user ki zubaan mein tayyar karta hai (English ho to wahi)."""
    if lang == "english":
        return english
    if english.rstrip(". ") == NOT_FOUND["english"].rstrip("."):
        return NOT_FOUND[lang]
    translated = translate_answer(english, lang)
    if not translated:
        return TRANSLATE_FAIL[lang] + "\n\n" + english
    if SHOW_ENGLISH_TOO:
        return translated + "\n\n" + ENGLISH_LABEL[lang] + "\n" + english
    return translated


def generate_answer(question, hits, lang=None, task=None, english_question=None):
    """Pehle English mein jawab banata hai (chhota model English mein sab se behtar hai),
    phir sawal Urdu script mein ho to Urdu mein tarjuma karta hai."""
    # Jawab ki zubaan hamesha asli sawal ke text se tay hoti hai (dropdown ignore)
    if lang not in LANG_RULES:
        lang = detect_language(question)
    messages, options = _build_messages(question, hits, task, english_question)
    try:
        english = _ollama(messages, options).strip()
        if FOREIGN_SCRIPT.search(english):  # beech mein Chinese wagaira aa gaya: sakht hukum ke saath dobara
            messages[0]["content"] += " Reply ONLY in English letters. Chinese characters are forbidden."
            english = _ollama(messages, {**options, "temperature": 0}).strip()
            if FOREIGN_SCRIPT.search(english):
                return extractive_answer(hits, lang)
    except Exception:
        return extractive_answer(hits, lang)
    return _finish(english, lang)


def stream_english_answer(question, hits, task=None, english_question=None):
    """Jawab ko lafz ba lafz (streaming) bhejta hai.

    Events (dict): {"type": "token", "text"}, {"type": "replace", "text"} (poora text badal do),
    aakhir mein {"type": "end", "answer"}.
    """
    messages, options = _build_messages(question, hits, task, english_question)
    payload = {"model": LLM_MODEL, "stream": True, "options": options, "messages": messages}
    parts = []
    try:
        with requests.post(OLLAMA_URL, json=payload, stream=True, timeout=300) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line:
                    continue
                chunk = json.loads(line)
                tok = (chunk.get("message") or {}).get("content", "")
                if tok:
                    parts.append(tok)
                    yield {"type": "token", "text": tok}
                if chunk.get("done"):
                    break
    except Exception:
        if not parts:  # Ollama chala hi nahi: document ke hisse seedha dikha do
            text = extractive_answer(hits, "english")
            yield {"type": "replace", "text": text}
            yield {"type": "end", "answer": text}
            return
    text = "".join(parts).strip()
    if FOREIGN_SCRIPT.search(text):  # Chinese wagaira aa gaya: sakht hukum ke saath dobara (bina streaming)
        try:
            messages[0]["content"] += " Reply ONLY in English letters. Chinese characters are forbidden."
            text = _ollama(messages, {**options, "temperature": 0}).strip()
        except Exception:
            text = ""
        if not text or FOREIGN_SCRIPT.search(text):
            text = extractive_answer(hits, "english")
        yield {"type": "replace", "text": text}
    yield {"type": "end", "answer": text}