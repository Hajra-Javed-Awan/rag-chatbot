from sentence_transformers import SentenceTransformer
from src.config import EMBEDDING_MODEL

_model = None


def get_model():
    """Model sirf ek baar load hota hai (baar baar load karna slow hai)."""
    global _model
    if _model is None:
        _model = SentenceTransformer(EMBEDDING_MODEL)
    return _model


def embed_texts(texts):
    """Texts ki list ko vectors ki list mein badalta hai."""
    vectors = get_model().encode(
        texts, show_progress_bar=False, normalize_embeddings=True
    )
    return vectors.tolist()