"""
App settings, loaded from environment variables (or backend/.env locally).
See .env.example for the full list.
"""
from functools import lru_cache
from typing import List

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # app
    APP_NAME: str = "Intellidoc"
    ENVIRONMENT: str = "development"  # development | production | test
    API_V1_PREFIX: str = "/api/v1"

    # auth
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7

    # database
    DATABASE_URL: str

    # cors
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    # uploads
    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_SIZE_MB: int = 25
    ALLOWED_EXTENSIONS: str = "pdf,xlsx,xls,csv"

    # gemini - optional. Without a key the app still works: answers fall back
    # to an extractive summary of the matched records.
    GEMINI_API_KEY: str | None = None
    GEMINI_MODEL: str = "gemini-2.5-flash"
    GEMINI_EMBEDDING_MODEL: str = "models/text-embedding-004"
    LLM_TIMEOUT_SECONDS: int = 30

    # vector store
    CHROMA_PERSIST_DIR: str = "./chroma_store"

    # embeddings: local (sentence-transformers) | gemini | hashing (offline/tests)
    EMBEDDING_PROVIDER: str = "local"
    LOCAL_EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"

    # retrieval tuning
    RETRIEVAL_TOP_K: int = 8
    # cosine similarity below which a vector-only hit is treated as noise
    RETRIEVAL_MIN_SIMILARITY: float = 0.35

    # rate limiting
    RATE_LIMIT_PER_MINUTE: int = 60
    LOGIN_RATE_LIMIT_PER_MINUTE: int = 10
    # only trust X-Forwarded-For when running behind a proxy you control
    TRUST_PROXY_HEADERS: bool = False

    LOG_LEVEL: str = "INFO"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @field_validator("ALLOWED_EXTENSIONS")
    @classmethod
    def _normalize_extensions(cls, v: str) -> str:
        return v.lower()

    @field_validator("DATABASE_URL")
    @classmethod
    def _fix_render_scheme(cls, v: str) -> str:
        # Render/Heroku hand out postgres:// URLs, SQLAlchemy wants the driver spelled out
        if v.startswith("postgres://"):
            return "postgresql+psycopg2://" + v[len("postgres://"):]
        return v

    @model_validator(mode="after")
    def _check_production_secrets(self):
        if self.ENVIRONMENT == "production" and len(self.SECRET_KEY) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters in production")
        return self

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def allowed_extensions_list(self) -> List[str]:
        return [e.strip().lstrip(".") for e in self.ALLOWED_EXTENSIONS.split(",") if e.strip()]

    @property
    def llm_enabled(self) -> bool:
        return bool(self.GEMINI_API_KEY)

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
