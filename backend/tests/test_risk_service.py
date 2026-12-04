"""Unit tests for the Deterministic Risk Analysis Engine."""

from app.db.models import ImpactLevel
from app.services.evidence_service import EvidenceStrength, FindingEvidenceAssessment
from app.services.risk_service import (
    aggregate_analysis_risks,
    analyze_finding_risk,
    classify_risk_level,
    rank_risks,
)


def _ev(strength: EvidenceStrength, confidence: float) -> FindingEvidenceAssessment:
    return FindingEvidenceAssessment(
        finding_id=1,
        strength=strength,
        confidence_score=confidence,
        total_records=1,
        unique_records=1,
        duplicate_records=0,
    )


def test_low_impact_strong_evidence_vs_high_impact_weak_evidence() -> None:
    low_finding = {
        "id": 1,
        "affected_component": "utils.helper",
        "affected_file_path": "utils.py",
        "impact_score": 25.0,
        "impact_type": "indirect",
        "impact_path": {"relationship_types": ["IMPORTS"], "changed_symbol": {"signature_changed": False}},
        "metadata": {"resolution_status": "resolved", "in_cycle": False},
    }
    high_weak_finding = {
        "id": 2,
        "affected_component": "checkout.submit",
        "affected_file_path": "checkout.py",
        "impact_score": 88.0,
        "impact_type": "direct",
        "impact_path": {"relationship_types": ["CALLS"], "changed_symbol": {"signature_changed": True}},
        "metadata": {"resolution_status": "resolved", "in_cycle": True},
    }

    low_risk = analyze_finding_risk(low_finding, _ev(EvidenceStrength.STRONG, 95.0))
    assert low_risk.risk_level in {ImpactLevel.LOW, ImpactLevel.MEDIUM}
    assert low_risk.low_confidence_warning is None

    high_weak_risk = analyze_finding_risk(
        high_weak_finding,
        _ev(EvidenceStrength.WEAK, 35.0),
        dependent_count=3,
    )
    assert high_weak_risk.risk_level == ImpactLevel.CRITICAL
    assert high_weak_risk.low_confidence_warning is not None
    assert "Warning:" in high_weak_risk.risk_explanation
    assert high_weak_risk.impact_score == 88.0
    assert high_weak_risk.evidence_confidence_score == 35.0
    assert high_weak_risk.risk_score != high_weak_risk.impact_score


def test_risk_factors_recommendations_ranking_and_aggregation() -> None:
    finding = {
        "id": 3,
        "affected_component": "child.User",
        "affected_file_path": "child.py",
        "impact_score": 70.0,
        "impact_type": "unresolved",
        "impact_path": {
            "relationship_types": ["INHERITS", "CALLS"],
            "changed_symbol": {"signature_changed": True},
        },
        "metadata": {"resolution_status": "unresolved", "in_cycle": True},
    }
    risk = analyze_finding_risk(finding, _ev(EvidenceStrength.WEAK, 40.0), dependent_count=2)
    factor_types = {f.factor_type for f in risk.risk_factors}
    assert {
        "signature_change",
        "circular_dependency",
        "class_inheritance",
        "multiple_dependents",
        "unresolved_relationship",
        "low_evidence_confidence",
    }.issubset(factor_types)

    joined_recs = " ".join(risk.recommendations).lower()
    assert "signature" in joined_recs
    assert "subclasses" in joined_recs
    assert "circular" in joined_recs
    assert "unresolved" in joined_recs
    assert "regression tests" in joined_recs

    ranked = rank_risks([risk])
    assert len(ranked) == 1
    agg = aggregate_analysis_risks(ranked)
    assert agg["total_findings"] == 1
    assert agg["low_confidence_findings_count"] == 1

    assert classify_risk_level(85.0) == ImpactLevel.CRITICAL
    assert classify_risk_level(65.0) == ImpactLevel.HIGH
    assert classify_risk_level(45.0) == ImpactLevel.MEDIUM
    assert classify_risk_level(25.0) == ImpactLevel.LOW
    assert classify_risk_level(10.0) == ImpactLevel.INFORMATIONAL
