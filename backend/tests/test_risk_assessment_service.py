"""Unit tests for Risk Assessment reasoning service."""

from app.agents.context import AnalysisContext
from app.db.models import ImpactLevel
from app.schemas.risk_assessment import (
    RiskAssessmentInput,
    RiskCategory,
    RiskConfidence,
)
from app.services.risk_assessment_service import (
    build_deterministic_risk_assessment,
    merge_risk_llm_or_fallback,
)


def _sample_context() -> AnalysisContext:
    return AnalysisContext(
        analysis_id=1,
        repository_id=1,
        changed_files=[{"file_path": "pay.py", "change_type": "modified"}],
        impact_findings=[
            {
                "id": 10,
                "affected_component": "order.create",
                "affected_file_path": "order.py",
                "impact_score": 85.0,
                "impact_level": "critical",
                "impact_type": "direct",
                "evidence_confidence_score": 92.0,
                "impact_path": {
                    "path_nodes": ["function:pay.charge", "function:order.create"],
                    "relationship_types": ["CALLS"],
                    "changed_symbol": {"name": "charge", "signature_changed": True},
                },
                "explanation": "Calls modified pay.charge.",
            },
            {
                "id": 11,
                "affected_component": "order.create",
                "affected_file_path": "order.py",
                "impact_score": 78.0,
                "impact_level": "high",
                "impact_type": "direct",
                "evidence_confidence_score": 90.0,
                "impact_path": {
                    "path_nodes": ["function:pay.refund", "function:order.create"],
                    "relationship_types": ["CALLS"],
                    "changed_symbol": {"name": "refund", "signature_changed": True},
                },
                "explanation": "Also calls modified pay.refund.",
            },
            {
                "id": 12,
                "affected_component": "legacy.sync",
                "affected_file_path": "legacy.py",
                "impact_score": 65.0,
                "impact_level": "high",
                "impact_type": "unresolved",
                "evidence_confidence_score": 35.0,
                "impact_path": {
                    "path_nodes": ["function:pay.charge", "function:legacy.sync"],
                    "relationship_types": ["CALLS"],
                    "changed_symbol": {"name": "charge", "signature_changed": True},
                },
                "explanation": "Unresolved dynamic call.",
            },
        ],
        evidence_records=[
            {"id": 100, "finding_id": 10, "source_reference": "pay.py:charge"},
            {"id": 101, "finding_id": 11, "source_reference": "pay.py:refund"},
        ],
        risk_findings=[
            {
                "finding_id": 10,
                "affected_component": "order.create",
                "risk_score": 84.0,
                "risk_level": "critical",
                "evidence_confidence_score": 92.0,
                "evidence_strength": "strong",
                "recommendations": ["Inspect callers of pay.charge."],
            },
            {
                "finding_id": 11,
                "affected_component": "order.create",
                "risk_score": 76.0,
                "risk_level": "high",
                "evidence_confidence_score": 90.0,
                "evidence_strength": "strong",
                "recommendations": ["Inspect callers of pay.refund."],
            },
            {
                "finding_id": 12,
                "affected_component": "legacy.sync",
                "risk_score": 58.0,
                "risk_level": "medium",
                "evidence_confidence_score": 35.0,
                "evidence_strength": "weak",
                "recommendations": ["Review unresolved call manually."],
            },
        ],
    )


def test_consolidation_evidence_traceability_and_release_readiness() -> None:
    ctx = _sample_context()
    out = build_deterministic_risk_assessment(ctx, RiskAssessmentInput(analysis_id=1))

    assert out.analysis_mode == "deterministic_fallback"
    # Findings 10 and 11 share (order.create, INTEGRATION) and must consolidate into 1 RiskItem
    order_items = [i for i in out.risk_items if "order.create" in i.title]
    assert len(order_items) == 1
    assert set(order_items[0].related_impact_finding_ids) == {10, 11}
    assert len(order_items[0].related_dependency_paths) == 2
    assert order_items[0].severity == ImpactLevel.CRITICAL
    assert order_items[0].confidence == RiskConfidence.HIGH

    # Unresolved / weak evidence finding 12 becomes EVIDENCE_QUALITY with human_review_required
    legacy_items = [i for i in out.risk_items if "legacy.sync" in i.title]
    assert len(legacy_items) == 1
    assert legacy_items[0].risk_category == RiskCategory.EVIDENCE_QUALITY
    assert legacy_items[0].human_review_required is True

    assert out.release_readiness.critical_count == 1
    assert len(out.release_readiness.release_blockers) == 1


def test_llm_merge_rejects_unsupported_claims_and_malformed_json() -> None:
    ctx = _sample_context()
    det = build_deterministic_risk_assessment(ctx, RiskAssessmentInput(analysis_id=1))

    out_mock, w_mock = merge_risk_llm_or_fallback("[mock:gpt-4o-mini] ok", det, ctx)
    assert out_mock.analysis_mode == "deterministic_fallback"
    assert w_mock

    out_bad, w_bad = merge_risk_llm_or_fallback("not json", det, ctx)
    assert out_bad.analysis_mode == "deterministic_fallback"
    assert w_bad

    # Unsupported file & finding_id must be rejected
    hallucinated = (
        '{"executive_summary": "Fake", "release_readiness_note": "Blocked", '
        '"additional_mitigations": [], "referenced_files": ["nonexistent.py"], "referenced_finding_ids": [999]}'
    )
    out_rej, w_rej = merge_risk_llm_or_fallback(hallucinated, det, ctx)
    assert out_rej.analysis_mode == "deterministic_fallback"
    assert any("unsupported" in w.lower() for w in w_rej)

    # Valid AI JSON accepted
    valid = (
        '{"executive_summary": "AI risk summary.", "release_readiness_note": "Review order.py.", '
        '"additional_mitigations": ["Run checkout smoke tests."], '
        '"referenced_files": ["order.py"], "referenced_finding_ids": [10]}'
    )
    out_ai, w_ai = merge_risk_llm_or_fallback(valid, det, ctx)
    assert out_ai.analysis_mode == "ai_assisted"
    assert w_ai == []
