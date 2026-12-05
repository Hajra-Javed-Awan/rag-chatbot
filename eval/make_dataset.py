"""Evaluation ke liye sawalon ki list (dataset) khud banata hai.

Har sawal ek asli chunk se banta hai (Ollama likhta hai), aur hum jaante hain ke uska sahi jawab
kis file ke kis page par hai. Phir evaluate_retrieval.py dekhta hai ke search wahi page dhoond paati hai ya nahi.

Chalane ka tareeqa (rag-chatbot folder se, Ollama chal raha ho):
    python -m eval.make_dataset                 # default library (data/ folder) se 20 sawal
    python -m eval.make_dataset --n 30
    python -m eval.make_dataset --list          # kaun kaun si collections hain
    python -m eval.make_dataset --collection sess-abc123...   # kisi user ki uploaded files se
Banne ke baad eval/dataset.json kholkar sawal check/theek kar sakte hain.
"""
import argparse
import json
import random
import re
import sys
from pathlib import Path

from src.config import BASE_DIR, COLLECTION_NAME
from src.generator import FOREIGN_SCRIPT, _ollama
from src.vector_store import _client, collection_exists, get_collection

DATASET = BASE_DIR / "eval" / "dataset.json"

SYSTEM = (
    "You write exam-style questions. Given a passage, write ONE clear question that this passage answers. "
    "The question must make sense on its own (do not say 'in the passage' or 'in the text') and should use "
    "specific terms from the passage. Output only the question, nothing else."
)


def clean_question(text: str) -> str:
    line = (text or "").strip().splitlines()[0] if (text or "").strip() else ""
    line = re.sub(r"^(question|q)\s*[:\-]\s*", "", line, flags=re.I).strip().strip("\"'`").strip()
    return line


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--collection", default=COLLECTION_NAME)
    ap.add_argument("--n", type=int, default=20, help="kitne sawal banane hain")
    ap.add_argument("--list", action="store_true", help="collections ki list dikhao")
    args = ap.parse_args()

    if args.list:
        for c in _client().list_collections():
            name = getattr(c, "name", c)
            print(f"- {name}  ({get_collection(name).count()} chunks)")
        return
    if not collection_exists(args.collection):
        sys.exit(f"Collection '{args.collection}' nahi mili. Pehle documents index karein (ya --list chalayein).")

    data = get_collection(args.collection).get(include=["documents", "metadatas"])
    pool = [(d, m) for d, m in zip(data["documents"], data["metadatas"]) if len(d.strip()) >= 300]
    if not pool:
        sys.exit("Is collection mein kaafi lambe chunks nahi hain.")
    random.Random(42).shuffle(pool)

    items, seen = [], set()
    for text, meta in pool:
        if len(items) >= args.n:
            break
        try:
            q = clean_question(_ollama(
                [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text[:1500]}],
                {"temperature": 0.3, "num_ctx": 2048, "num_predict": 60},
            ))
        except Exception as e:
            sys.exit(f"Ollama se jawab nahi aaya ({e}). Ollama chal raha hai?")
        if len(q) < 10 or not q.endswith("?") or FOREIGN_SCRIPT.search(q) or q.lower() in seen:
            continue
        seen.add(q.lower())
        items.append({"question": q, "source": meta["source"], "page": meta.get("page", 1)})
        print(f"[{len(items)}/{args.n}] {q}  ->  {meta['source']} (page {meta.get('page', 1)})")

    DATASET.parent.mkdir(parents=True, exist_ok=True)
    DATASET.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{len(items)} sawal {DATASET} mein save ho gaye.")


if __name__ == "__main__":
    main()