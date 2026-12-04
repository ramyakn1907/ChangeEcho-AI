"""Unit tests for conservative pytest execution output parsing."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.db.models import TestExecution, TestResult
from app.services.execution_output_parser import parse_execution_output


def test_parse_successful_and_skipped_execution() -> None:
    now = datetime.now(timezone.utc)
    ex = TestExecution(
        id=1,
        analysis_id=1,
        execution_status="completed",
        started_at=now,
        completed_at=now + timedelta(seconds=2),
        exit_code=0,
        stdout="2 passed, 1 skipped in 0.10s\n",
        stderr="",
        execution_summary_json={"total_tests": 3, "passed": 2, "skipped": 1},
    )
    results = [
        TestResult(id=1, execution_id=1, test_name="test_a", status="passed", code_identifier="c1"),
        TestResult(id=2, execution_id=1, test_name="test_b", status="passed", code_identifier="c1"),
        TestResult(id=3, execution_id=1, test_name="test_c", status="skipped", output="skip reason"),
    ]
    parsed = parse_execution_output(ex, results)
    assert parsed.quality_summary.passed == 2
    assert parsed.quality_summary.skipped == 1
    assert parsed.quality_summary.duration_seconds == 2.0
    assert len(parsed.passed_tests) == 2
    assert len(parsed.skipped_tests) == 1
    assert parsed.raw_failures == []
    assert parsed.quality_summary.parsing_uncertain is False


def test_parse_failed_tests_malformed_and_truncated_output() -> None:
    ex = TestExecution(
        id=2,
        analysis_id=1,
        execution_status="completed",
        exit_code=1,
        stdout=(
            "FAILED tests/test_pay.py::test_charge - assert 10 == 12\n"
            "_______________________ test_charge _______________________\n"
            "assert 10 == 12\n"
            "AssertionError\n"
            "1 failed in 0.05s\n"
        ),
        stderr="",
        output_truncated=True,
    )
    parsed = parse_execution_output(ex, [])
    assert parsed.quality_summary.failed == 1
    assert parsed.quality_summary.parsing_uncertain is True
    assert len(parsed.raw_failures) == 1
    assert parsed.raw_failures[0].test_identifier == "tests/test_pay.py::test_charge"
    assert "AssertionError" in (parsed.raw_failures[0].sanitized_traceback or "")

    # Malformed non-zero exit without summary or FAILED line
    malformed = TestExecution(
        id=3,
        analysis_id=1,
        execution_status="completed",
        exit_code=2,
        stdout="garbled output without summary",
        stderr="",
    )
    parsed_mal = parse_execution_output(malformed, [])
    assert parsed_mal.quality_summary.parsing_uncertain is True
    assert len(parsed_mal.raw_failures) == 1
    assert parsed_mal.raw_failures[0].test_identifier == "unparsed_pytest_failure"
