import re
import sys

import chromadb

from src.config import VECTORSTORE_DIR, COLLECTION_NAME, TOP_K
from src.embeddings import embed_texts


def _client():
    return chromadb.PersistentClient(path=str(VECTORSTORE_DIR))


def session_collection(session_id: str) -> str:
    """Har user (browser session) ki apni alag collection."""
    return f"sess-{session_id}"


def get_collection(name: str = COLLECTION_NAME):
    return _client().get_or_create_collection(
        name=name, metadata={"hnsw:space": "cosine"}
    )


def collection_exists(name: str) -> bool:
    try:
        _client().get_collection(name)
        return True
    except Exception:
        return False


def delete_collection(name: str):
    try:
        _client().delete_collection(name)
    except Exception:
        pass


def add_chunks(chunks, name: str = COLLECTION_NAME, batch_size: int = 64):
    """Chunks ko collection mein daalta hai (same id dobara aaye to update ho jati hai)."""
    col = get_collection(name)
    for i in range(0, len(chunks), batch_size):
        batch = chunks[i : i + batch_size]
        texts = [c["text"] for c in batch]
        col.upsert(
            ids=[c["metadata"]["chunk_id"] for c in batch],
            documents=texts,
            embeddings=embed_texts(texts),
            metadatas=[c["metadata"] for c in batch],
        )
    return col


def rebuild_collection(chunks, batch_size=64):
    """Default library: purani collection delete kar ke chunks se nayi banata hai."""
    delete_collection(COLLECTION_NAME)
    col = add_chunks(chunks, COLLECTION_NAME, batch_size)
    print(f"  stored {len(chunks)}/{len(chunks)}")
    return col


def list_sources(name: str):
    """Collection mein kaun kaun si files hain, aur kitne chunks."""
    if not collection_exists(name):
        return {"sources": [], "chunks": 0}
    col = get_collection(name)
    metas = col.get(include=["metadatas"])["metadatas"]
    return {
        "sources": sorted({m["source"] for m in metas}),
        "chunks": len(metas),
    }


def search(query, top_k=TOP_K, name: str = COLLECTION_NAME, source=None):
    """Sawal ke sab se milte julte top_k chunks wapas karta hai (source di ho to sirf us file mein se)."""
    if not collection_exists(name):
        return []
    col = get_collection(name)
    n = min(top_k, col.count())
    if n == 0:
        return []
    where = {"source": source} if source else None
    res = col.query(query_embeddings=embed_texts([query]), n_results=n, where=where)
    hits = []
    for doc, meta, dist in zip(
        res["documents"][0], res["metadatas"][0], res["distances"][0]
    ):
        hits.append({"text": doc, "metadata": meta, "score": round(1 - dist, 3)})
    return hits


def _chunk_order(item):
    meta = item["metadata"]
    m = re.search(r"(\d+)\D*$", str(meta.get("chunk_id", "")))
    return (meta.get("page", 0) or 0, int(m.group(1)) if m else 0)


def get_source_chunks(source, name: str = COLLECTION_NAME):
    """Ek hi file ke saare chunks (page/chunk order mein). Summary ke liye."""
    if not collection_exists(name):
        return []
    res = get_collection(name).get(where={"source": source}, include=["documents", "metadatas"])
    items = [{"text": d, "metadata": m, "score": None} for d, m in zip(res["documents"], res["metadatas"])]
    items.sort(key=_chunk_order)
    return items


if __name__ == "__main__":
    query = " ".join(sys.argv[1:]) or "test"
    for h in search(query):
        print("-" * 60)
        print(h["metadata"]["source"], "page", h["metadata"]["page"], "score", h["score"])
        print(h["text"][:300])