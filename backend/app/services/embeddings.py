"""
Embedding provider abstraction.

Two free options:
- "local" (default): sentence-transformers all-MiniLM-L6-v2, runs on CPU,
  zero API calls, zero cost, works offline. Best default for an MVP since it
  never hits a rate limit no matter how much you index.
- "gemini": Google's free-tier embedding endpoint. Useful if you'd rather not
  ship the ~80MB model file, at the cost of using API quota for every chunk.

The rest of the app only depends on `get_embedder()` returning something with
an `.embed(texts: list[str]) -> list[list[float]]` method, so swapping
providers later doesn't touch any other file.
"""
from functools import lru_cache

from app.core.config import settings
from app.core.logging_config import get_logger

logger = get_logger(__name__)


class LocalEmbedder:
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer  # imported lazily — heavy import

        logger.info("Loading local embedding model '%s' (first call only)...", model_name)
        self._model = SentenceTransformer(model_name)

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self._model.encode(texts, show_progress_bar=False, convert_to_numpy=True)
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
        vectors: list[list[float]] = []
        # Gemini's embed_content takes one string at a time in the stable API;
        # batch in a simple loop. Free tier rate limits make this fine for MVP volumes.
        for text in texts:
            result = self._genai.embed_content(model=self._model_name, content=text)
            vectors.append(result["embedding"])
        return vectors


@lru_cache
def get_embedder():
    if settings.EMBEDDING_PROVIDER == "gemini":
        logger.info("Using Gemini embedding provider: %s", settings.GEMINI_EMBEDDING_MODEL)
        return GeminiEmbedder(settings.GEMINI_API_KEY, settings.GEMINI_EMBEDDING_MODEL)
    logger.info("Using local embedding provider: %s", settings.LOCAL_EMBEDDING_MODEL)
    return LocalEmbedder(settings.LOCAL_EMBEDDING_MODEL)
