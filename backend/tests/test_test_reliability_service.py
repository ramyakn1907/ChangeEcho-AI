"""Unit tests for sample-size-aware test reliability scoring."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.schemas.execution_analytics import HistoricalExecutionRecord, ReliabilityCategory
from app.services.execution_analytics_service import calculate_test_reliability


def test_reliability_scoring_confidence_and_retry_awareness() -> None:
    now = datetime.now(timezone.utc)

    def _rec(eid: int, tname: str, status: str, retry: int = 0) -> HistoricalExecutionRecord:
        return HistoricalExecutionRecord(
            execution_id=eid,
            analysis_id=1,
            repository_id=1,
            parent_execution_id=1 if retry > 0 else None,
            retry_attempt=retry,
            execution_status="completed",
            created_at=now + timedelta(minutes=eid),
            test_results=[{"test_name": tname, "status": status}],
        )

    records = [
        _rec(1, "t_few", "passed"),
        _rec(2, "t_reliable", "passed"),
        _rec(3, "t_reliable", "passed"),
        _rec(4, "t_reliable", "passed"),
        _rec(5, "t_reliable", "passed"),
        _rec(6, "t_unstable", "failed"),
        _rec(7, "t_unstable", "passed", retry=1),
        _rec(8, "t_unstable", "failed"),
    ]

    metrics = calculate_test_reliability(records, min_observations=3)
    by_id = {m.test_identifier: m for m in metrics}

    assert by_id["t_few"].reliability_category == ReliabilityCategory.INSUFFICIENT_DATA
    assert by_id["t_few"].confidence_score <= 40.0

    assert by_id["t_reliable"].reliability_category == ReliabilityCategory.RELIABLE
    assert by_id["t_reliable"].reliability_score == 100.0

    assert by_id["t_unstable"].reliability_category == ReliabilityCategory.UNSTABLE
    assert by_id["t_unstable"].retry_count == 1
