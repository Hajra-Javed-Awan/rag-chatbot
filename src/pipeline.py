import re
import sys

from src.config import COLLECTION_NAME
from src.generator import detect_language, generate_answer, stream_english_answer
from src.translator import to_english
from src.vector_store import (
    collection_exists, get_collection, get_source_chunks, list_sources, search, session_collection,
)

SUMMARY_CHUNKS = 8  # summary/key points/questions ke liye kitne chunks

# Sawal aur sab se milte chunk ki similarity (0 se 1) is se kam ho to sawal document se
# related nahi mana jata. Bahut zyada "irrelevant" aaye to kam karein (jaise 0.12),
# related sawal bhi reject hon to bhi kam karein; unrelated jawab aaye to barhayen (jaise 0.25).
MIN_RELEVANCE = 0.18

OFF_TOPIC = {
    "english": "This question does not seem to be related to your documents. "
               "Please ask something about the uploaded file.",
    "urdu": "یہ سوال آپ کی دستاویزات سے متعلق نہیں لگتا۔ "
            "براہ کرم اپ لوڈ کی گئی فائل کے بارے میں سوال پوچھیں۔",
}

TASK_PATTERNS = [
    ("questions", r"\b(create|generate|make|write|prepare|give|suggest)\b.{0,25}\bquestions?\b"
                  r"|\bquestions?\b.{0,12}\b(from|based on|about|on)\b.{0,12}\b(this|the)\b"
                  r"|\bsawal(at)?\b.{0,30}\b(bana\w*|bnao|bnain|banaye)\b"),
    ("key_points", r"\bkey\s*points?\b|\btakeaways?\b|\b(main|important|major)\s+points?\b"
                   r"|\bahem\s+(nukat|nukte|baatein|batein)\b|اہم نکات"),
    ("summary", r"\bsummar\w*|\boverview\b|\bgist\b|\bkhulasa\w*|\bmukhtasar\b|خلاصہ|مختصر"),
]
NARROW = re.compile(r"\b(chapter|page|section|paragraph|slide|lecture|unit)\b", re.I)


def detect_task(question: str):
    if NARROW.search(question):
        return None
    for name, pat in TASK_PATTERNS:
        if re.search(pat, question, re.I):
            return name
    return None


def _spread(items, n):
    """Poore document se barabar fasle par n chunks (shuru se akhir tak)."""
    if len(items) <= n:
        return items
    step = (len(items) - 1) / (n - 1)
    return [items[round(i * step)] for i in range(n)]


def _pick_collection(session_id):
    """User ne kuch upload kiya hai to usi mein search, warna default library (data/ folder)."""
    if session_id:
        name = session_collection(session_id)
        if collection_exists(name) and get_collection(name).count() > 0:
            return name
    return COLLECTION_NAME


def _valid_doc(collection, doc):
    """Chuni hui file agar is collection mein maujood hai to wohi, warna None."""
    return doc if doc and doc in list_sources(collection)["sources"] else None


def _overview_chunks(collection, doc):
    """Sirf chuni hui file ke chunks. File na chuni ho aur sirf ek hi file ho to wohi."""
    sources = list_sources(collection)["sources"]
    if doc and doc in sources:
        target = doc
    elif len(sources) == 1:
        target = sources[0]
    else:
        return []
    return _spread(get_source_chunks(target, collection), SUMMARY_CHUNKS)


