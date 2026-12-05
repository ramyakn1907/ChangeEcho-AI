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


def _ensure_sqlite_table_columns(table_name: str, expected_columns: dict[str, str]) -> None:
    """Add missing columns to an existing SQLite table without destructive migrations."""
    with engine.begin() as conn:
        rows = conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
        existing = {row[1] for row in rows}
        for col_name, col_def in expected_columns.items():
            if col_name not in existing:
                conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))


def _ensure_sqlite_schema_updates() -> None:
    """Ensure new columns exist on SQLite tables created in earlier milestones."""
    if not settings.DATABASE_URL.startswith("sqlite"):
        return

    _ensure_sqlite_table_columns(
        "repositories",
        {
            "ingestion_status": "VARCHAR(32) NOT NULL DEFAULT 'pending'",
            "last_ingested_at": "DATETIME",
            "ingestion_error": "TEXT",
            "ingestion_metadata": "JSON",
        },
    )
    _ensure_sqlite_table_columns(
        "analyses",
        {
            "current_stage": "VARCHAR(64)",
            "progress_percentage": "FLOAT NOT NULL DEFAULT 0.0",
            "retry_count": "INTEGER NOT NULL DEFAULT 0",
            "pipeline_state_json": "JSON",
            "diff_metadata": "JSON",
        },
    )
    _ensure_sqlite_table_columns(
        "changed_files",
        {
            "previous_file_path": "VARCHAR(1024)",
            "added_lines": "INTEGER NOT NULL DEFAULT 0",
            "deleted_lines": "INTEGER NOT NULL DEFAULT 0",
            "diff_summary": "TEXT",
            "diff_metadata": "JSON",
        },
    )
    _ensure_sqlite_table_columns(
        "changed_symbols",
        {
            "symbol_change_type": "VARCHAR(32) NOT NULL DEFAULT 'modified'",
            "old_start_line": "INTEGER",
            "old_end_line": "INTEGER",
            "signature_changed": "BOOLEAN NOT NULL DEFAULT 0",
            "old_signature": "TEXT",
            "new_signature": "TEXT",
            "metadata_json": "JSON",
        },
    )
    _ensure_sqlite_table_columns(
        "graph_edges",
        {
            "metadata_json": "JSON",
        },
    )
    _ensure_sqlite_table_columns(
        "evidence_records",
        {
            "finding_id": "INTEGER REFERENCES impact_findings(id) ON DELETE CASCADE",
            "quality_status": "VARCHAR(32)",
            "assessed_confidence": "FLOAT",
            "metadata_json": "JSON",
        },
    )
    _ensure_sqlite_table_columns(
        "impact_findings",
        {
            "origin_node_id": "VARCHAR(512)",
            "affected_node_id": "VARCHAR(512)",
            "affected_file_path": "VARCHAR(1024)",
            "affected_symbol": "VARCHAR(512)",
            "impact_score": "FLOAT NOT NULL DEFAULT 0.0",
            "impact_type": "VARCHAR(32) NOT NULL DEFAULT 'direct'",
            "dependency_distance": "INTEGER NOT NULL DEFAULT 1",
            "impact_path_json": "JSON",
            "evidence_strength": "VARCHAR(32)",
            "evidence_confidence_score": "FLOAT",
            "evidence_assessment_json": "JSON",
            "risk_score": "FLOAT",
            "risk_level": "VARCHAR(32)",
            "risk_assessment_json": "JSON",
            "metadata_json": "JSON",
        },
    )
    _ensure_sqlite_table_columns(
        "test_suggestions",
        {
            "case_identifier": "VARCHAR(64)",
            "source_agent": "VARCHAR(64)",
            "metadata_json": "JSON",
        },
    )
    _ensure_sqlite_table_columns(
        "test_executions",
        {
            # Declared on the TestExecution model since the execution lifecycle milestone but
            # never back-filled here: without them every ORM SELECT on test_executions fails on
            # long-lived databases with "no such column: test_executions.current_stage".
            "current_stage": "VARCHAR(64)",
            "progress_percentage": "FLOAT NOT NULL DEFAULT 0.0",
            "retry_count": "INTEGER NOT NULL DEFAULT 0",
            "pipeline_state_json": "JSON",
            "diff_metadata": "JSON",
            "selected_code_ids_json": "JSON",
            "language": "VARCHAR(32) NOT NULL DEFAULT 'python'",
            "framework": "VARCHAR(32) NOT NULL DEFAULT 'pytest'",
            "explicit_approval": "BOOLEAN NOT NULL DEFAULT 0",
            "approved_by": "VARCHAR(128)",
            "approval_notes": "TEXT",
            "approved_at": "DATETIME",
            "queued_at": "DATETIME",
            "timeout_seconds": "INTEGER NOT NULL DEFAULT 60",
            "max_test_count": "INTEGER NOT NULL DEFAULT 50",
            "execution_summary_json": "JSON",
            "error_details": "TEXT",
            "logs_json": "JSON",
            "execution_metadata_json": "JSON",
            "container_id": "VARCHAR(128)",
            "exit_code": "INTEGER",
            "stdout": "TEXT",
            "stderr": "TEXT",
            "output_truncated": "BOOLEAN NOT NULL DEFAULT 0",
            "timed_out": "BOOLEAN NOT NULL DEFAULT 0",
            "parent_execution_id": "INTEGER REFERENCES test_executions(id) ON DELETE SET NULL",
            "retry_attempt": "INTEGER NOT NULL DEFAULT 0",
            "retry_reason": "TEXT",
        },
    )
    _ensure_sqlite_table_columns(
        "test_results",
        {
            "sanitized_traceback": "TEXT",
            "code_identifier": "VARCHAR(64)",
        },
    )
    _ensure_sqlite_table_columns(
        "analysis_reports",
        {
            "execution_id": "INTEGER REFERENCES test_executions(id) ON DELETE SET NULL",
            "agent_execution_id": "INTEGER REFERENCES agent_executions(id) ON DELETE SET NULL",
            "report_type": "VARCHAR(32) NOT NULL DEFAULT 'analysis'",
            "analysis_mode": "VARCHAR(32) NOT NULL DEFAULT 'deterministic_fallback'",
            "human_review_required": "BOOLEAN NOT NULL DEFAULT 1",
        },
    )


def init_db() -> None:
    """Register all ORM models and create missing database tables."""
    import app.db.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _ensure_sqlite_schema_updates()
