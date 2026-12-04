"""Risk Assessment reasoning service interpreting persisted impact, evidence, and risk data."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from app.agents.context import AnalysisContext
from app.db.models import ImpactLevel
from app.schemas.risk_assessment import (
    RiskAssessmentInput,
    RiskAssessmentOutput,
    RiskAssessmentSummary,
    RiskCategory,
    RiskConfidence,
    RiskEvidenceReference,
    RiskItem,
    RiskMitigation,
)


class _RiskLLMPayload(BaseModel):
    """Validated JSON structure expected from an LLM provider."""

    executive_summary: str = Field(..., min_length=1)
    release_readiness_note: str = Field(..., min_length=1)
    additional_mitigations: list[str] = Field(default_factory=list)
    referenced_files: list[str] = Field(default_factory=list)
    referenced_finding_ids: list[int] = Field(default_factory=list)


def _confidence_tier(score: float, has_evidence: bool) -> RiskConfidence:
    if not has_evidence or score < 30.0:
        return RiskConfidence.INSUFFICIENT
    if score >= 80.0:
        return RiskConfidence.HIGH
    if score >= 55.0:
        return RiskConfidence.MODERATE
    return RiskConfidence.LOW


def _infer_risk_category(finding: dict[str, Any], risk_entry: dict[str, Any] | None) -> RiskCategory:
    impact_path = finding.get("impact_path") or {}
    rel_types = set(impact_path.get("relationship_types") or [])
    changed_sym = impact_path.get("changed_symbol") or {}
    ev_strength = str((risk_entry or {}).get("evidence_strength") or "")

    if ev_strength in {"weak", "insufficient", "conflicting"} or finding.get("impact_type") == "unresolved":
        return RiskCategory.EVIDENCE_QUALITY
    if "INHERITS" in rel_types or "IMPORTS" in rel_types:
        return RiskCategory.DEPENDENCY
    if changed_sym.get("signature_changed"):
        return RiskCategory.INTEGRATION
    if "CALLS" in rel_types:
        return RiskCategory.REGRESSION
    return RiskCategory.RELEASE_READINESS


def _severity_from_value(raw: str | None) -> ImpactLevel:
    if not raw:
        return ImpactLevel.MEDIUM
    try:
        return ImpactLevel(raw.lower())
    except ValueError:
        return ImpactLevel.MEDIUM


def _severity_rank(level: ImpactLevel) -> int:
    return {
        ImpactLevel.CRITICAL: 5,
        ImpactLevel.HIGH: 4,
        ImpactLevel.MEDIUM: 3,
        ImpactLevel.LOW: 2,
        ImpactLevel.INFORMATIONAL: 1,
    }.get(level, 0)


def build_deterministic_risk_assessment(
    context: AnalysisContext,
    task_input: RiskAssessmentInput,
) -> RiskAssessmentOutput:
    """Interpret existing deterministic risk, impact, evidence, and agent outputs."""
    valid_file_paths = {str(f.get("file_path")) for f in context.changed_files if f.get("file_path")}
    for imp in context.impact_findings:
        if imp.get("affected_file_path"):
            valid_file_paths.add(str(imp["affected_file_path"]))

    evidence_by_finding: dict[int, list[dict[str, Any]]] = {}
    for ev in context.evidence_records:
        fid = ev.get("finding_id")
        if fid is not None:
            evidence_by_finding.setdefault(int(fid), []).append(ev)

    risk_by_finding: dict[int, dict[str, Any]] = {}
    for rf in context.risk_findings:
        fid = rf.get("finding_id")
        if fid is not None:
            risk_by_finding[int(fid)] = rf

    # Index valid evidence references
    ev_ref_objects: list[RiskEvidenceReference] = []
    seen_ref_ids: set[str] = set()

    def _add_ev_ref(ref_id: str, source_type: str, file_path: str | None, desc: str) -> None:
        if ref_id not in seen_ref_ids:
            seen_ref_ids.add(ref_id)
            ev_ref_objects.append(
                RiskEvidenceReference(
                    reference_id=ref_id,
                    source_type=source_type,
                    file_path=file_path,
                    description=desc,
                )
            )

    if not context.impact_findings and not context.risk_findings and not context.changed_files:
        summary = RiskAssessmentSummary(
            overall_risk_level=ImpactLevel.INFORMATIONAL,
            release_readiness_note="Insufficient analysis data: no changed files or impact findings available.",
        )
        return RiskAssessmentOutput(
            executive_summary="Rule-based risk assessment: no change or impact findings available to evaluate.",
            analysis_mode="deterministic_fallback",
            risk_items=[],
            release_readiness=summary,
            confidence_assessment=15.0,
            limitations=[
                "Rule-based deterministic risk interpretation only.",
                "No impact findings or changed files were present in AnalysisContext.",
            ],
        )

    # Consolidate / deduplicate by (affected_component, risk_category)
    grouped_items: dict[tuple[str, RiskCategory], dict[str, Any]] = {}

    for imp in context.impact_findings:
        fid = imp.get("id")
        risk_entry = risk_by_finding.get(int(fid)) if fid is not None else None
        category = _infer_risk_category(imp, risk_entry)
        component = str(imp.get("affected_component") or "unknown_component")
        key = (component, category)

        severity = _severity_from_value(
            (risk_entry or {}).get("risk_level") or imp.get("impact_level")
        )
        conf_score = float(
            (risk_entry or {}).get("evidence_confidence_score")
            if (risk_entry or {}).get("evidence_confidence_score") is not None
            else (imp.get("evidence_confidence_score") or 50.0)
        )
        impact_path = imp.get("impact_path") or {}
        path_nodes = list(impact_path.get("path_nodes") or [])
        changed_sym = impact_path.get("changed_symbol") or {}

        item_refs: list[str] = []
        if fid is not None:
            ref_id = f"impact_finding:{fid}"
            item_refs.append(ref_id)
            _add_ev_ref(ref_id, "impact_finding", imp.get("affected_file_path"), component)
            for ev in evidence_by_finding.get(int(fid), []):
                if ev.get("id") is not None:
                    ev_ref_id = f"evidence_record:{ev['id']}"
                    item_refs.append(ev_ref_id)
                    _add_ev_ref(ev_ref_id, "evidence_record", imp.get("affected_file_path"), str(ev.get("source_reference") or ""))
        if risk_entry is not None and fid is not None:
            r_ref_id = f"risk_finding:{fid}"
            item_refs.append(r_ref_id)
            _add_ev_ref(r_ref_id, "risk_finding", imp.get("affected_file_path"), f"risk_score={risk_entry.get('risk_score')}")

        has_evidence = len(item_refs) > 0
        if not has_evidence:
            conf_score = min(conf_score, 25.0)
        conf_tier = _confidence_tier(conf_score, has_evidence)

        mitigations: list[RiskMitigation] = []
        if task_input.include_mitigations:
            for rec in (risk_entry or {}).get("recommendations") or []:
                mitigations.append(
                    RiskMitigation(
                        action=str(rec),
                        priority="high" if severity in {ImpactLevel.CRITICAL, ImpactLevel.HIGH} else "medium",
                        target_component=component,
                        rationale=f"Grounded in {category.value} risk for {component}.",
                    )
                )
            if not mitigations:
                mitigations.append(
                    RiskMitigation(
                        action=f"Review changes affecting '{component}' and run targeted regression tests.",
                        priority="high" if severity in {ImpactLevel.CRITICAL, ImpactLevel.HIGH} else "medium",
                        target_component=component,
                        rationale="Derived from traced dependency relationship.",
                    )
                )

        if key not in grouped_items:
            grouped_items[key] = {
                "component": component,
                "category": category,
                "severity": severity,
                "confidence_score": conf_score,
                "confidence_tier": conf_tier,
                "files": set([imp["affected_file_path"]] if imp.get("affected_file_path") else []),
                "symbols": set([changed_sym["name"]] if changed_sym.get("name") else []),
                "finding_ids": [int(fid)] if fid is not None else [],
                "paths": [path_nodes] if path_nodes else [],
                "refs": list(item_refs),
                "explanations": [str(imp.get("explanation") or "")],
                "mitigations": mitigations,
                "has_evidence": has_evidence,
            }
        else:
            bucket = grouped_items[key]
            if _severity_rank(severity) > _severity_rank(bucket["severity"]):
                bucket["severity"] = severity
            bucket["confidence_score"] = min(bucket["confidence_score"], conf_score)
            bucket["confidence_tier"] = _confidence_tier(bucket["confidence_score"], bucket["has_evidence"] or has_evidence)
            if imp.get("affected_file_path"):
                bucket["files"].add(imp["affected_file_path"])
            if changed_sym.get("name"):
                bucket["symbols"].add(changed_sym["name"])
            if fid is not None and int(fid) not in bucket["finding_ids"]:
                bucket["finding_ids"].append(int(fid))
            if path_nodes and path_nodes not in bucket["paths"]:
                bucket["paths"].append(path_nodes)
            for r in item_refs:
                if r not in bucket["refs"]:
                    bucket["refs"].append(r)

    risk_items: list[RiskItem] = []
    for idx, ((component, category), bucket) in enumerate(grouped_items.items(), start=1):
        sev: ImpactLevel = bucket["severity"]
        conf_score = round(float(bucket["confidence_score"]), 2)
        conf_tier: RiskConfidence = bucket["confidence_tier"]
        human_review = (
            sev in {ImpactLevel.CRITICAL, ImpactLevel.HIGH}
            or conf_score < task_input.require_human_review_threshold
            or category == RiskCategory.EVIDENCE_QUALITY
        )
        uncertainty_note = (
            "Evidence is incomplete or weak; manual verification is recommended."
            if conf_tier in {RiskConfidence.LOW, RiskConfidence.INSUFFICIENT}
            else "Supported by persisted dependency and diff evidence."
        )
        explanation = (
            f"What changed: {', '.join(sorted(bucket['symbols'])) or 'repository code'}. "
            f"Why it matters: {bucket['explanations'][0]} "
            f"Affected: {component}. "
            f"Uncertainty: {uncertainty_note}"
        )

        risk_items.append(
            RiskItem(
                risk_id=f"risk_{idx}",
                title=f"{category.value.replace('_', ' ').title()} concern in {component}",
                description=bucket["explanations"][0] or f"Potential {category.value} risk on {component}.",
                risk_category=category,
                severity=sev,
                confidence=conf_tier,
                confidence_score=conf_score,
                affected_files=sorted(bucket["files"]),
                affected_symbols=sorted(bucket["symbols"]),
                related_impact_finding_ids=bucket["finding_ids"],
                related_dependency_paths=bucket["paths"],
                evidence_references=bucket["refs"],
                potential_consequences=[
                    f"Downstream behavior in {component} may be affected if assumptions changed."
                ],
                recommended_mitigations=bucket["mitigations"],
                human_review_required=human_review,
                traceable_explanation=explanation,
            )
        )

    risk_items.sort(key=lambda r: (-_severity_rank(r.severity), -r.confidence_score, r.risk_id))

    # Release readiness summary
    counts = {lvl: 0 for lvl in ImpactLevel}
    high_conf = 0
    low_conf = 0
    unresolved_count = 0
    req_mitigations: list[str] = []
    review_recs: list[str] = []
    blockers: list[str] = []

    for item in risk_items:
        counts[item.severity] += 1
        if item.confidence in {RiskConfidence.HIGH, RiskConfidence.MODERATE}:
            high_conf += 1
        else:
            low_conf += 1
        if item.risk_category == RiskCategory.EVIDENCE_QUALITY:
            unresolved_count += 1
        for m in item.recommended_mitigations:
            if m.action not in req_mitigations:
                req_mitigations.append(m.action)
        if item.human_review_required:
            review_recs.append(f"Review {item.risk_id} ({item.title}, severity={item.severity.value}).")
        if item.severity == ImpactLevel.CRITICAL and item.confidence == RiskConfidence.HIGH:
            blockers.append(
                f"Critical high-confidence concern on '{item.title}' backed by {len(item.evidence_references)} evidence reference(s)."
            )

    existing_scores = [float(rf["risk_score"]) for rf in context.risk_findings if rf.get("risk_score") is not None]
    avg_risk = round(sum(existing_scores) / len(existing_scores), 2) if existing_scores else 0.0
    max_risk = max(existing_scores) if existing_scores else 0.0

    overall_level = (
        risk_items[0].severity if risk_items else ImpactLevel.INFORMATIONAL
    )
    readiness_note = (
        f"{len(blockers)} release blocker(s) backed by critical high-confidence evidence."
        if blockers
        else "No critical high-confidence release blockers identified; complete recommended mitigations and reviews before release."
    )

    summary = RiskAssessmentSummary(
        overall_risk_level=overall_level,
        existing_average_risk_score=avg_risk,
        existing_highest_risk_score=max_risk,
        critical_count=counts[ImpactLevel.CRITICAL],
        high_count=counts[ImpactLevel.HIGH],
        medium_count=counts[ImpactLevel.MEDIUM],
        low_count=counts[ImpactLevel.LOW],
        informational_count=counts[ImpactLevel.INFORMATIONAL],
        high_confidence_concerns_count=high_conf,
        low_confidence_concerns_count=low_conf,
        unresolved_dependencies_count=unresolved_count,
        required_mitigations=req_mitigations[:10],
        human_review_recommendations=review_recs[:10],
        release_blockers=blockers,
        release_readiness_note=readiness_note,
    )

    avg_conf = (
        round(sum(r.confidence_score for r in risk_items) / len(risk_items), 2)
        if risk_items
        else 50.0
    )
    exec_summary = (
        f"Rule-based risk assessment: identified {len(risk_items)} consolidated risk item(s) "
        f"(overall={overall_level.value}, existing_avg_risk={avg_risk}/100, "
        f"release_blockers={len(blockers)})."
    )

    return RiskAssessmentOutput(
        executive_summary=exec_summary,
        analysis_mode="deterministic_fallback",
        risk_items=risk_items,
        evidence_references=ev_ref_objects,
        release_readiness=summary,
        confidence_assessment=avg_conf,
        limitations=[
            "Rule-based deterministic risk interpretation used.",
            "Risk scores are deterministic exposure metrics, not statistical failure probabilities.",
        ],
    )


def build_risk_assessment_prompt(
    context: AnalysisContext,
    deterministic: RiskAssessmentOutput,
) -> str:
    """Build a bounded, secret-free prompt for LLM-assisted risk reasoning."""
    cu_res = context.previous_agent_results.get("change_understanding")
    di_res = context.previous_agent_results.get("dependency_impact")
    cu_summary = (
        cu_res.summary
        if cu_res is not None
        else context.execution_metadata.get("latest_change_understanding_summary")
    )
    di_summary = (
        di_res.summary
        if di_res is not None
        else context.execution_metadata.get("latest_dependency_impact_summary")
    )

    top_impacts = context.impact_findings[:20]
    top_paths = [
        (imp.get("impact_path") or {}).get("path_nodes", [])
        for imp in top_impacts[:15]
        if (imp.get("impact_path") or {}).get("path_nodes")
    ]
    top_components = [imp.get("affected_component") for imp in top_impacts[:15]]

    payload = {
        "analysis_id": context.analysis_id,
        "change_understanding_summary": cu_summary,
        "dependency_impact_summary": di_summary,
        "top_impact_findings": top_impacts,
        "top_dependency_paths": top_paths,
        "top_affected_components": top_components,
        "existing_risk_summary": context.risk_findings[:20],
        "release_readiness": deterministic.release_readiness.model_dump(),
    }
    return (
        "Interpret the existing risk and impact artifacts. Do NOT invent files, finding IDs, or "
        "vulnerabilities. Return ONLY valid JSON with keys: executive_summary (string), "
        "release_readiness_note (string), additional_mitigations (list of strings), "
        "referenced_files (list of strings), referenced_finding_ids (list of ints).\n\n"
        f"{json.dumps(payload)}"
    )


def merge_risk_llm_or_fallback(
    llm_content: str,
    fallback: RiskAssessmentOutput,
    context: AnalysisContext,
) -> tuple[RiskAssessmentOutput, list[str]]:
    """Validate LLM JSON output and reject unsupported file/finding claims."""
    warnings: list[str] = []
    stripped = llm_content.strip()
    if stripped.startswith("[mock:"):
        warnings.append(
            "Mock LLM provider active; using deterministic risk interpretation."
        )
        return fallback, warnings

    try:
        parsed = json.loads(stripped)
        payload = _RiskLLMPayload.model_validate(parsed)
    except Exception:
        warnings.append(
            "LLM returned malformed or non-JSON output; reverted to deterministic risk fallback."
        )
        return fallback, warnings

    known_files = {str(f.get("file_path")) for f in context.changed_files if f.get("file_path")}
    for imp in context.impact_findings:
        if imp.get("affected_file_path"):
            known_files.add(str(imp["affected_file_path"]))
    known_finding_ids = {int(imp["id"]) for imp in context.impact_findings if imp.get("id") is not None}

    if any(fp not in known_files for fp in payload.referenced_files) or any(
        fid not in known_finding_ids for fid in payload.referenced_finding_ids
    ):
        warnings.append(
            "LLM referenced unsupported files or finding IDs; rejected AI narrative and reverted to deterministic fallback."
        )
        return fallback, warnings

    updated_readiness = fallback.release_readiness.model_copy(
        update={
            "release_readiness_note": payload.release_readiness_note,
            "required_mitigations": list(
                dict.fromkeys(
                    [*fallback.release_readiness.required_mitigations, *payload.additional_mitigations]
                )
            ),
        }
    )

    merged = fallback.model_copy(
        update={
            "executive_summary": payload.executive_summary,
            "analysis_mode": "ai_assisted",
            "release_readiness": updated_readiness,
            "limitations": [
                "AI-assisted risk narrative validated against persisted findings and evidence.",
                "Risk scores are deterministic exposure metrics, not statistical failure probabilities.",
            ],
        }
    )
    return merged, warnings
