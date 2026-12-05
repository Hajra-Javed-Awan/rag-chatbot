from langchain_text_splitters import RecursiveCharacterTextSplitter
from src.config import CHUNK_SIZE, CHUNK_OVERLAP
from src.loader import load_documents


def chunk_documents(docs):
    """Har document (page) ko chhote chunks mein todta hai.
    Metadata (file ka naam, page number) har chunk ke saath rehta hai."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    chunks = []
    for doc in docs:
        for i, piece in enumerate(splitter.split_text(doc["text"])):
            meta = dict(doc["metadata"])
            meta["chunk_id"] = f"{meta['source']}-p{meta['page']}-c{i}"
            chunks.append({"text": piece, "metadata": meta})
    return chunks


if __name__ == "__main__":
    docs = load_documents()
    chunks = chunk_documents(docs)
    avg_len = sum(len(c["text"]) for c in chunks) // max(len(chunks), 1)
    print(f"Documents (pages): {len(docs)}")
    print(f"Total chunks: {len(chunks)}")
    print(f"Average chunk length: {avg_len} characters")
    print("-" * 50)
    print(chunks[0]["metadata"])
    print(chunks[0]["text"][:300])