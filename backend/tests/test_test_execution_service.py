"""Unit tests for Test Execution Orchestration Service, state transitions, and no-execution guarantee."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Analysis, GeneratedTestCodeRecord, Repository, TestExecution, TestResult
from app.db.session import Base
from app.schemas.test_execution import (
    TestExecutionRequest,
    TestExecutionStatus,
    TestExecutionSummary,
)
from app.services.test_execution_service import (
    ExecutionNotFoundError,
    InvalidExecutionTransitionError,
    cancel_execution,
    create_execution_request,
    get_execution_by_id,
    get_execution_results,
    list_executions_for_analysis,
    record_execution_error,
    record_execution_summary,
    transition_execution_state,
)


@pytest.fixture()
def db_session(tmp_path: Path) -> Session:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'exec_svc.db'}",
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


def _seed(db: Session, *, source_code: str = "def test_one():\n    assert 1 == 1\n") -> int:
    repo = Repository(name="r", source_type="zip")
    db.add(repo)
    db.flush()
    analysis = Analysis(repository_id=repo.id, status="completed")
    db.add(analysis)
    db.flush()
    db.add(
        GeneratedTestCodeRecord(
            analysis_id=analysis.id,
            code_identifier="code_1",
            test_case_id="tc_1",
            language="python",
            framework="pytest",
            file_name="test_one.py",
            source_code=source_code,
            generation_status="generated",
            generation_mode="deterministic_fallback",
            human_review_required=False,
        )
    )
    db.commit()
    return analysis.id


def test_create_execution_queues_with_timestamps_and_never_executes_code(
    db_session: Session, tmp_path: Path
) -> None:
    marker = tmp_path / "should_not_exist.txt"
    code = (
        f"def test_side_effect():\n"
        f"    with open({str(marker)!r}, 'w') as fh:\n"
        f"        fh.write('executed')\n"
        f"    assert True\n"
    )
    aid = _seed(db_session, source_code=code)

    resp = create_execution_request(
        db_session,
        aid,
        TestExecutionRequest(
            generated_code_ids=["code_1"],
            explicit_approval=True,
            approved_by="reviewer",
            timeout_seconds=45,
            max_test_count=10,
        ),
    )
    assert resp.execution_status == TestExecutionStatus.QUEUED
    assert resp.explicit_approval is True
    assert resp.approved_by == "reviewer"
    assert resp.approved_at is not None
    assert resp.queued_at is not None
    assert resp.started_at is None
    assert resp.execution_enabled is False
    assert resp.summary.execution_enabled is False
    assert resp.summary.total_selected == 1
    assert resp.summary.total_tests == 1
    assert not marker.exists()


def test_state_transitions_and_invalid_transition_rejection(db_session: Session) -> None:
    aid = _seed(db_session)
    resp = create_execution_request(
        db_session,
        aid,
        TestExecutionRequest(
            generated_code_ids=["code_1"],
            explicit_approval=True,
            approved_by="reviewer",
        ),
    )
    row = db_session.get(TestExecution, resp.execution_id)
    assert row is not None

    # Invalid direct jump QUEUED -> COMPLETED
    with pytest.raises(InvalidExecutionTransitionError):
        transition_execution_state(db_session, row, TestExecutionStatus.COMPLETED)

    transition_execution_state(db_session, row, TestExecutionStatus.PREPARING)
    transition_execution_state(db_session, row, TestExecutionStatus.RUNNING)
    assert row.started_at is not None

    # Running execution cannot be cancelled via cancel_execution (only pending/queued)
    db_session.commit()
    with pytest.raises(InvalidExecutionTransitionError):
        cancel_execution(db_session, row.id)

    transition_execution_state(db_session, row, TestExecutionStatus.COMPLETED)
    assert row.completed_at is not None
    db_session.commit()

    # Terminal state cannot transition
    with pytest.raises(InvalidExecutionTransitionError):
        transition_execution_state(db_session, row, TestExecutionStatus.RUNNING)


def test_cancel_queued_history_results_and_preserve_legacy_records(db_session: Session) -> None:
    aid = _seed(db_session)
    legacy = TestExecution(analysis_id=aid, execution_status="completed")
    db_session.add(legacy)
    db_session.commit()
    legacy_id = legacy.id

    created = create_execution_request(
        db_session,
        aid,
        TestExecutionRequest(
            generated_code_ids=["code_1"],
            explicit_approval=True,
            approved_by="reviewer",
        ),
    )

    cancelled = cancel_execution(db_session, created.execution_id, reason="Not needed")
    assert cancelled.execution_status == TestExecutionStatus.CANCELLED
    assert cancelled.completed_at is not None

    history = list_executions_for_analysis(db_session, aid)
    assert history.total == 2
    assert get_execution_by_id(db_session, created.execution_id).execution_status == TestExecutionStatus.CANCELLED

    # Record summary & persisted TestResult
    record_execution_summary(
        db_session,
        created.execution_id,
        TestExecutionSummary(total_selected=1, total_tests=1, skipped=1),
    )
    db_session.add(
        TestResult(execution_id=created.execution_id, test_name="test_one", status="skipped")
    )
    db_session.commit()

    results = get_execution_results(db_session, created.execution_id)
    assert len(results.results) == 1
    assert len(results.logs) >= 3
    assert db_session.get(TestExecution, legacy_id) is not None

    with pytest.raises(ExecutionNotFoundError):
        get_execution_by_id(db_session, 999999)

    # Record error on a fresh queued->preparing execution
    created2 = create_execution_request(
        db_session,
        aid,
        TestExecutionRequest(
            generated_code_ids=["code_1"],
            explicit_approval=True,
            approved_by="reviewer",
        ),
    )
    row2 = db_session.get(TestExecution, created2.execution_id)
    assert row2 is not None
    transition_execution_state(db_session, row2, TestExecutionStatus.PREPARING)
    db_session.commit()
    failed = record_execution_error(db_session, row2.id, error_details="Sandbox unavailable")
    assert failed.execution_status == TestExecutionStatus.FAILED
    assert failed.error_details == "Sandbox unavailable"
