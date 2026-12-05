from src.loader import load_documents
from src.chunker import chunk_documents
from src.vector_store import rebuild_collection


def main():
    docs = load_documents()
    print(f"Loaded {len(docs)} pages")
    chunks = chunk_documents(docs)
    print(f"Created {len(chunks)} chunks")
    print("Embedding + storing (pehli baar model download hoga, thora waqt lagega)...")
    col = rebuild_collection(chunks)
    print(f"Done. Vector DB mein {col.count()} chunks save ho gaye.")


if __name__ == "__main__":
    main()