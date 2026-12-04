"""SQLAlchemy database engine and session management."""

from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()

connect_args = (
    {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}
)

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Base class for SQLAlchemy ORM models."""


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_connection() -> bool:
    """Verify database connectivity with a lightweight query."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def _ensure_sqlite_repository_columns() -> None:
    """Add new Repository ingestion columns on existing SQLite databases without migrations."""
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    expected_columns = {
        "ingestion_status": "VARCHAR(32) NOT NULL DEFAULT 'pending'",
        "last_ingested_at": "DATETIME",
        "ingestion_error": "TEXT",
        "ingestion_metadata": "JSON",
    }
    with engine.begin() as conn:
        rows = conn.execute(text("PRAGMA table_info(repositories)")).fetchall()
        existing = {row[1] for row in rows}
        for col_name, col_def in expected_columns.items():
            if col_name not in existing:
                conn.execute(text(f"ALTER TABLE repositories ADD COLUMN {col_name} {col_def}"))


def init_db() -> None:
    """Register all ORM models and create missing database tables."""
    import app.db.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _ensure_sqlite_repository_columns()
