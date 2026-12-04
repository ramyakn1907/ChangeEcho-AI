"""Unit tests for regression selection modes, constraints, deduplication, and exclusions."""

from __future__ import annotations

from app.schemas.test_prioritization import (
    EvidenceStrengthLevel,
    PrioritizedTest,
    PriorityCategory,
    SelectionMode,
    TestSelectionConstraints,
    TestSourceType,
)
from app.services.regression_selection_service import select_regression_tests


def _sample_tests() -> list[PrioritizedTest]:
    return [
        PrioritizedTest(
            test_identifier="t_direct",
            test_name="test_direct",
            test_file_path="tests/unit/test_a.py",
            test_framework="pytest",
            test_source=TestSourceType.DISCOVERED,
            related_changed_files=["a.py"],
            related_risk_findings=["HIGH"],
            is_direct_relationship=True,
            evidence_confidence=85.0,
            evidence_strength=EvidenceStrengthLevel.STRONG,
            estimated_duration_seconds=2.0,
            priority_score=85.0,
            priority_category=PriorityCategory.CRITICAL,
        ),
        PrioritizedTest(
            test_identifier="t_direct",  # duplicate ID for deduplication test
            test_name="test_direct_dup",
            test_framework="pytest",
            test_source=TestSourceType.DISCOVERED,
            priority_score=85.0,
            priority_category=PriorityCategory.CRITICAL,
        ),
        PrioritizedTest(
            test_identifier="t_dep",
            test_name="test_dep",
            test_file_path="tests/integration/test_b.py",
            test_framework="jest",
            test_source=TestSourceType.DISCOVERED,
            related_impact_findings=[1],
            is_direct_relationship=False,
            evidence_confidence=40.0,
            evidence_strength=EvidenceStrengthLevel.WEAK,
            estimated_duration_seconds=3.0,
            priority_score=45.0,
            priority_category=PriorityCategory.MEDIUM,
        ),
        PrioritizedTest(
            test_identifier="t_gen",
            test_name="test_gen",
            test_file_path="tests/generated/test_gen.py",
            test_framework="pytest",
            test_source=TestSourceType.GENERATED,
            related_changed_files=["a.py"],
            is_direct_relationship=True,
            priority_score=65.0,
            priority_category=PriorityCategory.HIGH,
        ),
        PrioritizedTest(
            test_identifier="t_man",
            test_name="test_man",
            test_framework="manual",
            test_source=TestSourceType.MANUAL,
            related_changed_files=["a.py"],
            is_direct_relationship=True,
            priority_score=60.0,
            priority_category=PriorityCategory.HIGH,
        ),
        PrioritizedTest(
            test_identifier="t_unknown",
            test_name="test_unknown",
            test_framework="pytest",
            test_source=TestSourceType.DISCOVERED,
            evidence_strength=EvidenceStrengthLevel.UNKNOWN,
            priority_score=0.0,
            priority_category=PriorityCategory.NOT_SELECTED,
        ),
    ]


def test_selection_modes_and_manual_generated_rules() -> None:
    tests = _sample_tests()

    # TARGETED excludes indirect, manual (unless requested), and unknown
    targeted = select_regression_tests(tests, selection_mode=SelectionMode.TARGETED)
    sel_ids = [t.test_identifier for t in targeted.selected_tests]
    assert sel_ids == ["t_direct", "t_gen"]
    assert any(e.test_identifier == "t_man" and e.constraint_applied == "include_manual" for e in targeted.excluded_tests)
    assert any(e.test_identifier == "t_dep" for e in targeted.excluded_tests)

    # IMPACT_BASED includes direct & indirect impact, excludes unknown
    impact = select_regression_tests(tests, selection_mode=SelectionMode.IMPACT_BASED)
    assert {t.test_identifier for t in impact.selected_tests} == {"t_direct", "t_gen", "t_dep"}

    # RISK_BASED includes HIGH/CRITICAL or risk-linked
    risk = select_regression_tests(tests, selection_mode=SelectionMode.RISK_BASED)
    assert {t.test_identifier for t in risk.selected_tests} == {"t_direct", "t_gen"}

    # FULL_REGRESSION includes unknown relevance tests too
    full = select_regression_tests(
        tests,
        selection_mode=SelectionMode.FULL_REGRESSION,
        constraints=TestSelectionConstraints(include_manual=True),
    )
    assert len(full.selected_tests) == 5  # deduplicated t_direct + 4 others


def test_budget_framework_and_path_constraints() -> None:
    tests = _sample_tests()
    res = select_regression_tests(
        tests,
        selection_mode=SelectionMode.CUSTOM,
        constraints=TestSelectionConstraints(
            max_tests=1,
            max_estimated_duration_seconds=2.5,
            include_frameworks=["pytest"],
            exclude_paths=["generated"],
            include_generated=False,
        ),
    )
    assert [t.test_identifier for t in res.selected_tests] == ["t_direct"]
    assert res.estimated_total_duration_seconds == 2.0
    assert any(e.constraint_applied == "include_generated" for e in res.excluded_tests)
    assert any(e.constraint_applied == "include_frameworks" for e in res.excluded_tests)
