"""Change correlation service linking test failures to changed files, symbols, and impact findings."""

from __future__ import annotations

from typing import Any

from app.agents.context import AnalysisContext
from app.db.models import GeneratedTestCodeRecord
from app.schemas.execution_analysis import (
    ChangeCorrelation,
    ConfidenceLevel,
    EvidenceKind,
    FailureEvidence,
)
from app.services.execution_output_parser import ParsedFailureItem


def _confidence_tier(score: float) -> ConfidenceLevel:
    if score >= 75.0:
        return ConfidenceLevel.HIGH
    if score >= 50.0:
        return ConfidenceLevel.MEDIUM
    if score >= 25.0:
        return ConfidenceLevel.LOW
    return ConfidenceLevel.INSUFFICIENT


def correlate_failure_with_changes(
    *,
    failure_id: str,
    item: ParsedFailureItem,
    artifacts_by_code_id: dict[str, GeneratedTestCodeRecord],
    context: AnalysisContext,
) -> tuple[ChangeCorrelation, list[FailureEvidence], list[str], list[str]]:
    """Correlate a parsed failure with changed files, symbols, and dependency impact findings."""
    text_blob = f"{item.test_identifier}\n{item.failure_message}\n{item.sanitized_traceback or ''}".lower()

    artifact: GeneratedTestCodeRecord | None = None
    if item.code_artifact_id and item.code_artifact_id in artifacts_by_code_id:
        artifact = artifacts_by_code_id[item.code_artifact_id]
    elif len(artifacts_by_code_id) == 1:
        artifact = next(iter(artifacts_by_code_id.values()))

    artifact_meta: dict[str, Any] = (artifact.metadata_json or {}) if artifact else {}
    artifact_refs = [str(r) for r in artifact_meta.get("evidence_references", [])]
    artifact_src_lower = (artifact.source_code or "").lower() if artifact else ""

    matched_files: list[str] = []
    matched_symbols: list[str] = []
    evidence_items: list[FailureEvidence] = []
    evidence_refs: list[str] = []

    # 1. Direct matching against ChangedFile
    for cf in context.changed_files:
        fp = str(cf.get("file_path") or "")
        if not fp:
            continue
        fp_lower = fp.lower()
        base_name = fp_lower.rsplit("/", 1)[-1]
        stem = base_name[:-3] if base_name.endswith(".py") else base_name
        if (
            fp_lower in text_blob
            or (stem and stem in text_blob)
            or (stem and stem in artifact_src_lower)
            or any(fp_lower in ref.lower() for ref in artifact_refs)
        ):
            if fp not in matched_files:
                matched_files.append(fp)
            ref_id = f"changed_file:{fp}"
            if ref_id not in evidence_refs:
                evidence_refs.append(ref_id)
                evidence_items.append(
                    FailureEvidence(
                        reference_id=ref_id,
                        evidence_kind=EvidenceKind.DIRECT_CODE_EVIDENCE,
                        source_type="changed_file",
                        file_path=fp,
                        excerpt=f"Changed file '{fp}' ({cf.get('change_type', 'modified')}) referenced in test/failure context.",
                    )
                )

    # 2. Direct matching against ChangedSymbol
    for cs in context.changed_symbols:
        sym = str(cs.get("symbol_name") or "")
        fp = str(cs.get("file_path") or "")
        if not sym:
            continue
        sym_lower = sym.lower()
        if sym_lower in text_blob or sym_lower in artifact_src_lower:
            if sym not in matched_symbols:
                matched_symbols.append(sym)
            if fp and fp not in matched_files:
                matched_files.append(fp)
            ref_id = f"changed_symbol:{fp}:{sym}" if fp else f"changed_symbol:{sym}"
            if ref_id not in evidence_refs:
                evidence_refs.append(ref_id)
                evidence_items.append(
                    FailureEvidence(
                        reference_id=ref_id,
                        evidence_kind=EvidenceKind.DIRECT_CODE_EVIDENCE,
                        source_type="changed_symbol",
                        file_path=fp or None,
                        symbol_name=sym,
                        excerpt=f"Changed symbol '{sym}' ({cs.get('symbol_change_type', 'modified')}) matched.",
                    )
                )

    # 3. Dependency-based matching via ImpactFinding & RiskFinding
    dep_paths: list[list[str]] = []
    impact_ids: list[int] = []
    risk_levels: list[str] = []

    risk_by_finding = {
        int(rf["finding_id"]): str(rf.get("risk_level") or "")
        for rf in context.risk_findings
        if rf.get("finding_id") is not None
    }

    for imp in context.impact_findings:
        aff_fp = str(imp.get("affected_file_path") or "")
        aff_comp = str(imp.get("affected_component") or "")
        path_obj = imp.get("impact_path")
        path_nodes: list[str] = []
        if isinstance(path_obj, dict) and isinstance(path_obj.get("nodes"), list):
            path_nodes = [str(n) for n in path_obj["nodes"]]
        elif isinstance(path_obj, list):
            path_nodes = [str(n) for n in path_obj]

        related_to_matched = (
            aff_fp in matched_files
            or any(mf in node for mf in matched_files for node in path_nodes)
            or (aff_comp and aff_comp.lower() in text_blob)
        )
        if related_to_matched:
            fid = imp.get("id")
            if isinstance(fid, int) and fid not in impact_ids:
                impact_ids.append(fid)
                if fid in risk_by_finding and risk_by_finding[fid]:
                    risk_levels.append(risk_by_finding[fid])
            if aff_fp and aff_fp not in matched_files:
                matched_files.append(aff_fp)
            if path_nodes and path_nodes not in dep_paths:
                dep_paths.append(path_nodes)
            ev_ref = str(imp.get("evidence_reference") or f"impact_finding:{fid}")
            if ev_ref not in evidence_refs:
                evidence_refs.append(ev_ref)
                evidence_items.append(
                    FailureEvidence(
                        reference_id=ev_ref,
                        evidence_kind=EvidenceKind.DEPENDENCY_ASSOCIATION,
                        source_type="impact_finding",
                        file_path=aff_fp or None,
                        excerpt=str(imp.get("explanation") or f"Downstream dependency impact on '{aff_comp}'."),
                    )
                )

    # 4. Score confidence conservatively based on evidence quality
    if item.is_infrastructure_failure:
        score = 10.0
        assoc_type = "insufficient_evidence"
        ev_kind = EvidenceKind.INSUFFICIENT_EVIDENCE
        rationale = (
            "Failure occurred in sandbox infrastructure rather than application code; "
            "no code-change causality is claimed."
        )
    elif matched_symbols and matched_files:
        score = 78.0 if impact_ids else 68.0
        assoc_type = "direct_reference"
        ev_kind = EvidenceKind.DIRECT_CODE_EVIDENCE
        rationale = (
            f"Failure context directly references changed file(s) {matched_files} and symbol(s) {matched_symbols}. "
            "Correlation indicates association, not confirmed causality."
        )
    elif matched_files:
        score = 55.0 if impact_ids else 45.0
        assoc_type = "direct_reference" if not impact_ids else "dependency_association"
        ev_kind = EvidenceKind.DIRECT_CODE_EVIDENCE
        rationale = (
            f"Failure context references changed file(s) {matched_files}. "
            "Correlation indicates association, not confirmed causality."
        )
    elif impact_ids:
        score = 35.0
        assoc_type = "dependency_association"
        ev_kind = EvidenceKind.DEPENDENCY_ASSOCIATION
        rationale = (
            "Failure is associated with downstream components in persisted impact findings; "
            "direct source causality is not confirmed."
        )
    else:
        score = 10.0
        assoc_type = "insufficient_evidence"
        ev_kind = EvidenceKind.INSUFFICIENT_EVIDENCE
        rationale = (
            "Insufficient evidence to correlate this failure with specific changed files or symbols."
        )

    correlation = ChangeCorrelation(
        correlation_id=f"corr_{failure_id}",
        failure_test_identifier=item.test_identifier,
        changed_files=matched_files,
        changed_symbols=matched_symbols,
        dependency_paths=dep_paths,
        impact_finding_ids=impact_ids,
        risk_levels=sorted(set(risk_levels)),
        association_type=assoc_type,
        evidence_kind=ev_kind,
        confidence_score=score,
        confidence_level=_confidence_tier(score),
        rationale=rationale,
        evidence_references=evidence_refs,
    )
    return correlation, evidence_items, matched_files, matched_symbols
