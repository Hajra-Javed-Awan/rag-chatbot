"""Search (retrieval) kitni sahi hai, ye naapta hai aur nateeja dashboard ke Evaluation tab mein dikhata hai.

Metrics:
  hit_rate         sahi file AUR sahi page top-k chunks mein mila (0 se 1)
  source_hit_rate  sahi file top-k mein mili
  mrr              sahi chunk jitna upar, utna behtar score (1 = hamesha sab se upar)

Chalane ka tareeqa (pehle `python -m eval.make_dataset` chala len):
    python -m eval.evaluate_retrieval                  # top_k = config wala
    python -m eval.evaluate_retrieval --top-k 1 3 5    # 3 experiments ek saath (dashboard par muqabla)
    python -m eval.evaluate_retrieval --collection sess-abc123...
Nateeja eval/results/metrics.csv mein save hota hai; browser mein Evaluation tab kholein.
"""
import argparse
import csv
import json
import sys

from src.config import BASE_DIR, CHUNK_SIZE, COLLECTION_NAME, TOP_K
from src.vector_store import collection_exists, search

DATASET = BASE_DIR / "eval" / "dataset.json"
RESULTS = BASE_DIR / "eval" / "results" / "metrics.csv"
FIELDS = ["experiment", "chunk_size", "top_k", "hit_rate", "source_hit_rate", "mrr"]


def evaluate(items, top_k, collection):
    page_hits = source_hits = 0
    rr_sum = 0.0
    for it in items:
        hits = search(it["question"], top_k=top_k, name=collection)
        src_rank = page_rank = None
        for rank, h in enumerate(hits, start=1):
            m = h["metadata"]
            if m["source"] == it["source"]:
                src_rank = src_rank or rank
                if m.get("page") == it.get("page") and page_rank is None:
                    page_rank = rank
        source_hits += src_rank is not None
        page_hits += page_rank is not None
        rr_sum += 1 / page_rank if page_rank else 0
    n = len(items)
    return {"hit_rate": page_hits / n, "source_hit_rate": source_hits / n, "mrr": rr_sum / n}


def save_rows(new_rows):
    """metrics.csv mein rows jodta hai (same naam ka experiment dobara chale to purani row badal deta hai)."""
    rows = []
    if RESULTS.exists():
        with open(RESULTS, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames == FIELDS:
                rows = list(reader)
            else:  # purani file ka format alag tha: backup rakh lo
                f.close()
                RESULTS.replace(RESULTS.with_name("metrics_old.csv"))
    names = {r["experiment"] for r in new_rows}
    rows = [r for r in rows if r["experiment"] not in names] + new_rows
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    with open(RESULTS, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--collection", default=COLLECTION_NAME)
    ap.add_argument("--top-k", type=int, nargs="+", default=[TOP_K])
    ap.add_argument("--dataset", default=str(DATASET))
    args = ap.parse_args()

    try:
        items = json.loads(open(args.dataset, encoding="utf-8").read())
    except FileNotFoundError:
        sys.exit("eval/dataset.json nahi mili. Pehle ye chalayein: python -m eval.make_dataset")
    if not items:
        sys.exit("dataset khali hai.")
    if not collection_exists(args.collection):
        sys.exit(f"Collection '{args.collection}' nahi mili.")

    out = []
    for k in args.top_k:
        m = evaluate(items, k, args.collection)
        row = {"experiment": f"top{k}", "chunk_size": CHUNK_SIZE, "top_k": k,
               **{key: round(val, 3) for key, val in m.items()}}
        out.append(row)
        print(f"top_k={k}: hit_rate={row['hit_rate']}  source_hit_rate={row['source_hit_rate']}  mrr={row['mrr']}  ({len(items)} sawal)")
    save_rows(out)
    print(f"\nNateeja {RESULTS} mein save ho gaya. Browser mein Evaluation tab kholein.")


if __name__ == "__main__":
    main()