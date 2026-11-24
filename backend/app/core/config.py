"""
Central configuration for the Enterprise Document Intelligence Assistant backend.

All values are loaded from environment variables (via a .env file in local dev,
or real environment variables in production e.g. Render). Nothing secret is
hardcoded. See .env.example for the full list of variables this app expects.
"""
from functools import lru_cache
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # ---- App ----
    APP_NAME: str = "Enterprise Document Intelligence Assistant"
    ENVIRONMENT: str = "development"  # development | production
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"

    # ---- Security / Auth ----
    SECRET_KEY: str  # required - used to sign JWTs
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 8  # 8 hours
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days

    # ---- Database ----
    DATABASE_URL: str  # postgresql+psycopg2://user:pass@host:port/dbname

    # ---- CORS ----
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    # ---- File storage ----
    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_SIZE_MB: int = 25
    ALLOWED_EXTENSIONS: str = "pdf,xlsx,xls,csv"

    # ---- Gemini (AI) ----
    GEMINI_API_KEY: str
    GEMINI_MODEL: str = "gemini-2.5-flash"
    GEMINI_EMBEDDING_MODEL: str = "models/text-embedding-004"

    # ---- Vector store (Chroma, embedded/local) ----
    CHROMA_PERSIST_DIR: str = "./chroma_store"

    # ---- Embeddings ----
    # "local" uses sentence-transformers (free, no API calls).
    # "gemini" uses Gemini's embedding endpoint (also free tier, but uses API quota).
    EMBEDDING_PROVIDER: str = "local"
    LOCAL_EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"

    # ---- Rate limiting ----
    RATE_LIMIT_PER_MINUTE: int = 60
    LOGIN_RATE_LIMIT_PER_MINUTE: int = 10

    # ---- Logging ----
    LOG_LEVEL: str = "INFO"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @field_validator("ALLOWED_EXTENSIONS")
    @classmethod
    def _normalize_extensions(cls, v: str) -> str:
        return v.lower()

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def allowed_extensions_list(self) -> List[str]:
        return [ext.strip().lstrip(".") for ext in self.ALLOWED_EXTENSIONS.split(",") if ext.strip()]


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance — environment is only read once per process."""
    return Settings()


settings = get_settings()
