"""Evidence quality assessment, validation, conflict detection, and confidence scoring."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


class EvidenceStrength(str, enum.Enum):
    """Deterministic evidence quality classifications."""

    STRONG = "strong"
    MODERATE = "moderate"
    WEAK = "weak"
    INSUFFICIENT = "insufficient"
    CONFLICTING = "conflicting"


DEFAULT_EVIDENCE_WEIGHTS: dict[str, float] = {
    "resolved_relationship": 30.0,
    "external_relationship": 15.0,
    "unresolved_relationship": 5.0,
    "complete_path": 25.0,
    "changed_symbol_present": 15.0,
    "source_file_present": 15.0,
    "valid_line_range": 10.0,
    "relevant_to_finding": 5.0,
    "conflict_penalty": 30.0,
    "missing_issue_penalty": 5.0,
    "max_missing_penalty": 20.0,
}

DEFAULT_EVIDENCE_THRESHOLDS: dict[EvidenceStrength, float] = {
    EvidenceStrength.STRONG: 80.0,
    EvidenceStrength.MODERATE: 55.0,
    EvidenceStrength.WEAK: 30.0,
    EvidenceStrength.INSUFFICIENT: 0.0,
}


@dataclass(frozen=True)
class EvidenceIssue:
    """Structured missing, invalid, or conflicting evidence issue."""

    issue_type: str
    description: str
    finding_id: int | None
    evidence_ids: list[int]
    importance: str  # high | medium | low
    suggested_investigation: str


@dataclass(frozen=True)
class ValidatedEvidence:
    """Validation result for a single EvidenceRecord."""

    evidence_id: int | None
    quality_status: str  # valid | partial | unresolved | missing | conflicting | duplicate
    is_valid: bool
    is_duplicate: bool
    has_resolved_relationship: bool
    has_complete_path: bool
    has_changed_symbol: bool
    has_source_file: bool
    has_valid_line_range: bool
    is_relevant: bool
    confidence: float


@dataclass
class FindingEvidenceAssessment:
    """Complete evidence quality assessment for a single ImpactFinding."""

    finding_id: int | None
    strength: EvidenceStrength
    confidence_score: float
    total_records: int
    unique_records: int
    duplicate_records: int
    issues: list[EvidenceIssue] = field(default_factory=list)
    validated_records: list[ValidatedEvidence] = field(default_factory=list)
    summary: str = ""
    assessed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


def _parse_line_range(line_range: str | None) -> tuple[bool, bool]:
    """Return (present, valid) for a 'start-end' line range string."""
    if not line_range:
        return False, False
    parts = line_range.split("-")
    if len(parts) != 2:
        return True, False
    try:
        start = int(parts[0])
        end = int(parts[1])
    except ValueError:
        return True, False
    return True, (start >= 1 and end >= start)


def validate_evidence_record(
    record: dict[str, Any],
    finding: dict[str, Any],
    known_files: set[str] | None = None,
    known_nodes: set[str] | None = None,
) -> ValidatedEvidence:
    """Validate completeness, traceability, and relevance of a single evidence record."""
    meta = record.get("metadata") or {}
    source_type = str(record.get("source_type") or "")
    source_ref = str(record.get("source_reference") or "")
    content = str(record.get("content") or "")

    changed_file = meta.get("changed_file_path")
    changed_symbol = meta.get("changed_symbol")
    impact_path = meta.get("impact_path") or []
    rel_types = meta.get("relationship_types") or []
    res_status = str(meta.get("resolution_status") or "resolved")
    line_present, line_valid = _parse_line_range(meta.get("changed_line_range"))

    has_source_file = bool(changed_file) and (
        known_files is None or changed_file in known_files
    )
    has_changed_symbol = bool(changed_symbol)
    has_complete_path = (
        len(impact_path) >= 2
        and len(rel_types) >= 1
        and (known_nodes is None or all(nid in known_nodes for nid in impact_path))
    )
    has_resolved_rel = res_status == "resolved"

    affected_node = finding.get("affected_node_id")
    origin_node = finding.get("origin_node_id")
    is_relevant = bool(
        (affected_node and affected_node in impact_path)
        or (origin_node and origin_node in impact_path)
        or (finding.get("evidence_reference") and finding.get("evidence_reference") == source_ref)
    )

    is_valid = bool(source_type and source_ref and content and has_source_file and has_complete_path)

    if res_status == "unresolved":
        status = "unresolved"
    elif is_valid and has_changed_symbol and (line_valid or not line_present):
        status = "valid"
    elif source_ref or content:
        status = "partial"
    else:
        status = "missing"

    w = DEFAULT_EVIDENCE_WEIGHTS
    rel_pts = (
        w["resolved_relationship"]
        if res_status == "resolved"
        else w["external_relationship"]
        if res_status == "external"
        else w["unresolved_relationship"]
    )
    score = (
        rel_pts
        + (w["complete_path"] if has_complete_path else 0.0)
        + (w["changed_symbol_present"] if has_changed_symbol else 0.0)
        + (w["source_file_present"] if has_source_file else 0.0)
        + (w["valid_line_range"] if line_valid else 0.0)
        + (w["relevant_to_finding"] if is_relevant else 0.0)
    )

    return ValidatedEvidence(
        evidence_id=record.get("id"),
        quality_status=status,
        is_valid=is_valid,
        is_duplicate=False,
        has_resolved_relationship=has_resolved_rel,
        has_complete_path=has_complete_path,
        has_changed_symbol=has_changed_symbol,
        has_source_file=has_source_file,
        has_valid_line_range=line_valid,
        is_relevant=is_relevant,
        confidence=round(max(0.0, min(100.0, score)), 2),
    )


def aggregate_evidence(
    records: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Deduplicate identical evidence records so duplicates are not double-counted."""
    unique: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str, tuple[str, ...]]] = set()

    for rec in records:
        meta = rec.get("metadata") or {}
        key = (
            str(rec.get("source_type") or ""),
            str(rec.get("source_reference") or ""),
            str(rec.get("content") or ""),
            tuple(meta.get("impact_path") or []),
            tuple(meta.get("relationship_types") or []),
            str(meta.get("resolution_status") or ""),
        )
        if key in seen_keys:
            duplicates.append(rec)
        else:
            seen_keys.add(key)
            unique.append(rec)

    return unique, duplicates


