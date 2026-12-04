"""Unit tests for historical regression pattern detection."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Analysis, ChangedFile, Repository
from app.db.session import Base
from app.schemas.execution_analytics import HistoricalExecutionRecord
from app.services.regression_pattern_service import detect_regression_patterns


@pytest.fixture()
def db_session(tmp_path: Path) -> Session:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'reg_pat.db'}",
        connect_args={"check_same_thread": False},
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_regression_patterns_correlation_and_unknown_source(db_session: Session) -> None:
    repo = Repository(name="pat-repo", source_type="zip")
    db_session.add(repo)
    db_session.flush()
    a1 = Analysis(repository_id=repo.id, status="completed")
    a2 = Analysis(repository_id=repo.id, status="completed")
    db_session.add_all([a1, a2])
    db_session.flush()
    db_session.add(ChangedFile(analysis_id=a1.id, file_path="app/billing.py", change_type="modified"))
    db_session.add(ChangedFile(analysis_id=a2.id, file_path="app/billing.py", change_type="modified"))
    db_session.commit()

    now = datetime.now(timezone.utc)
    records = [
        HistoricalExecutionRecord(
            execution_id=1,
            analysis_id=a1.id,
            repository_id=repo.id,
            execution_status="completed",
            created_at=now,
            test_results=[
                {"test_name": "test_billing_calc", "status": "failed", "error_message": "AssertionError"},
                {"test_name": "test_mystery", "status": "failed", "error_message": "Error"},
            ],
        ),
        HistoricalExecutionRecord(
            execution_id=2,
            analysis_id=a2.id,
            repository_id=repo.id,
            execution_status="completed",
            created_at=now + timedelta(hours=1),
            test_results=[
                {"test_name": "test_billing_calc", "status": "failed", "error_message": "AssertionError"},
                {"test_name": "test_mystery", "status": "failed", "error_message": "Error"},
            ],
        ),
    ]

    patterns = detect_regression_patterns(db_session, records)
    by_test = {p.affected_tests[0]: p for p in patterns}

    assert "app/billing.py" in by_test["test_billing_calc"].related_source_components
    assert by_test["test_billing_calc"].evidence_strength == "moderate"

    assert by_test["test_mystery"].related_source_components == ["UNKNOWN"]
    assert by_test["test_mystery"].evidence_strength == "UNKNOWN"
