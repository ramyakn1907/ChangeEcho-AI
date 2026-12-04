"""Evidence Quality Assessment and Risk Analysis API endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Analysis, ChangedFile, EvidenceRecord, GraphNode, ImpactFinding, ImpactLevel
from app.db.session import get_db
from app.schemas.risk import (
    EvidenceAssessmentResponse,
    EvidenceIssueResponse,
    EvidenceQualityResponse,
    RiskFactorResponse,
    RiskFindingResponse,
    RiskReportResponse,
    RiskStatisticsResponse,
    RiskWarningResponse,
)
from app.services.evidence_service import (
    EvidenceIssue,
    EvidenceStrength,
    FindingEvidenceAssessment,
    assess_evidence_quality,
    get_evidence_quality_report,
)
from app.services.risk_service import (
    FindingRiskAssessment,
    RiskFactor,
    analyze_finding_risk,
    generate_risk_report,
)

router = APIRouter()


def _get_analysis_or_404(db: Session, analysis_id: int) -> Analysis:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )
    return analysis


def _get_impact_findings_or_400(db: Session, analysis_id: int) -> list[ImpactFinding]:
    findings = list(
        db.execute(
            select(ImpactFinding)
            .where(ImpactFinding.analysis_id == analysis_id)
            .order_by(ImpactFinding.id.asc())
        )
        .scalars()
        .all()
    )
    if not findings:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Impact analysis must be completed before assessing evidence or risk.",
        )
    return findings


def _finding_to_dict(finding: ImpactFinding) -> dict[str, Any]:
    return {
        "id": finding.id,
        "origin_node_id": finding.origin_node_id,
        "affected_node_id": finding.affected_node_id,
        "affected_component": finding.affected_component,
        "affected_file_path": finding.affected_file_path,
        "impact_score": finding.impact_score,
        "impact_type": finding.impact_type,
        "evidence_reference": finding.evidence_reference,
        "impact_path": dict(finding.impact_path_json or {}),
        "metadata": dict(finding.metadata_json or {}),
    }


def _record_to_dict(rec: EvidenceRecord) -> dict[str, Any]:
    return {
        "id": rec.id,
        "source_type": rec.source_type,
        "source_reference": rec.source_reference,
        "content": rec.content,
        "confidence": rec.confidence,
        "metadata": dict(rec.metadata_json or {}),
    }


def _run_and_persist_evidence_assessment(
    db: Session,
    analysis: Analysis,
    findings: list[ImpactFinding],
) -> list[FindingEvidenceAssessment]:
    known_files = {
        row[0]
        for row in db.execute(
            select(ChangedFile.file_path).where(ChangedFile.analysis_id == analysis.id)
        ).all()
    }
    known_nodes = {
        row[0]
        for row in db.execute(
            select(GraphNode.node_identifier).where(GraphNode.analysis_id == analysis.id)
        ).all()
    }
    # Include affected/origin file paths from graph nodes if available
    for row in db.execute(
        select(GraphNode.metadata_json).where(GraphNode.analysis_id == analysis.id)
    ).all():
        fp = (row[0] or {}).get("file_path")
        if fp:
            known_files.add(fp)

    assessments: list[FindingEvidenceAssessment] = []
    now = datetime.now(timezone.utc)

    for finding in findings:
        records = list(finding.evidence_records)
        assessment = assess_evidence_quality(
            finding=_finding_to_dict(finding),
            records=[_record_to_dict(r) for r in records],
            known_files=known_files or None,
            known_nodes=known_nodes or None,
        )
        assessment.assessed_at = now

        # Update EvidenceRecord quality_status & assessed_confidence in-place
        val_by_id = {v.evidence_id: v for v in assessment.validated_records if v.evidence_id is not None}
        for rec in records:
            v = val_by_id.get(rec.id)
            if v is not None:
                rec.quality_status = v.quality_status
                rec.assessed_confidence = v.confidence
            else:
                rec.quality_status = "duplicate"
                rec.assessed_confidence = 0.0

        finding.evidence_strength = assessment.strength.value
        finding.evidence_confidence_score = assessment.confidence_score
        finding.evidence_assessment_json = {
            "total_records": assessment.total_records,
            "unique_records": assessment.unique_records,
            "duplicate_records": assessment.duplicate_records,
            "summary": assessment.summary,
            "assessed_at": now.isoformat(),
            "issues": [
                {
                    "issue_type": i.issue_type,
                    "description": i.description,
                    "finding_id": i.finding_id,
                    "evidence_ids": i.evidence_ids,
                    "importance": i.importance,
                    "suggested_investigation": i.suggested_investigation,
                }
                for i in assessment.issues
            ],
        }
        assessments.append(assessment)

    db.commit()
    return assessments


def _load_or_build_evidence_assessments(
    findings: list[ImpactFinding],
) -> list[FindingEvidenceAssessment]:
    assessments: list[FindingEvidenceAssessment] = []
    for f in findings:
        ea_json = f.evidence_assessment_json
        if not ea_json or f.evidence_strength is None or f.evidence_confidence_score is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Evidence assessment has not been run for this analysis yet.",
            )
        issues = [EvidenceIssue(**item) for item in ea_json.get("issues", [])]
        assessed_at_raw = ea_json.get("assessed_at")
        assessed_at = (
            datetime.fromisoformat(assessed_at_raw)
            if isinstance(assessed_at_raw, str)
            else datetime.now(timezone.utc)
        )
        assessments.append(
            FindingEvidenceAssessment(
                finding_id=f.id,
                strength=EvidenceStrength(f.evidence_strength),
                confidence_score=f.evidence_confidence_score,
                total_records=int(ea_json.get("total_records", 0)),
                unique_records=int(ea_json.get("unique_records", 0)),
                duplicate_records=int(ea_json.get("duplicate_records", 0)),
                issues=issues,
                summary=str(ea_json.get("summary", "")),
                assessed_at=assessed_at,
            )
        )
    return assessments


def _serialize_evidence_quality(
    finding: ImpactFinding,
    assessment: FindingEvidenceAssessment,
) -> EvidenceQualityResponse:
    return EvidenceQualityResponse(
        finding_id=finding.id,
        affected_component=finding.affected_component,
        strength=assessment.strength,
        confidence_score=assessment.confidence_score,
        total_records=assessment.total_records,
        unique_records=assessment.unique_records,
        duplicate_records=assessment.duplicate_records,
        summary=assessment.summary,
        issues=[
            EvidenceIssueResponse(
                issue_type=i.issue_type,
                description=i.description,
                finding_id=i.finding_id,
                evidence_ids=i.evidence_ids,
                importance=i.importance,
                suggested_investigation=i.suggested_investigation,
            )
            for i in assessment.issues
        ],
        assessed_at=assessment.assessed_at,
    )


def _serialize_risk_finding(r: FindingRiskAssessment) -> RiskFindingResponse:
    return RiskFindingResponse(
        finding_id=r.finding_id or 0,
        affected_component=r.affected_component,
        affected_file_path=r.affected_file_path,
        impact_score=r.impact_score,
        evidence_confidence_score=r.evidence_confidence_score,
        evidence_strength=r.evidence_strength,
        risk_score=r.risk_score,
        risk_level=r.risk_level,
        risk_factors=[
            RiskFactorResponse(
                factor_type=rf.factor_type,
                description=rf.description,
                weight=rf.weight,
                severity=rf.severity,
            )
            for rf in r.risk_factors
        ],
        risk_explanation=r.risk_explanation,
        recommendations=r.recommendations,
        low_confidence_warning=r.low_confidence_warning,
        assessed_at=r.assessed_at,
    )


@router.post(
    "/analyses/{analysis_id}/assess-evidence",
    response_model=EvidenceAssessmentResponse,
    status_code=status.HTTP_200_OK,
    summary="Assess evidence quality for an analysis",
)
def assess_evidence_endpoint(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> EvidenceAssessmentResponse:
    """Evaluate evidence completeness, conflicts, and confidence for all findings."""
    analysis = _get_analysis_or_404(db, analysis_id)
    findings = _get_impact_findings_or_400(db, analysis.id)
    assessments = _run_and_persist_evidence_assessment(db, analysis, findings)
    report = get_evidence_quality_report(analysis.id, assessments)

    return EvidenceAssessmentResponse(
        analysis_id=analysis.id,
        total_findings=report["total_findings"],
        average_confidence_score=report["average_confidence_score"],
        evidence_quality_distribution=report["evidence_quality_distribution"],
        total_issues=report["total_issues"],
        low_confidence_finding_ids=report["low_confidence_finding_ids"],
        assessments=[
            _serialize_evidence_quality(f, a) for f, a in zip(findings, assessments)
        ],
        issues=[
            EvidenceIssueResponse(
                issue_type=i.issue_type,
                description=i.description,
                finding_id=i.finding_id,
                evidence_ids=i.evidence_ids,
                importance=i.importance,
                suggested_investigation=i.suggested_investigation,
            )
            for i in report["issues"]
        ],
    )


@router.get(
    "/analyses/{analysis_id}/evidence-quality",
    response_model=EvidenceAssessmentResponse,
    status_code=status.HTTP_200_OK,
    summary="Get persisted evidence quality report",
)
def get_evidence_quality_endpoint(
    analysis_id: int,
    min_confidence: float | None = Query(default=None, ge=0.0, le=100.0),
    max_confidence: float | None = Query(default=None, ge=0.0, le=100.0),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> EvidenceAssessmentResponse:
    """Return persisted evidence quality report with optional confidence filtering."""
    analysis = _get_analysis_or_404(db, analysis_id)
    findings = _get_impact_findings_or_400(db, analysis.id)
    assessments = _load_or_build_evidence_assessments(findings)
    report = get_evidence_quality_report(analysis.id, assessments)

    paired = list(zip(findings, assessments))
    if min_confidence is not None:
        paired = [(f, a) for f, a in paired if a.confidence_score >= min_confidence]
    if max_confidence is not None:
        paired = [(f, a) for f, a in paired if a.confidence_score <= max_confidence]

    paged = paired[offset : offset + limit]
    return EvidenceAssessmentResponse(
        analysis_id=analysis.id,
        total_findings=len(paired),
        average_confidence_score=report["average_confidence_score"],
        evidence_quality_distribution=report["evidence_quality_distribution"],
        total_issues=report["total_issues"],
        low_confidence_finding_ids=report["low_confidence_finding_ids"],
        assessments=[_serialize_evidence_quality(f, a) for f, a in paged],
        issues=[
            EvidenceIssueResponse(
                issue_type=i.issue_type,
                description=i.description,
                finding_id=i.finding_id,
                evidence_ids=i.evidence_ids,
                importance=i.importance,
                suggested_investigation=i.suggested_investigation,
            )
            for i in report["issues"]
        ],
    )


@router.get(
    "/analyses/{analysis_id}/evidence-issues",
    response_model=list[EvidenceIssueResponse],
    status_code=status.HTTP_200_OK,
    summary="List evidence quality issues",
)
def get_evidence_issues_endpoint(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> list[EvidenceIssueResponse]:
    """Return all missing, invalid, or conflicting evidence issues for an analysis."""
    analysis = _get_analysis_or_404(db, analysis_id)
    findings = _get_impact_findings_or_400(db, analysis.id)
    assessments = _load_or_build_evidence_assessments(findings)
    issues: list[EvidenceIssueResponse] = []
    for a in assessments:
        for i in a.issues:
            issues.append(
                EvidenceIssueResponse(
                    issue_type=i.issue_type,
                    description=i.description,
                    finding_id=i.finding_id,
                    evidence_ids=i.evidence_ids,
                    importance=i.importance,
                    suggested_investigation=i.suggested_investigation,
                )
            )
    return issues


@router.post(
    "/analyses/{analysis_id}/analyze-risk",
    response_model=RiskReportResponse,
    status_code=status.HTTP_200_OK,
    summary="Run risk analysis for an analysis",
)
def analyze_risk_endpoint(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> RiskReportResponse:
    """Assess risk per finding (running evidence assessment first if needed) and persist results."""
    analysis = _get_analysis_or_404(db, analysis_id)
    findings = _get_impact_findings_or_400(db, analysis.id)

    # Ensure evidence assessment is up-to-date
    evidence_assessments = _run_and_persist_evidence_assessment(db, analysis, findings)

    # Count dependents per origin_node_id
    origin_counts: dict[str, int] = {}
    for f in findings:
        key = f.origin_node_id or ""
        origin_counts[key] = origin_counts.get(key, 0) + 1

    risk_assessments: list[FindingRiskAssessment] = []
    now = datetime.now(timezone.utc)
    warnings: list[RiskWarningResponse] = []

    for finding, ev_assessment in zip(findings, evidence_assessments):
        dep_count = origin_counts.get(finding.origin_node_id or "", 1)
        risk = analyze_finding_risk(
            finding=_finding_to_dict(finding),
            evidence_assessment=ev_assessment,
            dependent_count=dep_count,
        )
        risk.assessed_at = now
        if risk.low_confidence_warning:
            warnings.append(
                RiskWarningResponse(finding_id=finding.id, message=risk.low_confidence_warning)
            )

        finding.risk_score = risk.risk_score
        finding.risk_level = risk.risk_level.value
        finding.risk_assessment_json = {
            "risk_factors": [
                {
                    "factor_type": rf.factor_type,
                    "description": rf.description,
                    "weight": rf.weight,
                    "severity": rf.severity,
                }
                for rf in risk.risk_factors
            ],
            "risk_explanation": risk.risk_explanation,
            "recommendations": risk.recommendations,
            "low_confidence_warning": risk.low_confidence_warning,
            "assessed_at": now.isoformat(),
        }
        risk_assessments.append(risk)

    db.commit()
    report = generate_risk_report(analysis.id, risk_assessments, evidence_assessments)

    return RiskReportResponse(
        analysis_id=analysis.id,
        assessed_at=report["assessed_at"],
        total_findings=report["statistics"]["total_findings"],
        statistics=RiskStatisticsResponse(**report["statistics"]),
        highest_risk_findings=[
            _serialize_risk_finding(r) for r in report["highest_risk_findings"]
        ],
        low_confidence_findings=[
            _serialize_risk_finding(r) for r in report["low_confidence_findings"]
        ],
        missing_evidence_summary=report["missing_evidence_summary"],
        conflicting_evidence_summary=report["conflicting_evidence_summary"],
        recommended_actions=report["recommended_actions"],
        findings=[_serialize_risk_finding(r) for r in report["findings"]],
        warnings=warnings,
    )


def _load_risk_assessments(
    findings: list[ImpactFinding],
) -> tuple[list[FindingRiskAssessment], list[FindingEvidenceAssessment]]:
    ev_assessments = _load_or_build_evidence_assessments(findings)
    risk_assessments: list[FindingRiskAssessment] = []

    for f, ev in zip(findings, ev_assessments):
        ra_json = f.risk_assessment_json
        if not ra_json or f.risk_score is None or f.risk_level is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Risk analysis has not been run for this analysis yet.",
            )
        assessed_at_raw = ra_json.get("assessed_at")
        assessed_at = (
            datetime.fromisoformat(assessed_at_raw)
            if isinstance(assessed_at_raw, str)
            else datetime.now(timezone.utc)
        )
        risk_assessments.append(
            FindingRiskAssessment(
                finding_id=f.id,
                affected_component=f.affected_component,
                affected_file_path=f.affected_file_path,
                impact_score=f.impact_score,
                evidence_confidence_score=ev.confidence_score,
                evidence_strength=ev.strength,
                risk_score=f.risk_score,
                risk_level=ImpactLevel(f.risk_level),
                risk_factors=[RiskFactor(**rf) for rf in ra_json.get("risk_factors", [])],
                risk_explanation=str(ra_json.get("risk_explanation", "")),
                recommendations=list(ra_json.get("recommendations", [])),
                low_confidence_warning=ra_json.get("low_confidence_warning"),
                assessed_at=assessed_at,
            )
        )
    return risk_assessments, ev_assessments


@router.get(
    "/analyses/{analysis_id}/risk",
    response_model=RiskReportResponse,
    status_code=status.HTTP_200_OK,
    summary="Get persisted risk report",
)
def get_risk_report_endpoint(
    analysis_id: int,
    severity: ImpactLevel | None = Query(default=None, description="Filter by risk level."),
    min_confidence: float | None = Query(default=None, ge=0.0, le=100.0),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> RiskReportResponse:
    """Return persisted risk report with optional severity/confidence filtering and pagination."""
    analysis = _get_analysis_or_404(db, analysis_id)
    findings = _get_impact_findings_or_400(db, analysis.id)
    risk_assessments, ev_assessments = _load_risk_assessments(findings)
    report = generate_risk_report(analysis.id, risk_assessments, ev_assessments)

    filtered = report["findings"]
    if severity is not None:
        filtered = [r for r in filtered if r.risk_level == severity]
    if min_confidence is not None:
        filtered = [r for r in filtered if r.evidence_confidence_score >= min_confidence]

    paged = filtered[offset : offset + limit]
    warnings = [
        RiskWarningResponse(finding_id=r.finding_id, message=r.low_confidence_warning)
        for r in filtered
        if r.low_confidence_warning
    ]

    return RiskReportResponse(
        analysis_id=analysis.id,
        assessed_at=report["assessed_at"],
        total_findings=len(filtered),
        statistics=RiskStatisticsResponse(**report["statistics"]),
        highest_risk_findings=[
            _serialize_risk_finding(r) for r in report["highest_risk_findings"]
        ],
        low_confidence_findings=[
            _serialize_risk_finding(r) for r in report["low_confidence_findings"]
        ],
        missing_evidence_summary=report["missing_evidence_summary"],
        conflicting_evidence_summary=report["conflicting_evidence_summary"],
        recommended_actions=report["recommended_actions"],
        findings=[_serialize_risk_finding(r) for r in paged],
        warnings=warnings,
    )


@router.get(
    "/analyses/{analysis_id}/risk/statistics",
    response_model=RiskStatisticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get risk analysis statistics",
)
def get_risk_statistics_endpoint(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> RiskStatisticsResponse:
    """Return aggregate risk statistics for an analysis."""
    analysis = _get_analysis_or_404(db, analysis_id)
    findings = _get_impact_findings_or_400(db, analysis.id)
    risk_assessments, ev_assessments = _load_risk_assessments(findings)
    report = generate_risk_report(analysis.id, risk_assessments, ev_assessments)
    return RiskStatisticsResponse(**report["statistics"])


@router.get(
    "/analyses/{analysis_id}/risk/{finding_id}",
    response_model=RiskFindingResponse,
    status_code=status.HTTP_200_OK,
    summary="Get risk assessment for a single finding",
)
def get_finding_risk_endpoint(
    analysis_id: int,
    finding_id: int,
    db: Session = Depends(get_db),
) -> RiskFindingResponse:
    """Return risk assessment details for a specific ImpactFinding."""
    _get_analysis_or_404(db, analysis_id)
    finding = db.execute(
        select(ImpactFinding).where(
            ImpactFinding.id == finding_id,
            ImpactFinding.analysis_id == analysis_id,
        )
    ).scalar_one_or_none()
    if finding is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Impact finding with id {finding_id} was not found for analysis {analysis_id}.",
        )
    risk_assessments, _ = _load_risk_assessments([finding])
    return _serialize_risk_finding(risk_assessments[0])
