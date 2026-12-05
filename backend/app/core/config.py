"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# backend/ directory. Relative paths (env files, SQLite database) are anchored here rather
# than to the process working directory, so the API server, tests, and diagnostic scripts
# started from any directory all read the same configuration and the same database file.
BACKEND_DIR = Path(__file__).resolve().parents[2]


def _resolve_sqlite_url(url: str) -> str:
    """Anchor a relative SQLite file URL (e.g. sqlite:///./changeecho.db) to BACKEND_DIR."""
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        return url
    raw_path = url[len(prefix):]
    if not raw_path or raw_path.startswith(":memory:") or raw_path.startswith("file:"):
        return url
    path_part, sep, query = raw_path.partition("?")
    db_path = Path(path_part)
    if db_path.is_absolute():
        return url
    return f"{prefix}{(BACKEND_DIR / db_path).resolve().as_posix()}{sep}{query}"


class Settings(BaseSettings):
    """Centralized application settings."""

    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR / ".env", BACKEND_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "changeecho-ai"
    APP_ENV: str = "development"
    DEBUG: bool = True
    LOG_LEVEL: str = "INFO"

    BACKEND_HOST: str = "0.0.0.0"
    BACKEND_PORT: int = 8000
    CORS_ORIGINS: List[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    DATABASE_URL: str = "sqlite:///./changeecho.db"

    LLM_PROVIDER: str = "mock"
    LLM_MODEL: str = "gpt-4o-mini"
    LLM_API_KEY: str = ""

    GITHUB_TOKEN: str = ""
    MAX_ZIP_SIZE_MB: int = 50
    MAX_ZIP_UPLOAD_SIZE_MB: int = 50
    MAX_ZIP_ENTRIES: int = 5000
    MAX_ZIP_EXTRACTED_SIZE_MB: int = 250
    MAX_ZIP_COMPRESSION_RATIO: float = 100.0
    ZIP_INGESTION_WORKSPACE_DIR: str = ""
    INGESTION_WORKSPACE_DIR: str = ""
    GIT_CLONE_TIMEOUT_SECONDS: int = 120
    MAX_REPO_FILES: int = 5000
    MAX_FILE_SIZE_BYTES: int = 1_048_576
    MAX_CLONE_SIZE_MB: int = 250
    MAX_DIFF_FILE_SIZE_BYTES: int = 524_288

    SANDBOX_ENABLED: bool = False
    SANDBOX_IMAGE: str = "changeecho-sandbox:latest"
    SANDBOX_TIMEOUT_SECONDS: int = 60
    SANDBOX_MAX_TIMEOUT_SECONDS: int = 300
    SANDBOX_MEMORY_LIMIT: str = "512m"
    SANDBOX_CPU_LIMIT: float = 1.0
    SANDBOX_PID_LIMIT: int = 64
    SANDBOX_MAX_ARTIFACT_BYTES: int = 65_536
    SANDBOX_MAX_WORKSPACE_BYTES: int = 524_288
    SANDBOX_MAX_OUTPUT_BYTES: int = 65_536
    SANDBOX_WORKSPACE_ROOT: str = ""
    SANDBOX_USER: str = "65534:65534"
    SANDBOX_TMPFS_SIZE: str = "64m"
    SANDBOX_CLEANUP_CONTAINERS: bool = True
    DOCKER_BASE_URL: str = ""

    @field_validator("DATABASE_URL", mode="after")
    @classmethod
    def anchor_sqlite_path(cls, value: str) -> str:
        return _resolve_sqlite_url(value)

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | List[str]) -> List[str]:
        origins = (
            [origin.strip() for origin in value.split(",") if origin.strip()]
            if isinstance(value, str)
            else list(value)
        )
        # Never allow wildcard origin when allow_credentials=True in CORSMiddleware
        return [origin for origin in origins if origin != "*"]


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