def identify_missing_evidence(
    finding: dict[str, Any],
    records: list[dict[str, Any]],
    known_files: set[str] | None = None,
    known_nodes: set[str] | None = None,
) -> list[EvidenceIssue]:
    """Detect missing, incomplete, or invalid evidence for an impact finding."""
    finding_id = finding.get("id")
    issues: list[EvidenceIssue] = []

    if not records:
        issues.append(
            EvidenceIssue(
                issue_type="missing_evidence",
                description="No evidence records are linked to this impact finding.",
                finding_id=finding_id,
                evidence_ids=[],
                importance="high",
                suggested_investigation="Re-run impact analysis or inspect dependency graph edges manually.",
            )
        )
        return issues

    for rec in records:
        ev_id = rec.get("id")
        ev_ids = [ev_id] if ev_id is not None else []
        meta = rec.get("metadata") or {}

        if not meta.get("changed_symbol"):
            issues.append(
                EvidenceIssue(
                    issue_type="missing_changed_symbol",
                    description="Evidence record lacks a changed symbol reference.",
                    finding_id=finding_id,
                    evidence_ids=ev_ids,
                    importance="medium",
                    suggested_investigation="Verify symbol-level AST diff for the origin file.",
                )
            )

        changed_file = meta.get("changed_file_path")
        if not changed_file or (known_files is not None and changed_file not in known_files):
            issues.append(
                EvidenceIssue(
                    issue_type="missing_source_file",
                    description="Evidence references a missing or untracked source file.",
                    finding_id=finding_id,
                    evidence_ids=ev_ids,
                    importance="high",
                    suggested_investigation="Confirm the origin file exists in the analyzed snapshot.",
                )
            )

        line_present, line_valid = _parse_line_range(meta.get("changed_line_range"))
        if line_present and not line_valid:
            issues.append(
                EvidenceIssue(
                    issue_type="invalid_line_range",
                    description="Evidence contains an invalid changed line range.",
                    finding_id=finding_id,
                    evidence_ids=ev_ids,
                    importance="low",
                    suggested_investigation="Re-run AST diff analysis to refresh symbol line bounds.",
                )
            )

        impact_path = meta.get("impact_path") or []
        rel_types = meta.get("relationship_types") or []
        if len(impact_path) < 2 or len(rel_types) < 1 or (
            known_nodes is not None and any(nid not in known_nodes for nid in impact_path)
        ):
            issues.append(
                EvidenceIssue(
                    issue_type="incomplete_dependency_path",
                    description="Dependency path is incomplete or references missing graph nodes.",
                    finding_id=finding_id,
                    evidence_ids=ev_ids,
                    importance="high",
                    suggested_investigation="Rebuild the dependency graph and verify edge integrity.",
                )
            )

        if str(meta.get("resolution_status") or "") == "unresolved":
            issues.append(
                EvidenceIssue(
                    issue_type="unresolved_relationship",
                    description="Dependency relationship could not be statically resolved.",
                    finding_id=finding_id,
                    evidence_ids=ev_ids,
                    importance="medium",
                    suggested_investigation="Inspect dynamic calls or cross-module imports manually.",
                )
            )

    return issues


