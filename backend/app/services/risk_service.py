"""Deterministic risk analysis, scoring, ranking, and recommendation service."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.db.models import ImpactLevel
from app.services.evidence_service import (
    DEFAULT_EVIDENCE_THRESHOLDS,
    EvidenceStrength,
    FindingEvidenceAssessment,
)

DEFAULT_RISK_THRESHOLDS: dict[ImpactLevel, float] = {
    ImpactLevel.CRITICAL: 80.0,
    ImpactLevel.HIGH: 60.0,
    ImpactLevel.MEDIUM: 40.0,
    ImpactLevel.LOW: 20.0,
    ImpactLevel.INFORMATIONAL: 0.0,
}

DEFAULT_RISK_WEIGHTS: dict[str, float] = {
    "impact_score_weight": 0.55,
    "direct_dependency_bonus": 12.0,
    "indirect_dependency_bonus": 6.0,
    "signature_change_bonus": 12.0,
    "circular_dependency_bonus": 10.0,
    "unresolved_exposure_bonus": 5.0,
    "multi_dependent_step": 2.5,
    "max_multi_dependent_bonus": 8.0,
    "evidence_confidence_weight": 0.10,
}


@dataclass(frozen=True)
class RiskFactor:
    """Single deterministic risk factor contributing to a finding's risk score."""

    factor_type: str
    description: str
    weight: float
    severity: str  # high | medium | low


@dataclass
class FindingRiskAssessment:
    """Complete risk assessment for a single ImpactFinding."""

    finding_id: int | None
    affected_component: str
    affected_file_path: str | None
    impact_score: float
    evidence_confidence_score: float
    evidence_strength: EvidenceStrength
    risk_score: float
    risk_level: ImpactLevel
    risk_factors: list[RiskFactor] = field(default_factory=list)
    risk_explanation: str = ""
    recommendations: list[str] = field(default_factory=list)
    low_confidence_warning: str | None = None
    assessed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


def identify_risk_factors(
    finding: dict[str, Any],
    evidence_assessment: FindingEvidenceAssessment,
    dependent_count: int = 1,
) -> list[RiskFactor]:
    """Identify deterministic risk factors from impact, graph, and evidence attributes."""
    factors: list[RiskFactor] = []
    meta = finding.get("metadata") or {}
    impact_path = finding.get("impact_path") or {}
    changed_sym = impact_path.get("changed_symbol") or {}
    rel_types = impact_path.get("relationship_types") or []

    impact_type = str(finding.get("impact_type") or "direct")
    impact_score = float(finding.get("impact_score") or 0.0)
    res_status = str(meta.get("resolution_status") or "resolved")
    in_cycle = bool(meta.get("in_cycle", False))
    # Added symbols have no previous contract; this also corrects findings persisted before
    # impact analysis stopped flagging them (their changed_symbol still says True).
    sig_changed = bool(changed_sym.get("signature_changed", False)) and (
        str(changed_sym.get("change_type") or "").lower() != "added"
    )

    if impact_type == "direct":
        factors.append(
            RiskFactor(
                factor_type="direct_dependency",
                description="Affected component has a direct 1-hop dependency on changed code.",
                weight=DEFAULT_RISK_WEIGHTS["direct_dependency_bonus"],
                severity="high",
            )
        )
    elif impact_type == "indirect":
        factors.append(
            RiskFactor(
                factor_type="indirect_dependency",
                description="Affected component is transitively connected to changed code.",
                weight=DEFAULT_RISK_WEIGHTS["indirect_dependency_bonus"],
                severity="medium",
            )
        )

    if sig_changed:
        factors.append(
            RiskFactor(
                factor_type="signature_change",
                description="Origin symbol signature or decorators were modified.",
                weight=DEFAULT_RISK_WEIGHTS["signature_change_bonus"],
                severity="high",
            )
        )

    if in_cycle:
        factors.append(
            RiskFactor(
                factor_type="circular_dependency",
                description="Component participates in a circular import cycle.",
                weight=DEFAULT_RISK_WEIGHTS["circular_dependency_bonus"],
                severity="high",
            )
        )

    if "INHERITS" in rel_types:
        factors.append(
            RiskFactor(
                factor_type="class_inheritance",
                description="Affected class inherits from a modified base class.",
                weight=0.0,
                severity="medium",
            )
        )

    if dependent_count > 1:
        bonus = min(
            DEFAULT_RISK_WEIGHTS["max_multi_dependent_bonus"],
            (dependent_count - 1) * DEFAULT_RISK_WEIGHTS["multi_dependent_step"],
        )
        factors.append(
            RiskFactor(
                factor_type="multiple_dependents",
                description=f"Changed origin affects {dependent_count} components across the repository.",
                weight=bonus,
                severity="medium",
            )
        )

    if res_status == "unresolved" or impact_type == "unresolved":
        factors.append(
            RiskFactor(
                factor_type="unresolved_relationship",
                description="Dependency edge is unresolved statically, introducing uncertainty.",
                weight=DEFAULT_RISK_WEIGHTS["unresolved_exposure_bonus"],
                severity="medium",
            )
        )

    if evidence_assessment.confidence_score < DEFAULT_EVIDENCE_THRESHOLDS[EvidenceStrength.MODERATE]:
        factors.append(
            RiskFactor(
                factor_type="low_evidence_confidence",
                description=(
                    f"Evidence confidence is {evidence_assessment.confidence_score}/100 "
                    f"({evidence_assessment.strength.value})."
                ),
                weight=0.0,
                severity="medium" if impact_score >= 60.0 else "low",
            )
        )

    return factors


