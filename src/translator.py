"""Translation layer: Urdu (Urdu script) sawal ko search ke liye English mein badalta hai.

Documents aksar English mein hote hain aur embedding model (all-MiniLM-L6-v2) English ka hai,
is liye Urdu script wala sawal seedha search karne se galat pages milte hain.
Yahan sawal pehle English mein convert hota hai, phir usi se document mein search hota hai.
Jawab phir bhi user ki apni zubaan mein diya jata hai (generator.py).
"""
import re

import requests

from src.config import LLM_MODEL, OLLAMA_URL
from src.generator import FOREIGN_SCRIPT, detect_language

SYSTEM = (
    "You translate a user's question from Urdu into English for a document search engine. "
    "Output ONLY the English question on one line. Do not answer it. Do not explain. "
    "Keep technical terms, names and file names exactly as written. Example:\n"
    "سمیلیرٹی کیا ہے؟ -> What is similarity?"
)


def _clean(text: str) -> str:
    line = (text or "").strip().splitlines()[0] if (text or "").strip() else ""
    line = re.sub(r"^(english|translation|question)\s*[:\-]\s*", "", line, flags=re.I)
    return line.strip().strip("\"'`").strip()


def to_english(question: str, lang: str | None = None) -> str:
    """Urdu sawal ka English version. English ho ya masla aaye to sawal wahi wapas."""
    lang = lang or detect_language(question)
    if lang == "english":
        return question
    payload = {
        "model": LLM_MODEL,
        "stream": False,
        "options": {"temperature": 0, "num_ctx": 1024, "num_predict": 80},
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": question},
        ],
    }
    try:
        resp = requests.post(OLLAMA_URL, json=payload, timeout=60)
        resp.raise_for_status()
        eng = _clean(resp.json()["message"]["content"])
    except Exception:
        return question
    # Bekar nateeja (khali, bohat lamba, ya ab bhi Urdu script) ho to asal sawal hi use karo
    if not eng or len(eng) > 300 or re.search(r"[؀-ۿ]", eng) or FOREIGN_SCRIPT.search(eng):
        return question
    return eng