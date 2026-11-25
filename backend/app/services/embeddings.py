"""
Embedding providers. Everything else only needs `get_embedder().embed(texts)`.

- local:   sentence-transformers all-MiniLM-L6-v2 on CPU. Free, offline, default.
- gemini:  Gemini embedding API. Smaller deploy, but spends API quota.
- hashing: feature-hashed bag of words. No model download; used in tests and
           CI where the point is exercising the pipeline, not semantic quality.
"""
import hashlib
import math
import re
from functools import lru_cache

from app.core.config import settings
from app.core.logging_config import get_logger

logger = get_logger(__name__)


class LocalEmbedder:
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer  # heavy import, keep lazy

        logger.info("Loading embedding model %s", model_name)
        self._model = SentenceTransformer(model_name)

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self._model.encode(
            texts, batch_size=128, show_progress_bar=False, convert_to_numpy=True, normalize_embeddings=True
        )
        return vectors.tolist()


class GeminiEmbedder:
    def __init__(self, api_key: str, model_name: str) -> None:
        import google.generativeai as genai

        genai.configure(api_key=api_key)
        self._genai = genai
        self._model_name = model_name

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        out: list[list[float]] = []
        for start in range(0, len(texts), 100):  # API accepts up to 100 per call
            batch = texts[start : start + 100]
            result = self._genai.embed_content(model=self._model_name, content=batch)
            out.extend(result["embedding"])
        return out


class HashingEmbedder:
    _TOKEN = re.compile(r"[a-z0-9]+")

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            vec = [0.0] * self.dim
            for tok in self._TOKEN.findall(text.lower()):
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                vec[h % self.dim] += 1.0 if (h >> 8) & 1 else -1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors


@lru_cache
def get_embedder():
    provider = settings.EMBEDDING_PROVIDER
    if provider == "gemini":
        if not settings.GEMINI_API_KEY:
            raise RuntimeError("EMBEDDING_PROVIDER=gemini needs GEMINI_API_KEY")
        return GeminiEmbedder(settings.GEMINI_API_KEY, settings.GEMINI_EMBEDDING_MODEL)
    if provider == "hashing":
        return HashingEmbedder()
    return LocalEmbedder(settings.LOCAL_EMBEDDING_MODEL)
