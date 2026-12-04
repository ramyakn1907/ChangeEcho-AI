"""Unit tests for Test Case Generation service, quality validation, and deduplication."""

from app.agents.context import AnalysisContext
from app.schemas.test_case_generation import (
    GeneratedTestCase,
    TestCaseCategory,
    TestCaseGenerationInput,
    TestCaseStatus,
    TestExpectedResult,
    TestPrecondition,
    TestStep,
)
from app.schemas.test_strategy import TestPriority, TestType
from app.services.test_case_generation_service import (
    build_deterministic_test_cases,
    consolidate_duplicate_test_cases,
    merge_test_case_llm_or_fallback,
    validate_test_cases,
)


def _sample_context() -> AnalysisContext:
    return AnalysisContext(
        analysis_id=1,
        repository_id=1,
        changed_files=[
            {"id": 1, "file_path": "app/api/v1/billing.py", "change_type": "modified"},
            {"id": 2, "file_path": "app/db/models.py", "change_type": "modified"},
        ],
        changed_symbols=[
            {
                "id": 10,
                "file_path": "app/api/v1/billing.py",
                "symbol_name": "charge",
                "qualified_name": "charge",
                "symbol_type": "function",
                "symbol_change_type": "modified",
                "signature_changed": True,
            }
        ],
        impact_findings=[
            {
                "id": 20,
                "affected_component": "order.submit",
                "affected_file_path": "app/order.py",
                "impact_score": 85.0,
            }
        ],
        execution_metadata={
            "latest_test_strategy_output": {
                "recommendations": [
                    {
                        "recommendation_id": "rec_1",
                        "title": "Unit tests for charge",
                        "description": "Test modified charge signature.",
                        "test_type": "UNIT",
                        "priority": "CRITICAL",
                        "affected_files": ["app/api/v1/billing.py"],
                        "affected_symbols": ["charge"],
                        "related_impact_finding_ids": [],
                        "related_risk_item_ids": [],
                        "evidence_references": ["changed_symbol:10"],
                        "expected_validation_outcome": "charge handles valid and boundary inputs.",
                        "human_review_required": False,
                    },
                    {
                        "recommendation_id": "rec_2",
                        "title": "API tests for billing",
                        "description": "Verify billing endpoint.",
                        "test_type": "API",
                        "priority": "HIGH",
                        "affected_files": ["app/api/v1/billing.py"],
                        "affected_symbols": [],
                        "related_impact_finding_ids": [],
                        "related_risk_item_ids": [],
                        "evidence_references": ["changed_file:1"],
                        "expected_validation_outcome": "HTTP 200 on valid request.",
                        "human_review_required": False,
                    },
                    {
                        "recommendation_id": "rec_3",
                        "title": "Database tests for models",
                        "description": "Verify DB schema.",
                        "test_type": "DATABASE",
                        "priority": "HIGH",
                        "affected_files": ["app/db/models.py"],
                        "affected_symbols": [],
                        "related_impact_finding_ids": [],
                        "related_risk_item_ids": [],
                        "evidence_references": ["changed_file:2"],
                        "expected_validation_outcome": "Persistence succeeds.",
                        "human_review_required": False,
                    },
                    {
                        "recommendation_id": "rec_4",
                        "title": "Regression tests for order.submit",
                        "description": "Verify downstream caller.",
                        "test_type": "REGRESSION",
                        "priority": "HIGH",
                        "affected_files": ["app/order.py"],
                        "affected_symbols": ["order.submit"],
                        "related_impact_finding_ids": [20],
                        "related_risk_item_ids": [],
                        "evidence_references": ["impact_finding:20"],
                        "expected_validation_outcome": "order.submit passes.",
                        "human_review_required": False,
                    },
                    {
                        "recommendation_id": "rec_5",
                        "title": "Manual review",
                        "description": "Investigate unresolved dependency.",
                        "test_type": "MANUAL_REVIEW",
                        "priority": "MEDIUM",
                        "affected_files": ["app/order.py"],
                        "affected_symbols": ["order.submit"],
                        "related_impact_finding_ids": [20],
                        "related_risk_item_ids": [],
                        "evidence_references": ["impact_finding:20"],
                        "expected_validation_outcome": "Confirmed by engineer.",
                        "human_review_required": True,
                    },
                ]
            }
        },
    )


