"""Unit tests for historical execution retrieval, summary, trends, and comparison."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Analysis, Repository, TestExecution, TestResult
from app.db.session import Base
from app.schemas.execution_analytics import AnalyticsPeriod, FailureTrend, HistoricalExecutionRecord
from app.services.execution_analytics_service import (
    calculate_execution_summary,
    calculate_failure_frequency,
    calculate_failure_trends,
    compare_execution_periods,
    get_historical_executions,
)


@pytest.fixture()
def db_session(tmp_path: Path) -> Session:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'ea_svc.db'}",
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


def test_historical_retrieval_filtering_summary_and_empty(db_session: Session) -> None:
    assert get_historical_executions(db_session, repository_id=1) == []
    empty_sum = calculate_execution_summary([])
    assert empty_sum.data_available is False
    assert empty_sum.pass_rate is None

    r1 = Repository(name="r1", source_type="zip")
    r2 = Repository(name="r2", source_type="zip")
    db_session.add_all([r1, r2])
    db_session.flush()
    a1 = Analysis(repository_id=r1.id, status="completed")
    a2 = Analysis(repository_id=r2.id, status="completed")
    db_session.add_all([a1, a2])
    db_session.flush()

    now = datetime.now(timezone.utc)
    ex_pass = TestExecution(analysis_id=a1.id, execution_status="completed", created_at=now - timedelta(days=2))
    ex_fail = TestExecution(analysis_id=a1.id, execution_status="completed", created_at=now - timedelta(days=1))
    ex_cancel = TestExecution(analysis_id=a1.id, execution_status="cancelled", created_at=now)
    ex_other_repo = TestExecution(analysis_id=a2.id, execution_status="completed", created_at=now)
    db_session.add_all([ex_pass, ex_fail, ex_cancel, ex_other_repo])
    db_session.flush()
    db_session.add_all(
        [
            TestResult(execution_id=ex_pass.id, test_name="test_a", status="passed", duration=1.0),
            TestResult(execution_id=ex_fail.id, test_name="test_a", status="failed", error_message="AssertionError: x"),
        ]
    )
    db_session.commit()

    recs = get_historical_executions(db_session, repository_id=r1.id, period=AnalyticsPeriod.LAST_7_DAYS)
    assert len(recs) == 3

    summ = calculate_execution_summary(recs)
    assert summ.total_executions == 3
    assert summ.cancelled_executions == 1
    assert summ.pass_rate_denominator == 2  # excludes cancelled
    assert summ.pass_rate == 50.0
    assert summ.failure_rate == 50.0

    freq = calculate_failure_frequency(recs)
    assert freq.failures_by_category["ASSERTION_FAILURE"] == 1
    assert freq.failures_by_test["test_a"] == 1


def test_trends_and_historical_comparison() -> None:
    now = datetime.now(timezone.utc)
    assert calculate_failure_trends([]).trend == FailureTrend.INSUFFICIENT_DATA

    def _rec(eid: int, failed: bool, offset_h: int) -> HistoricalExecutionRecord:
        return HistoricalExecutionRecord(
            execution_id=eid,
            analysis_id=1,
            repository_id=1,
            execution_status="completed",
            created_at=now + timedelta(hours=offset_h),
            test_results=[{"test_name": "t1", "status": "failed" if failed else "passed", "duration": 1.0}],
        )

    inc = [_rec(1, False, 1), _rec(2, False, 2), _rec(3, True, 3), _rec(4, True, 4)]
    assert calculate_failure_trends(inc).trend == FailureTrend.INCREASING

    dec = [_rec(1, True, 1), _rec(2, True, 2), _rec(3, False, 3), _rec(4, False, 4)]
    assert calculate_failure_trends(dec).trend == FailureTrend.DECREASING

    stable = [_rec(1, False, 1), _rec(2, True, 2), _rec(3, False, 3), _rec(4, True, 4)]
    assert calculate_failure_trends(stable).trend == FailureTrend.STABLE

    comp = compare_execution_periods(inc[:2], inc[2:], baseline_label="b", current_label="c")
    assert comp.baseline_pass_rate == 100.0
    assert comp.current_pass_rate == 0.0
    assert comp.newly_failing_tests == ["t1"]
