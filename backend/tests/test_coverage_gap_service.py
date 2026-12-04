"""Unit tests for coverage gap detection and execution history integration."""

from __future__ import annotations

from app.agents.context import AnalysisContext
from app.schemas.test_discovery import (
    CoverageGapCategory,
    DiscoveredTest,
    DiscoveryMethod,
    ExecutionHistoryStatus,
    MappingRelationship,
    TestCoverageMapping,
)
from app.services.coverage_gap_service import detect_coverage_gaps, integrate_execution_history


def test_coverage_gaps_and_execution_history_integration() -> None:
    ctx = AnalysisContext(
        analysis_id=1,
        repository_id=1,
        changed_files=[
            {"file_path": "app/no_tests.py"},
            {"file_path": "app/high_risk.py"},
            {"file_path": "app/indirect.py"},
            {"file_path": "app/covered.py"},
        ],
        changed_symbols=[
            {"file_path": "app/covered.py", "symbol_name": "uncovered_fn", "signature_changed": True},
        ],
        risk_findings=[
            {"finding_id": 1, "affected_file_path": "app/high_risk.py", "risk_level": "HIGH"},
        ],
        execution_metadata={
            "test_executions": [{"id": 10}],
            "test_results_by_execution": {
                "10": [
                    {"test_name": "test_cov_fail", "status": "failed"},
                    {"test_name": "test_cov_skip", "status": "skipped"},
                ]
            },
        },
    )

    tests = [
        DiscoveredTest(
            test_identifier="tests/test_indirect.py::test_ind",
            test_file_path="tests/test_indirect.py",
            function_or_class_name="test_ind",
            framework="pytest",
            language="python",
            discovery_method=DiscoveryMethod.AST_DISCOVERY,
        ),
        DiscoveredTest(
            test_identifier="tests/test_covered.py::test_cov_fail",
            test_file_path="tests/test_covered.py",
            function_or_class_name="test_cov_fail",
            framework="pytest",
            language="python",
            discovery_method=DiscoveryMethod.AST_DISCOVERY,
        ),
        DiscoveredTest(
            test_identifier="tests/test_covered.py::test_cov_skip",
            test_file_path="tests/test_covered.py",
            function_or_class_name="test_cov_skip",
            framework="pytest",
            language="python",
            discovery_method=DiscoveryMethod.AST_DISCOVERY,
        ),
    ]

    with_hist = integrate_execution_history(tests, ctx)
    hist_by_id = {t.test_identifier: t for t in with_hist}
    assert hist_by_id["tests/test_indirect.py::test_ind"].execution_status == ExecutionHistoryStatus.NEVER_EXECUTED
    assert hist_by_id["tests/test_covered.py::test_cov_fail"].execution_status == ExecutionHistoryStatus.FAILED
    assert hist_by_id["tests/test_covered.py::test_cov_skip"].execution_status == ExecutionHistoryStatus.SKIPPED

    mappings = [
        TestCoverageMapping(
            mapping_id="m1",
            test_identifier="tests/test_indirect.py::test_ind",
            test_file_path="tests/test_indirect.py",
            source_file="app/indirect.py",
            mapping_method=MappingRelationship.NAMING_CONVENTION,
            confidence_score=45.0,
        ),
        TestCoverageMapping(
            mapping_id="m2",
            test_identifier="tests/test_covered.py::test_cov_fail",
            test_file_path="tests/test_covered.py",
            source_file="app/covered.py",
            mapping_method=MappingRelationship.DIRECT_IMPORT,
            confidence_score=90.0,
        ),
    ]

    gaps, summary = detect_coverage_gaps(discovered_tests=with_hist, mappings=mappings, context=ctx)
    cats = {g.category for g in gaps}
    assert CoverageGapCategory.NO_TEST_FOUND in cats
    assert CoverageGapCategory.HIGH_RISK_UNTESTED in cats
    assert CoverageGapCategory.INDIRECT_TEST_COVERAGE in cats
    assert CoverageGapCategory.SYMBOL_NOT_COVERED in cats
    assert CoverageGapCategory.EXECUTION_NOT_VERIFIED in cats
    assert CoverageGapCategory.COVERAGE_UNKNOWN in cats
    assert summary.measured_coverage_available is False
    assert "app/high_risk.py" in summary.high_risk_components_without_tests
