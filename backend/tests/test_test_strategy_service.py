"""Unit tests for Test Strategy deterministic service, prioritization, gaps, and LLM fallback."""

from app.agents.context import AnalysisContext
from app.schemas.test_strategy import (
    CoverageGapStatus,
    TestPriority,
    TestStrategyInput,
    TestType,
)
from app.services.test_strategy_service import (
    build_deterministic_test_strategy,
    calculate_test_priority_score,
    merge_test_strategy_llm_or_fallback,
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
            },
            {
                "id": 11,
                "file_path": "app/db/models.py",
                "symbol_name": "Invoice",
                "qualified_name": "Invoice",
                "symbol_type": "class",
                "symbol_change_type": "modified",
            },
        ],
        impact_findings=[
            {
                "id": 20,
                "affected_component": "order.submit",
                "affected_file_path": "app/order.py",
                "impact_score": 85.0,
                "impact_type": "direct",
                "dependency_distance": 1,
                "evidence_confidence_score": 90.0,
                "impact_path": {
                    "path_nodes": ["function:billing.charge", "function:order.submit"],
                    "relationship_types": ["CALLS"],
                },
                "explanation": "Calls modified billing.charge.",
            },
            {
                "id": 21,
                "affected_component": "order.submit",
                "affected_file_path": "app/order.py",
                "impact_score": 80.0,
                "impact_type": "direct",
                "dependency_distance": 1,
                "evidence_confidence_score": 90.0,
                "impact_path": {
                    "path_nodes": ["function:billing.tax", "function:order.submit"],
                    "relationship_types": ["CALLS"],
                },
                "explanation": "Also calls modified billing.tax.",
            },
            {
                "id": 22,
                "affected_component": "legacy.sync",
                "affected_file_path": "app/legacy.py",
                "impact_score": 60.0,
                "impact_type": "unresolved",
                "dependency_distance": 2,
                "evidence_confidence_score": 30.0,
                "impact_path": {
                    "path_nodes": ["function:billing.charge", "function:legacy.sync"],
                    "relationship_types": ["CALLS"],
                },
                "explanation": "Unresolved call.",
            },
        ],
        risk_findings=[
            {
                "finding_id": 20,
                "risk_score": 82.0,
                "evidence_confidence_score": 90.0,
                "evidence_strength": "strong",
            },
            {
                "finding_id": 22,
                "risk_score": 55.0,
                "evidence_confidence_score": 30.0,
                "evidence_strength": "weak",
            },
        ],
    )


def test_recommendations_types_consolidation_and_coverage_gaps() -> None:
    ctx = _sample_context()
    out = build_deterministic_test_strategy(ctx, TestStrategyInput(analysis_id=1))

    assert out.analysis_mode == "deterministic_fallback"
    types = {r.test_type for r in out.recommendations}
    assert {TestType.API, TestType.DATABASE, TestType.UNIT, TestType.INTEGRATION, TestType.MANUAL_REVIEW}.issubset(
        types
    )

    # Duplicate findings (20 and 21) for (order.submit, INTEGRATION) consolidate into 1 recommendation
    order_recs = [
        r
        for r in out.recommendations
        if "order.submit" in r.title and r.test_type == TestType.INTEGRATION
    ]
    assert len(order_recs) == 1
    assert set(order_recs[0].related_impact_finding_ids) == {20, 21}

    # Unresolved finding produces confirmed coverage gap and manual review
    gap_statuses = {g.gap_status for g in out.coverage_gaps}
    assert CoverageGapStatus.CONFIRMED_GAP in gap_statuses

    # Missing evidence produces unknown coverage
    empty_out = build_deterministic_test_strategy(
        AnalysisContext(analysis_id=2, repository_id=1),
        TestStrategyInput(analysis_id=2),
    )
    assert empty_out.coverage_gaps[0].gap_status == CoverageGapStatus.UNKNOWN_COVERAGE


def test_priority_score_formula_and_llm_validation() -> None:
    s1, p1, _ = calculate_test_priority_score(90.0, 90.0, 1, 90.0)
    assert p1 == TestPriority.CRITICAL
    assert 80.0 <= s1 <= 100.0

    s2, p2, _ = calculate_test_priority_score(None, None, None, None)
    assert p2 == TestPriority.MEDIUM
    assert 0.0 <= s2 <= 100.0

    ctx = _sample_context()
    det = build_deterministic_test_strategy(ctx, TestStrategyInput(analysis_id=1))

    out_mock, w_mock = merge_test_strategy_llm_or_fallback("[mock:gpt-4o-mini] ok", det, ctx)
    assert out_mock.analysis_mode == "deterministic_fallback"
    assert w_mock

    out_bad, w_bad = merge_test_strategy_llm_or_fallback("{bad json", det, ctx)
    assert out_bad.analysis_mode == "deterministic_fallback"
    assert w_bad

    hallucinated = (
        '{"executive_summary": "Fake", "additional_notes": [], '
        '"referenced_files": ["nonexistent.py"], "referenced_finding_ids": [999]}'
    )
    out_rej, w_rej = merge_test_strategy_llm_or_fallback(hallucinated, det, ctx)
    assert out_rej.analysis_mode == "deterministic_fallback"
    assert any("unsupported" in w.lower() for w in w_rej)