def test_generates_all_categories_and_handles_missing_strategy() -> None:
    ctx = _sample_context()
    out = build_deterministic_test_cases(ctx, TestCaseGenerationInput(analysis_id=1))
    assert out.generation_mode == "deterministic_fallback"
    cats = {tc.test_category for tc in out.test_cases}
    assert {
        TestCaseCategory.POSITIVE,
        TestCaseCategory.NEGATIVE,
        TestCaseCategory.BOUNDARY,
        TestCaseCategory.API,
        TestCaseCategory.DATABASE,
        TestCaseCategory.REGRESSION,
        TestCaseCategory.MANUAL_INVESTIGATION,
    }.issubset(cats)

    # Missing strategy produces manual investigation case
    empty_out = build_deterministic_test_cases(
        AnalysisContext(analysis_id=2, repository_id=1),
        TestCaseGenerationInput(analysis_id=2),
    )
    assert len(empty_out.test_cases) == 1
    assert empty_out.test_cases[0].test_category == TestCaseCategory.MANUAL_INVESTIGATION
    assert empty_out.test_cases[0].insufficient_evidence is True


def test_quality_validation_and_duplicate_consolidation() -> None:
    known = {
        "files": {"app/a.py"},
        "symbols": {"fn_a"},
        "rec_ids": {"rec_1"},
        "finding_ids": {10},
        "risk_ids": {"risk_1"},
    }
    valid_tc = GeneratedTestCase(
        test_case_id="tc_1",
        title="Positive test",
        description="Desc",
        objective="Verify fn_a works",
        test_category=TestCaseCategory.POSITIVE,
        test_type=TestType.UNIT,
        priority=TestPriority.HIGH,
        preconditions=[TestPrecondition(description="None")],
        test_steps=[TestStep(step_number=1, action="Call fn_a")],
        expected_results=[TestExpectedResult(description="Returns 1")],
        related_files=["app/a.py"],
        related_symbols=["fn_a"],
        related_recommendation_ids=["rec_1"],
        related_impact_finding_ids=[10],
        related_risk_item_ids=["risk_1"],
        evidence_references=["changed_symbol:fn_a"],
    )
    dup_tc = valid_tc.model_copy(
        update={"test_case_id": "tc_2", "evidence_references": ["impact_finding:10"]}
    )
    bad_file_tc = valid_tc.model_copy(
        update={"test_case_id": "tc_bad_file", "related_files": ["nonexistent.py"]}
    )
    bad_rec_tc = valid_tc.model_copy(
        update={"test_case_id": "tc_bad_rec", "related_recommendation_ids": ["rec_999"]}
    )

    consolidated = consolidate_duplicate_test_cases([valid_tc, dup_tc])
    assert len(consolidated) == 1
    assert set(consolidated[0].evidence_references) == {"changed_symbol:fn_a", "impact_finding:10"}

    validated, rejected = validate_test_cases([*consolidated, bad_file_tc, bad_rec_tc], known)
    assert len(validated) == 1
    assert rejected == 2


def test_llm_merge_rejects_unsupported_and_malformed() -> None:
    ctx = _sample_context()
    det = build_deterministic_test_cases(ctx, TestCaseGenerationInput(analysis_id=1))

    out_mock, w_mock = merge_test_case_llm_or_fallback("[mock:gpt-4o-mini] ok", det, ctx)
    assert out_mock.generation_mode == "deterministic_fallback"
    assert w_mock

    out_bad, w_bad = merge_test_case_llm_or_fallback("not json", det, ctx)
    assert out_bad.generation_mode == "deterministic_fallback"
    assert w_bad

    hallucinated = (
        '{"executive_summary": "Fake", "additional_notes": [], '
        '"referenced_files": ["fake.py"], "referenced_symbols": [], '
        '"referenced_recommendation_ids": [], "referenced_finding_ids": [], "referenced_risk_ids": []}'
    )
    out_rej, w_rej = merge_test_case_llm_or_fallback(hallucinated, det, ctx)
    assert out_rej.generation_mode == "deterministic_fallback"
    assert any("unsupported" in w.lower() for w in w_rej)
