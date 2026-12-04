"""Unit tests for deterministic test prioritization scoring service."""

from __future__ import annotations

from app.agents.context import AnalysisContext
from app.schemas.test_prioritization import EvidenceStrengthLevel, PriorityCategory
from app.services.test_prioritization_service import prioritize_tests


def test_prioritize_tests_scoring_no_double_counting_and_unmapped() -> None:
    ctx = AnalysisContext(
        analysis_id=1,
        repository_id=1,
        changed_files=[{"file_path": "app/pay.py"}],
        changed_symbols=[{"file_path": "app/pay.py", "symbol_name": "charge"}],
        impact_findings=[
            {
                "id": 10,
                "affected_file_path": "app/pay.py",
                "impact_level": "HIGH",
                "dependency_distance": 1,
                "impact_path": {"nodes": ["app/pay.py", "app/order.py"]},
                "evidence_reference": "imp:10",
            },
            {
                "id": 11,
                "affected_file_path": "app/pay.py",
                "impact_level": "MEDIUM",
                "dependency_distance": 2,
                "evidence_reference": "imp:11",
            },
        ],
        risk_findings=[
            {"finding_id": 10, "affected_file_path": "app/pay.py", "risk_level": "HIGH"},
        ],
        execution_metadata={
            "test_executions": [{"id": 5}],
            "test_results_by_execution": {
                "5": [{"test_name": "test_charge_fail", "status": "failed", "duration": 1.25}]
            },
            "latest_test_discovery_output": {
                "discovered_tests": [
                    {
                        "test_identifier": "tests/test_pay.py::test_charge_fail",
                        "test_file_path": "tests/test_pay.py",
                        "function_or_class_name": "test_charge_fail",
                        "framework": "pytest",
                        "related_source_files": ["app/pay.py"],
                        "related_source_symbols": ["charge"],
                        "evidence_references": ["ast:tests/test_pay.py:test_charge_fail"],
                    },
                    {
                        "test_identifier": "tests/test_pay_weak.py::test_weak",
                        "test_file_path": "tests/test_pay_weak.py",
                        "function_or_class_name": "test_weak",
                        "framework": "pytest",
                        "related_source_files": ["app/pay.py"],
                        "related_source_symbols": [],
                        "evidence_references": ["naming:tests/test_pay_weak.py"],
                    },
                    {
                        "test_identifier": "tests/test_unmapped.py::test_unmapped",
                        "test_file_path": "tests/test_unmapped.py",
                        "function_or_class_name": "test_unmapped",
                        "framework": "pytest",
                        "related_source_files": [],
                        "related_source_symbols": [],
                        "evidence_references": [],
                    },
                ],
                "mappings": [
                    {
                        "test_identifier": "tests/test_pay.py::test_charge_fail",
                        "mapping_method": "DIRECT_IMPORT",
                    },
                    {
                        "test_identifier": "tests/test_pay_weak.py::test_weak",
                        "mapping_method": "NAMING_CONVENTION",
                    },
                    {
                        "test_identifier": "tests/test_unmapped.py::test_unmapped",
                        "mapping_method": "UNKNOWN",
                    },
                ],
            },
        },
    )

    res = prioritize_tests(ctx)
    by_id = {t.test_identifier: t for t in res}

    # Direct changed file (25) + symbol (20) + highest impact (20) + risk (15) + dep (10) + fail (10) = 100
    top = by_id["tests/test_pay.py::test_charge_fail"]
    assert top.priority_score == 100.0
    assert top.priority_category == PriorityCategory.CRITICAL
    assert top.estimated_duration_seconds == 1.25
    assert top.is_direct_relationship is True
    assert top.evidence_strength == EvidenceStrengthLevel.STRONG

    # Weak mapping receives -10 penalty compared to direct (25 + 20 + 15 + 10 - 10 = 60)
    weak = by_id["tests/test_pay_weak.py::test_weak"]
    assert weak.priority_score == 60.0
    assert weak.estimated_duration_seconds is None
    assert any(r.reason_code == "WEAK_MAPPING_PENALTY" for r in weak.selection_reasons)

    # Unmapped test is NOT_SELECTED with score 0
    unmapped = by_id["tests/test_unmapped.py::test_unmapped"]
    assert unmapped.priority_score == 0.0
    assert unmapped.priority_category == PriorityCategory.NOT_SELECTED
    assert unmapped.evidence_strength == EvidenceStrengthLevel.UNKNOWN
