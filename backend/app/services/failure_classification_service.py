"""Deterministic failure classification service using structured pytest & execution context."""

from __future__ import annotations

from app.schemas.execution_analysis import FailureCategory
from app.services.execution_output_parser import ParsedFailureItem


def classify_failure(
    item: ParsedFailureItem,
    *,
    timed_out: bool = False,
    execution_status: str = "",
) -> tuple[FailureCategory, str]:
    """Classify a parsed failure deterministically without forcing unknowns into categories."""
    combined = f"{item.failure_message}\n{item.sanitized_traceback or ''}"
    lower = combined.lower()

    if timed_out or execution_status == "timed_out":
        return (
            FailureCategory.TIMEOUT,
            "Execution exceeded the configured sandbox timeout limit.",
        )

    if item.is_infrastructure_failure or any(
        tok in lower
        for tok in (
            "docker daemon",
            "container",
            "sandbox infrastructure",
            "image",
            "permission denied while trying to connect",
        )
    ):
        return (
            FailureCategory.ENVIRONMENT_ERROR,
            "Failure originated in the Docker sandbox or container runtime environment.",
        )

    if item.phase == "collection" or "error collecting" in lower:
        return (
            FailureCategory.COLLECTION_ERROR,
            "Pytest reported a test collection error prior to running test cases.",
        )

    if "syntaxerror:" in lower or "indentationerror:" in lower:
        return (
            FailureCategory.SYNTAX_ERROR,
            "Python raised a SyntaxError or IndentationError during test import/execution.",
        )

    if "modulenotfounderror:" in lower or "importerror:" in lower:
        if "pip" in lower or "distribution" in lower or "package" in lower:
            return (
                FailureCategory.DEPENDENCY_ERROR,
                "Missing third-party Python package or distribution dependency detected.",
            )
        return (
            FailureCategory.IMPORT_ERROR,
            "Python raised ModuleNotFoundError or ImportError while importing target or test modules.",
        )

    if "fixture" in lower and ("not found" in lower or "fixturelookuperror" in lower):
        return (
            FailureCategory.FIXTURE_ERROR,
            "Pytest fixture lookup failed (missing or misconfigured fixture).",
        )

    if item.phase == "setup":
        return (
            FailureCategory.SETUP_ERROR,
            "Failure occurred during pytest test setup phase.",
        )

    if item.phase == "teardown":
        return (
            FailureCategory.TEARDOWN_ERROR,
            "Failure occurred during pytest test teardown phase.",
        )

    if "assertionerror" in lower or "\nassert " in lower or "did not raise" in lower or "==" in item.failure_message:
        return (
            FailureCategory.ASSERTION_FAILURE,
            "Test assertion failed with an AssertionError or value mismatch.",
        )

    return (
        FailureCategory.UNKNOWN,
        "Available failure message and traceback do not conclusively match a known failure category.",
    )
