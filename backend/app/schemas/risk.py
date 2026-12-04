"""Pydantic v2 schemas for Evidence Quality Assessment and Risk Analysis APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from app.db.models import ImpactLevel
from app.services.evidence_service import EvidenceStrength


class EvidenceIssueResponse(BaseModel):
    """Structured missing, invalid, or conflicting evidence issue."""

    issue_type: str
    description: str
    finding_id: Optional[int] = None
    evidence_ids: list[int] = Field(default_factory=list)
    importance: str
    suggested_investigation: str


class EvidenceQualityResponse(BaseModel):
    """Per-finding evidence quality assessment result."""

    finding_id: int
    affected_component: str
    strength: EvidenceStrength
    confidence_score: float
    total_records: int
    unique_records: int
    duplicate_records: int
    summary: str
    issues: list[EvidenceIssueResponse] = Field(default_factory=list)
    assessed_at: Optional[datetime] = None


class EvidenceAssessmentResponse(BaseModel):
    """Analysis-level evidence quality report."""

    analysis_id: int
    total_findings: int = 0
    average_confidence_score: float = 0.0
    evidence_quality_distribution: dict[str, int] = Field(default_factory=dict)
    total_issues: int = 0
    low_confidence_finding_ids: list[int] = Field(default_factory=list)
    assessments: list[EvidenceQualityResponse] = Field(default_factory=list)
    issues: list[EvidenceIssueResponse] = Field(default_factory=list)


class RiskFactorResponse(BaseModel):
    """Single deterministic risk factor."""

    factor_type: str
    description: str
    weight: float
    severity: str


class RiskFindingResponse(BaseModel):
    """Per-finding risk assessment keeping impact, confidence, and risk scores separate."""

    finding_id: int
    affected_component: str
    affected_file_path: Optional[str] = None
    impact_score: float
    evidence_confidence_score: float
    evidence_strength: EvidenceStrength
    risk_score: float
    risk_level: ImpactLevel
    risk_factors: list[RiskFactorResponse] = Field(default_factory=list)
    risk_explanation: str
    recommendations: list[str] = Field(default_factory=list)
    low_confidence_warning: Optional[str] = None
    assessed_at: Optional[datetime] = None


class RiskStatisticsResponse(BaseModel):
    """Aggregate risk and evidence-quality distributions."""

    total_findings: int = 0
    risk_distribution: dict[str, int] = Field(default_factory=dict)
    evidence_quality_distribution: dict[str, int] = Field(default_factory=dict)
    average_risk_score: float = 0.0
    highest_risk_score: float = 0.0
    average_evidence_confidence: float = 0.0
    low_confidence_findings_count: int = 0


class RiskWarningResponse(BaseModel):
    """Non-fatal warning emitted during evidence or risk analysis."""

    finding_id: Optional[int] = None
    message: str


class RiskReportResponse(BaseModel):
    """Structured analysis-level risk report."""

    analysis_id: int
    assessed_at: Optional[datetime] = None
    total_findings: int = 0
    statistics: RiskStatisticsResponse = Field(default_factory=RiskStatisticsResponse)
    highest_risk_findings: list[RiskFindingResponse] = Field(default_factory=list)
    low_confidence_findings: list[RiskFindingResponse] = Field(default_factory=list)
    missing_evidence_summary: dict[str, int] = Field(default_factory=dict)
    conflicting_evidence_summary: dict[str, int] = Field(default_factory=dict)
    recommended_actions: list[str] = Field(default_factory=list)
    findings: list[RiskFindingResponse] = Field(default_factory=list)
    warnings: list[RiskWarningResponse] = Field(default_factory=list)
