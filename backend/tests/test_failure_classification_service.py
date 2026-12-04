"""Unit tests for deterministic failure classification service."""

from __future__ import annotations

from app.schemas.execution_analysis import FailureCategory
from app.services.execution_output_parser import ParsedFailureItem
from app.services.failure_classification_service import classify_failure


def test_failure_categories_and_unknown_preservation() -> None:
    cat, _ = classify_failure(
        ParsedFailureItem(test_identifier="t1", failure_message="AssertionError: 1 != 2")
    )
    assert cat == FailureCategory.ASSERTION_FAILURE

    cat, _ = classify_failure(
        ParsedFailureItem(test_identifier="t2", failure_message="ModuleNotFoundError: No module named 'app.pay'")
    )
    assert cat == FailureCategory.IMPORT_ERROR

    cat, _ = classify_failure(
        ParsedFailureItem(test_identifier="t3", failure_message="fixture 'db_session' not found")
    )
    assert cat == FailureCategory.FIXTURE_ERROR

    cat, _ = classify_failure(
        ParsedFailureItem(test_identifier="t4", failure_message="Timed out"),
        timed_out=True,
        execution_status="timed_out",
    )
    assert cat == FailureCategory.TIMEOUT

    cat, _ = classify_failure(
        ParsedFailureItem(
            test_identifier="sandbox_infrastructure",
            failure_message="Docker daemon is unavailable",
            is_infrastructure_failure=True,
            phase="infra",
        )
    )
    assert cat == FailureCategory.ENVIRONMENT_ERROR

    cat, _ = classify_failure(
        ParsedFailureItem(test_identifier="t5", failure_message="Something completely unexpected happened")
    )
    assert cat == FailureCategory.UNKNOWN