def _prepare(question, session_id, doc, compare=None):
    """Jawab banane se pehle ka kaam: chunks dhoondna. {"final": ...} ya {"hits", "task", ...} wapas."""
    collection = _pick_collection(session_id)

    # Do files ka muqabla
    if compare:
        sources = list_sources(collection)["sources"]
        if len(compare) == 2 and compare[0] != compare[1] and all(c in sources for c in compare):
            hits = []
            for name in compare:
                hits += _spread(get_source_chunks(name, collection), 4)
            if hits:
                return {"hits": hits, "task": "compare", "q_lang": "english", "search_q": question, "collection": collection}
        return {"final": {"answer": "Please choose two different files to compare.", "sources": [], "contexts": []}}

    # Translation layer: Urdu (script) sawal -> English (search ke liye). Jawab asli zubaan mein aata hai.
    q_lang = detect_language(question)
    search_q = to_english(question, q_lang)

    task = detect_task(question) or detect_task(search_q)
    hits = _overview_chunks(collection, doc) if task else []
    if not hits:
        task = None
        # Koi file chuni hui ho to sirf usi mein se jawab (purani uploaded files mix nahi hongi)
        scope = _valid_doc(collection, doc)
        hits = search(search_q, name=collection, source=scope) if scope else []
        if not hits:
            hits = search(search_q, name=collection)

    if not hits:
        return {"final": {
            "answer": "No document is available yet. Please upload your PDF using the panel on the left.",
            "sources": [],
            "contexts": [],
        }}

    # Irrelevant sawal: sab se milta chunk bhi kam similar ho to LLM chalaye baghair seedha message do
    if not task:
        best = max((h["score"] for h in hits if h.get("score") is not None), default=1)
        print(f"[relevance] best score {best} (limit {MIN_RELEVANCE}) for: {search_q}")
        if best < MIN_RELEVANCE:
            return {"final": {"answer": OFF_TOPIC[q_lang], "sources": [], "contexts": [], "search_query": search_q}}

    return {"hits": hits, "task": task, "q_lang": q_lang, "search_q": search_q, "collection": collection}


def _build_sources(hits, collection):
    """Sources ki list: duplicate nahi, aur sahi label.

    PDF: asli page number ("page 3"). Baaki files (DOCX, TXT, CSV, MD) mein asli page nahi hota,
    is liye "Part N" (N = file ke andar us chunk ki position). Ek hi jagah ke chunks ek entry mein jur jate hain.
    """
    order = {}  # file -> us ke chunks ka text (document ke order mein)

    def part_of(h):
        src = h["metadata"]["source"]
        if src not in order:
            order[src] = [c["text"] for c in get_source_chunks(src, collection)] if collection else []
        try:
            return order[src].index(h["text"]) + 1
        except ValueError:
            return None

    groups = {}
    for h in hits:
        m = h["metadata"]
        src = m["source"]
        if src.lower().endswith(".pdf"):
            page = m.get("page")
            key, label = (src, "page", page), (f"page {page}" if page else "")
        else:
            page = None
            part = part_of(h)
            key, label = ((src, "part", part), f"Part {part}") if part else ((src, "text", h["text"]), "")
        if key in groups:
            if h["text"] not in groups[key]["texts"]:
                groups[key]["texts"].append(h["text"])
        else:
            groups[key] = {"source": src, "page": page, "label": label, "texts": [h["text"]]}
    return [
        {"source": g["source"], "page": g["page"], "label": g["label"], "text": "\n\n...\n\n".join(g["texts"])}
        for g in groups.values()
    ]


def _result(answer, hits, search_q, collection=None):
    return {
        "answer": answer,
        "sources": _build_sources(hits, collection),
        "contexts": [h["text"] for h in hits],
        "search_query": search_q,
    }


def ask(question: str, session_id: str | None = None, lang: str | None = None,
        doc: str | None = None, compare: list | None = None):
    """Poora jawab ek saath (bina streaming)."""
    prep = _prepare(question, session_id, doc, compare)
    if "final" in prep:
        return prep["final"]
    answer = generate_answer(question, prep["hits"], prep["q_lang"], prep["task"], prep["search_q"])
    return _result(answer, prep["hits"], prep["search_q"], prep["collection"])


def ask_stream(question: str, session_id: str | None = None, doc: str | None = None, compare: list | None = None):
    """Jawab lafz ba lafz. Events: token / replace / done (done mein poora result hota hai)."""
    prep = _prepare(question, session_id, doc, compare)
    if "final" in prep:
        yield {"type": "done", "result": prep["final"]}
        return
    hits, search_q = prep["hits"], prep["search_q"]
    if prep["q_lang"] != "english":
        # Urdu jawab ko pehle tarjuma karna parta hai, is liye wo ek saath aata hai
        answer = generate_answer(question, hits, prep["q_lang"], prep["task"], search_q)
        yield {"type": "done", "result": _result(answer, hits, search_q, prep["collection"])}
        return
    answer = ""
    for ev in stream_english_answer(question, hits, prep["task"], search_q):
        if ev["type"] == "end":
            answer = ev["answer"]
        else:
            yield ev
    yield {"type": "done", "result": _result(answer, hits, search_q, prep["collection"])}


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "Yeh document kis baare mein hai?"
    result = ask(q)
    print(result["answer"])
    print("\nSources:")
    for s in result["sources"]:
        print(f"- {s['source']} (page {s['page']})")