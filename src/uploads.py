from pathlib import Path

from src.chunker import chunk_documents
from src.loader import load_file
from src.vector_store import add_chunks, get_collection, session_collection


def ingest_file(path: Path, session_id: str) -> int:
    """Upload hui file ko is user ki apni collection mein daalta hai.

    Wapas: file ke kitne chunks bane.
    """
    docs = load_file(path)  # PDF, DOCX, CSV, TXT, MD

    if not docs:
        raise ValueError("No text found in this file (it may be empty, or a scanned PDF which needs OCR).")

    chunks = chunk_documents(docs)
    name = session_collection(session_id)

    # Same naam ki file dobara upload ho to purane chunks hata do
    try:
        get_collection(name).delete(where={"source": path.name})
    except Exception:
        pass

    add_chunks(chunks, name)
    return len(chunks)