def identify_conflicting_evidence(
    finding: dict[str, Any],
    records: list[dict[str, Any]],
) -> list[EvidenceIssue]:
    """Detect contradictory relationship statuses or conflicting source references for one finding."""
    if len(records) < 2:
        return []

    finding_id = finding.get("id")
    issues: list[EvidenceIssue] = []

    res_statuses = {
        str((rec.get("metadata") or {}).get("resolution_status") or "")
        for rec in records
        if (rec.get("metadata") or {}).get("resolution_status")
    }
    if "resolved" in res_statuses and "unresolved" in res_statuses:
        issues.append(
            EvidenceIssue(
                issue_type="conflicting_resolution_status",
                description="Evidence records contain both 'resolved' and 'unresolved' statuses for this finding.",
                finding_id=finding_id,
                evidence_ids=[r["id"] for r in records if r.get("id") is not None],
                importance="high",
                suggested_investigation="Inspect alternate dependency paths to determine whether the call is statically bound.",
            )
        )

    # Contradictory relationship types on identical path endpoints
    path_rels: dict[tuple[str, ...], set[str]] = {}
    for rec in records:
        meta = rec.get("metadata") or {}
        path_key = tuple(meta.get("impact_path") or [])
        rels = tuple(meta.get("relationship_types") or [])
        if path_key and rels:
            path_rels.setdefault(path_key, set()).add("->".join(rels))

    for path_key, rel_variants in path_rels.items():
        if len(rel_variants) > 1:
            issues.append(
                EvidenceIssue(
                    issue_type="conflicting_relationship_types",
                    description=f"Conflicting relationship types recorded for path {' -> '.join(path_key)}.",
                    finding_id=finding_id,
                    evidence_ids=[r["id"] for r in records if r.get("id") is not None],
                    importance="medium",
                    suggested_investigation="Rebuild graph and re-run impact analysis to reconcile edge types.",
                )
            )

    return issues


def calculate_evidence_confidence(
    validated_records: list[ValidatedEvidence],
    missing_issues: list[EvidenceIssue],
    conflicting_issues: list[EvidenceIssue],
) -> float:
    """Calculate normalized 0-100 evidence confidence score (quality, not bug probability)."""
    if not validated_records:
        return 0.0

    best_score = max(v.confidence for v in validated_records)
    w = DEFAULT_EVIDENCE_WEIGHTS
    missing_penalty = min(
        w["max_missing_penalty"],
        len(missing_issues) * w["missing_issue_penalty"],
    )
    conflict_penalty = w["conflict_penalty"] if conflicting_issues else 0.0

    final = best_score - missing_penalty - conflict_penalty
    return round(max(0.0, min(100.0, final)), 2)