def calculate_risk_score(
    impact_score: float,
    evidence_confidence: float,
    risk_factors: list[RiskFactor],
    weights: dict[str, float] | None = None,
) -> float:
    """Compute a deterministic 0-100 risk score separate from impact and confidence scores."""
    w = weights or DEFAULT_RISK_WEIGHTS
    base = impact_score * w["impact_score_weight"]
    factor_sum = sum(f.weight for f in risk_factors)
    confidence_adj = evidence_confidence * w["evidence_confidence_weight"]
    total = base + factor_sum + confidence_adj
    return round(max(0.0, min(100.0, total)), 2)


def classify_risk_level(
    risk_score: float,
    thresholds: dict[ImpactLevel, float] | None = None,
) -> ImpactLevel:
    """Classify risk level from normalized 0-100 risk score."""
    t = thresholds or DEFAULT_RISK_THRESHOLDS
    if risk_score >= t[ImpactLevel.CRITICAL]:
        return ImpactLevel.CRITICAL
    if risk_score >= t[ImpactLevel.HIGH]:
        return ImpactLevel.HIGH
    if risk_score >= t[ImpactLevel.MEDIUM]:
        return ImpactLevel.MEDIUM
    if risk_score >= t[ImpactLevel.LOW]:
        return ImpactLevel.LOW
    return ImpactLevel.INFORMATIONAL


def generate_risk_recommendations(
    finding: dict[str, Any],
    risk_factors: list[RiskFactor],
) -> list[str]:
    """Generate deterministic investigation recommendations grounded in detected risk factors."""
    recs: list[str] = []
    factor_types = {f.factor_type for f in risk_factors}
    impact_path = finding.get("impact_path") or {}
    rel_types = impact_path.get("relationship_types") or []
    affected_file = finding.get("affected_file_path")

    if "signature_change" in factor_types:
        recs.append("Review the modified function or class signature and verify all call sites.")
    if "CALLS" in rel_types:
        recs.append("Inspect callers of the changed function or method for argument and return expectations.")
    if "class_inheritance" in factor_types or "INHERITS" in rel_types:
        recs.append("Validate subclasses inheriting from the modified class for overridden or broken contracts.")
    if "circular_dependency" in factor_types:
        recs.append("Investigate circular imports involving this module to prevent initialization-order regressions.")
    if "unresolved_relationship" in factor_types:
        recs.append("Review unresolved or dynamic dependency relationships manually.")
    if "low_evidence_confidence" in factor_types:
        recs.append("Inspect incomplete or conflicting evidence records before finalizing impact decisions.")
    if affected_file:
        recs.append(f"Add or run targeted regression tests covering {affected_file}.")
    else:
        recs.append("Add targeted regression tests for the affected component.")

    # Preserve order while deduplicating
    seen: set[str] = set()
    unique_recs: list[str] = []
    for r in recs:
        if r not in seen:
            seen.add(r)
            unique_recs.append(r)
    return unique_recs


def generate_risk_explanation(
    finding: dict[str, Any],
    risk_level: ImpactLevel,
    risk_score: float,
    risk_factors: list[RiskFactor],
    evidence_assessment: FindingEvidenceAssessment,
) -> tuple[str, str | None]:
    """Generate a transparent risk explanation and optional low-confidence warning."""
    component = finding.get("affected_component") or "unknown_component"
    impact_score = float(finding.get("impact_score") or 0.0)
    factor_names = ", ".join(f.factor_type for f in risk_factors) or "baseline_exposure"

    warning: str | None = None
    if evidence_assessment.confidence_score < DEFAULT_EVIDENCE_THRESHOLDS[EvidenceStrength.MODERATE]:
        warning = (
            f"Low evidence confidence ({evidence_assessment.confidence_score}/100, "
            f"{evidence_assessment.strength.value}): verify supporting paths manually."
        )

    explanation = (
        f"{component} is classified as {risk_level.value.upper()} risk "
        f"(risk_score={risk_score}/100, impact_score={impact_score}/100, "
        f"evidence_confidence={evidence_assessment.confidence_score}/100) "
        f"driven by: {factor_names}."
    )
    if warning:
        explanation = f"{explanation} Warning: {warning}"
    return explanation, warning


