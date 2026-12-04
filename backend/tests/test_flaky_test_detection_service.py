"""Unit tests for potential flaky-test detection service."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.schemas.execution_analytics import FlakinessClassification, HistoricalExecutionRecord
from app.services.flaky_test_detection_service import detect_flaky_tests


def test_flaky_detection_sample_size_consistent_failure_and_intermittent() -> None:
    now = datetime.now(timezone.utc)

    def _rec(eid: int, tname: str, status: str, err: str = "") -> HistoricalExecutionRecord:
        return HistoricalExecutionRecord(
            execution_id=eid,
            analysis_id=1,
            repository_id=1,
            execution_status="completed",
            created_at=now + timedelta(minutes=eid),
            test_results=[{"test_name": tname, "status": status, "error_message": err}],
        )

    records = [
        # Insufficient (< 5)
        _rec(1, "t_small", "passed"),
        _rec(2, "t_small", "failed"),
        # Consistent deterministic failure (5 fails, 0 passes -> NOT flaky)
        _rec(3, "t_det_fail", "failed", "AssertionError"),
        _rec(4, "t_det_fail", "failed", "AssertionError"),
        _rec(5, "t_det_fail", "failed", "AssertionError"),
        _rec(6, "t_det_fail", "failed", "AssertionError"),
        _rec(7, "t_det_fail", "failed", "AssertionError"),
        # Intermittent (5 obs, alternating -> POTENTIAL_FLAKY)
        _rec(8, "t_flaky", "passed"),
        _rec(9, "t_flaky", "failed", "AssertionError"),
        _rec(10, "t_flaky", "passed"),
        _rec(11, "t_flaky", "failed", "AssertionError"),
        _rec(12, "t_flaky", "passed"),
        # Environment-related intermittent
        _rec(13, "t_env", "passed"),
        _rec(14, "t_env", "failed", "Docker daemon error"),
        _rec(15, "t_env", "passed"),
        _rec(16, "t_env", "failed", "Docker daemon error"),
        _rec(17, "t_env", "passed"),
    ]

    res = detect_flaky_tests(records, min_sample_size=5)
    by_id = {c.test_identifier: c for c in res}

    assert by_id["t_small"].classification == FlakinessClassification.NOT_ENOUGH_EVIDENCE
    assert by_id["t_det_fail"].classification == FlakinessClassification.NO_FLAKINESS_DETECTED
    assert by_id["t_det_fail"].failure_pattern_type == "consistent_failure"
    assert by_id["t_flaky"].classification == FlakinessClassification.POTENTIAL_FLAKY
    assert by_id["t_flaky"].failure_pattern_type == "intermittent_failure"
    assert by_id["t_env"].classification == FlakinessClassification.POTENTIAL_FLAKY
    assert by_id["t_env"].failure_pattern_type == "environment_related"