def classify_evidence_strength(
    confidence_score: float,
    has_conflicts: bool,
    unique_count: int,
    thresholds: dict[EvidenceStrength, float] | None = None,
) -> EvidenceStrength:
    """Classify evidence strength using deterministic thresholds."""
    if has_conflicts:
        return EvidenceStrength.CONFLICTING
    if unique_count == 0:
        return EvidenceStrength.INSUFFICIENT

    t = thresholds or DEFAULT_EVIDENCE_THRESHOLDS
    if confidence_score >= t[EvidenceStrength.STRONG]:
        return EvidenceStrength.STRONG
    if confidence_score >= t[EvidenceStrength.MODERATE]:
        return EvidenceStrength.MODERATE
    if confidence_score >= t[EvidenceStrength.WEAK]:
        return EvidenceStrength.WEAK
    return EvidenceStrength.INSUFFICIENT


def generate_evidence_summary(assessment: FindingEvidenceAssessment) -> str:
    """Generate a concise, deterministic summary of evidence quality."""
    if assessment.total_records == 0:
        return "No supporting evidence records found; evidence is insufficient."
    dup_note = (
        f" ({assessment.duplicate_records} duplicate record(s) excluded from support)"
        if assessment.duplicate_records
        else ""
    )
    issue_note = (
        f" {len(assessment.issues)} quality issue(s) detected."
        if assessment.issues
        else " All traceability checks passed."
    )
    return (
        f"Evidence classified as {assessment.strength.value.upper()} "
        f"(confidence {assessment.confidence_score}/100) across "
        f"{assessment.unique_records} unique record(s){dup_note}.{issue_note}"
    )


def assess_evidence_quality(
    finding: dict[str, Any],
    records: list[dict[str, Any]],
    known_files: set[str] | None = None,
    known_nodes: set[str] | None = None,
) -> FindingEvidenceAssessment:
    """Assess evidence quality, detect missing/conflicting items, and score confidence for a finding."""
    unique_records, duplicate_records = aggregate_evidence(records)
    validated = [
        validate_evidence_record(rec, finding, known_files=known_files, known_nodes=known_nodes)
        for rec in unique_records
    ]
    missing_issues = identify_missing_evidence(
        finding, unique_records, known_files=known_files, known_nodes=known_nodes
    )
    conflicting_issues = identify_conflicting_evidence(finding, unique_records)
    all_issues = [*missing_issues, *conflicting_issues]

    confidence = calculate_evidence_confidence(validated, missing_issues, conflicting_issues)
    strength = classify_evidence_strength(
        confidence_score=confidence,
        has_conflicts=bool(conflicting_issues),
        unique_count=len(unique_records),
    )

    assessment = FindingEvidenceAssessment(
        finding_id=finding.get("id"),
        strength=strength,
        confidence_score=confidence,
        total_records=len(records),
        unique_records=len(unique_records),
        duplicate_records=len(duplicate_records),
        issues=all_issues,
        validated_records=validated,
    )
    assessment.summary = generate_evidence_summary(assessment)
    return assessment


def get_evidence_quality_report(
    analysis_id: int,
    assessments: list[FindingEvidenceAssessment],
) -> dict[str, Any]:
    """Aggregate per-finding evidence assessments into an analysis-level quality report."""
    distribution: dict[str, int] = {s.value: 0 for s in EvidenceStrength}
    all_issues: list[EvidenceIssue] = []
    confidences: list[float] = []
    low_confidence_ids: list[int] = []

    for a in assessments:
        distribution[a.strength.value] = distribution.get(a.strength.value, 0) + 1
        all_issues.extend(a.issues)
        confidences.append(a.confidence_score)
        if a.confidence_score < DEFAULT_EVIDENCE_THRESHOLDS[EvidenceStrength.MODERATE] and a.finding_id is not None:
            low_confidence_ids.append(a.finding_id)

    avg_conf = round(sum(confidences) / len(confidences), 2) if confidences else 0.0
    return {
        "analysis_id": analysis_id,
        "total_findings": len(assessments),
        "average_confidence_score": avg_conf,
        "evidence_quality_distribution": distribution,
        "total_issues": len(all_issues),
        "low_confidence_finding_ids": low_confidence_ids,
        "issues": all_issues,
    }
