"""Unit tests for execution duration analytics and missing duration handling."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.schemas.execution_analytics import FailureTrend, HistoricalExecutionRecord
from app.services.execution_analytics_service import calculate_execution_duration_metrics


def test_duration_metrics_missing_values_and_spikes() -> None:
    now = datetime.now(timezone.utc)

    # Missing durations -> sample_size=0, None metrics
    no_dur = [
        HistoricalExecutionRecord(
            execution_id=1,
            analysis_id=1,
            repository_id=1,
            execution_status="completed",
            created_at=now,
            test_results=[{"test_name": "t1", "status": "passed", "duration": None}],
        )
    ]
    empty_m = calculate_execution_duration_metrics(no_dur)
    assert empty_m.sample_size == 0
    assert empty_m.mean_duration_seconds is None

    # Valid durations + spike
    recs = [
        HistoricalExecutionRecord(
            execution_id=1,
            analysis_id=1,
            repository_id=1,
            execution_status="completed",
            created_at=now,
            test_results=[{"test_name": "t1", "status": "passed", "duration": 1.0}],
        ),
        HistoricalExecutionRecord(
            execution_id=2,
            analysis_id=1,
            repository_id=1,
            execution_status="completed",
            created_at=now + timedelta(minutes=1),
            test_results=[{"test_name": "t1", "status": "passed", "duration": 1.0}],
        ),
        HistoricalExecutionRecord(
            execution_id=3,
            analysis_id=1,
            repository_id=1,
            execution_status="completed",
            created_at=now + timedelta(minutes=2),
            test_results=[{"test_name": "t1", "status": "passed", "duration": 5.0}],
        ),
        HistoricalExecutionRecord(
            execution_id=4,
            analysis_id=1,
            repository_id=1,
            execution_status="completed",
            created_at=now + timedelta(minutes=3),
            test_results=[{"test_name": "t2", "status": "passed", "duration": 4.0}],
        ),
    ]
    m = calculate_execution_duration_metrics(recs)
    assert m.sample_size == 4
    assert m.mean_duration_seconds == 2.75
    assert m.median_duration_seconds == 2.5
    assert m.min_duration_seconds == 1.0
    assert m.max_duration_seconds == 5.0
    assert m.duration_stddev_seconds is not None and m.duration_stddev_seconds > 0
    assert m.duration_trend == FailureTrend.INCREASING
    assert any(s["test_identifier"] == "t1" for s in m.duration_spike_tests)
