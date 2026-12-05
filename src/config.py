from pathlib import Path

# Project ka root folder
BASE_DIR = Path(__file__).resolve().parent.parent

# Documents yahan hain
DATA_DIR = BASE_DIR / "data"

# Chunking settings
CHUNK_SIZE = 800
CHUNK_OVERLAP = 150

# Embeddings + Vector DB settings
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
VECTORSTORE_DIR = BASE_DIR / "vectorstore"
COLLECTION_NAME = "my_docs"
TOP_K = 4

# LLM (Ollama, local aur free)
LLM_MODEL = "qwen2.5:3b"
OLLAMA_URL = "http://localhost:11434/api/chat"