def analyze_finding_risk(
    finding: dict[str, Any],
    evidence_assessment: FindingEvidenceAssessment,
    dependent_count: int = 1,
) -> FindingRiskAssessment:
    """Assess risk for a single ImpactFinding given its evidence assessment."""
    impact_score = float(finding.get("impact_score") or 0.0)
    factors = identify_risk_factors(finding, evidence_assessment, dependent_count=dependent_count)
    score = calculate_risk_score(
        impact_score=impact_score,
        evidence_confidence=evidence_assessment.confidence_score,
        risk_factors=factors,
    )
    level = classify_risk_level(score)
    explanation, warning = generate_risk_explanation(
        finding=finding,
        risk_level=level,
        risk_score=score,
        risk_factors=factors,
        evidence_assessment=evidence_assessment,
    )
    recommendations = generate_risk_recommendations(finding, factors)

    return FindingRiskAssessment(
        finding_id=finding.get("id"),
        affected_component=str(finding.get("affected_component") or ""),
        affected_file_path=finding.get("affected_file_path"),
        impact_score=impact_score,
        evidence_confidence_score=evidence_assessment.confidence_score,
        evidence_strength=evidence_assessment.strength,
        risk_score=score,
        risk_level=level,
        risk_factors=factors,
        risk_explanation=explanation,
        recommendations=recommendations,
        low_confidence_warning=warning,
    )


def rank_risks(assessments: list[FindingRiskAssessment]) -> list[FindingRiskAssessment]:
    """Rank risk assessments deterministically by risk_score desc, impact_score desc."""
    return sorted(
        assessments,
        key=lambda r: (-r.risk_score, -r.impact_score, r.affected_component),
    )


def aggregate_analysis_risks(assessments: list[FindingRiskAssessment]) -> dict[str, Any]:
    """Compute aggregate risk and evidence-quality distributions across findings."""
    risk_dist: dict[str, int] = {level.value: 0 for level in ImpactLevel}
    evidence_dist: dict[str, int] = {strength.value: 0 for strength in EvidenceStrength}
    scores: list[float] = []
    confidences: list[float] = []
    low_confidence_count = 0

    for a in assessments:
        risk_dist[a.risk_level.value] = risk_dist.get(a.risk_level.value, 0) + 1
        evidence_dist[a.evidence_strength.value] = (
            evidence_dist.get(a.evidence_strength.value, 0) + 1
        )
        scores.append(a.risk_score)
        confidences.append(a.evidence_confidence_score)
        if a.low_confidence_warning is not None:
            low_confidence_count += 1

    return {
        "total_findings": len(assessments),
        "risk_distribution": risk_dist,
        "evidence_quality_distribution": evidence_dist,
        "average_risk_score": round(sum(scores) / len(scores), 2) if scores else 0.0,
        "highest_risk_score": max(scores) if scores else 0.0,
        "average_evidence_confidence": round(sum(confidences) / len(confidences), 2)
        if confidences
        else 0.0,
        "low_confidence_findings_count": low_confidence_count,
    }


def generate_risk_report(
    analysis_id: int,
    risk_assessments: list[FindingRiskAssessment],
    evidence_assessments: list[FindingEvidenceAssessment],
) -> dict[str, Any]:
    """Build a structured risk report separating measured metrics from explanations/recommendations."""
    ranked = rank_risks(risk_assessments)
    stats = aggregate_analysis_risks(ranked)

    missing_summary: dict[str, int] = {}
    conflicting_summary: dict[str, int] = {}
    for ev in evidence_assessments:
        for issue in ev.issues:
            if issue.issue_type.startswith("conflicting"):
                conflicting_summary[issue.issue_type] = (
                    conflicting_summary.get(issue.issue_type, 0) + 1
                )
            else:
                missing_summary[issue.issue_type] = missing_summary.get(issue.issue_type, 0) + 1

    all_recs: list[str] = []
    seen_recs: set[str] = set()
    for r in ranked:
        for rec in r.recommendations:
            if rec not in seen_recs:
                seen_recs.add(rec)
                all_recs.append(rec)

    return {
        "analysis_id": analysis_id,
        "assessed_at": datetime.now(timezone.utc),
        "statistics": stats,
        "highest_risk_findings": ranked[:5],
        "low_confidence_findings": [r for r in ranked if r.low_confidence_warning is not None],
        "missing_evidence_summary": missing_summary,
        "conflicting_evidence_summary": conflicting_summary,
        "recommended_actions": all_recs,
        "findings": ranked,
    }
