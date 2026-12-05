"""MCQ Test Mode: chuni hui PDF se 10 multiple-choice sawal banata hai."""
import json
import random
import re

import requests

from src.config import LLM_MODEL, OLLAMA_URL
from src.pipeline import _pick_collection, _spread
from src.vector_store import get_source_chunks, list_sources

N_QUESTIONS = 10
PER_CALL = 3          # ek LLM call mein kitne sawal maange jayen
MAX_CALLS = 8         # is se zyada calls nahi (chhota model kabhi kam sawal deta hai)

SCHEMA = {
    "type": "object",
    "properties": {
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "options": {"type": "array", "items": {"type": "string"}},
                    "answer": {"type": "string", "enum": ["A", "B", "C", "D"]},
                },
                "required": ["question", "options", "answer"],
            },
        }
    },
    "required": ["questions"],
}

SYSTEM = (
    "You write multiple-choice questions for a student, using ONLY the given text. "
    "Each question has exactly 4 options and exactly ONE correct answer. "
    "The other 3 options must be believable but clearly wrong. "
    "Do not repeat questions. Write in English. "
    'Reply as JSON: {"questions":[{"question":"...","options":["...","...","...","..."],"answer":"A"}]} '
    "where answer is the letter (A, B, C or D) of the correct option."
)


class McqError(Exception):
    pass


def _call_llm(text, count):
    user = f"Text:\n{text}\n\nWrite {count} different multiple-choice questions from this text."
    payload = {
        "model": LLM_MODEL,
        "stream": False,
        "format": SCHEMA,
        "options": {"temperature": 0.4, "num_ctx": 4096, "num_predict": 900},
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
    }
    try:
        resp = requests.post(OLLAMA_URL, json=payload, timeout=300)
        if resp.status_code == 400:  # purana Ollama schema nahi samajhta: simple JSON mode
            payload["format"] = "json"
            resp = requests.post(OLLAMA_URL, json=payload, timeout=300)
        resp.raise_for_status()
        return resp.json()["message"]["content"]
    except Exception as e:
        raise McqError("Could not reach the AI model (Ollama). Make sure Ollama is running.") from e


def _parse(raw):
    """Model ke JSON se sirf theek (4 alag options, sahi answer) sawal nikalo."""
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    items = data.get("questions") if isinstance(data, dict) else data
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        q = str(it.get("question", "")).strip()
        opts = it.get("options")
        ans = str(it.get("answer", "")).strip().upper()[:1]
        if not q or not isinstance(opts, list) or len(opts) != 4 or ans not in "ABCD" or not ans:
            continue
        opts = [re.sub(r"^\s*[A-Da-d][\).:]\s+", "", str(o)).strip() for o in opts]
        if any(not o for o in opts) or len({o.lower() for o in opts}) != 4:
            continue
        out.append({"question": q, "options": opts, "answer": "ABCD".index(ans)})
    return out


def _shuffle(q):
    """Chhote model ka jawab aksar 'A' hota hai, is liye options mila do."""
    correct = q["options"][q["answer"]]
    opts = q["options"][:]
    random.shuffle(opts)
    return {"question": q["question"], "options": opts, "answer": "ABCD"[opts.index(correct)]}


def pick_doc(session_id, doc):
    collection = _pick_collection(session_id)
    sources = list_sources(collection)["sources"]
    if doc and doc in sources:
        return collection, doc
    if len(sources) == 1:
        return collection, sources[0]
    return collection, None


def generate_mcqs(session_id, doc, n=N_QUESTIONS):
    collection, target = pick_doc(session_id, doc)
    if not target:
        raise McqError("Please upload a PDF first")
    chunks = get_source_chunks(target, collection)
    if not chunks:
        raise McqError("Please upload a PDF first")

    picks = _spread(chunks, MAX_CALLS)
    questions, seen = [], set()
    for i, c in enumerate(picks):
        if len(questions) >= n:
            break
        nxt = chunks[min(chunks.index(c) + 1, len(chunks) - 1)]
        text = c["text"] if nxt is c else c["text"] + "\n\n" + nxt["text"]
        for q in _parse(_call_llm(text, PER_CALL)):
            key = q["question"].lower()
            if key not in seen and len(questions) < n:
                seen.add(key)
                questions.append(_shuffle(q))
    if not questions:
        raise McqError("The AI could not make questions from this file. Please try again.")
    return target, questions