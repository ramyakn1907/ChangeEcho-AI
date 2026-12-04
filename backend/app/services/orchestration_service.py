"""Centralized Analysis Orchestration Engine coordinating all deterministic pipeline stages."""

from __future__ import annotations

import enum
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.api.v1.analyses import _persist_analysis_results
from app.api.v1.graph import (
    _load_nx_graph_from_db,
    _load_snapshot_for_analysis,
    _persist_graph,
)
from app.api.v1.risk import _finding_to_dict, _run_and_persist_evidence_assessment
from app.db.models import (
    Analysis,
    AnalysisReport,
    AnalysisStatus,
    ChangedFile,
    ChangedSymbol,
    EvidenceRecord,
    FileChangeType,
    ImpactFinding,
    ImpactLevel,
    Repository,
    RepositorySourceType,
)
from app.services.diff_service import (
    BaselineSnapshotMissingError,
    analyze_git_repository_changes,
    analyze_repository_changes,
)
from app.services.evidence_service import get_evidence_quality_report
from app.services.github_service import cleanup_repository_workspace, clone_repository
from app.services.graph_service import (
    build_repository_graph,
    calculate_graph_statistics,
    detect_circular_dependencies,
    serialize_graph,
)
from app.services.impact_service import analyze_change_impact
from app.services.risk_service import (
    FindingRiskAssessment,
    analyze_finding_risk,
    generate_risk_report,
)


class StageStatus(str, enum.Enum):
    """Execution status for an individual pipeline stage."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


PIPELINE_STAGES: tuple[str, ...] = (
    "validate_readiness",
    "diff_analysis",
    "dependency_graph",
    "impact_analysis",
    "evidence_assessment",
    "risk_analysis",
    "generate_report",
)

_ACTIVE_LOCK = threading.Lock()
_ACTIVE_ANALYSES: set[int] = set()


class PipelineConflictError(Exception):
    """Raised when an analysis pipeline is already running."""


class PipelineEligibilityError(Exception):
    """Raised when an analysis is not eligible for retry."""


def is_analysis_active(analysis_id: int) -> bool:
    """Return True if analysis_id is currently executing in-process."""
    with _ACTIVE_LOCK:
        return analysis_id in _ACTIVE_ANALYSES


def _acquire_analysis_slot(analysis_id: int) -> bool:
    with _ACTIVE_LOCK:
        if analysis_id in _ACTIVE_ANALYSES:
            return False
        _ACTIVE_ANALYSES.add(analysis_id)
        return True


def _release_analysis_slot(analysis_id: int) -> None:
    with _ACTIVE_LOCK:
        _ACTIVE_ANALYSES.discard(analysis_id)


def create_initial_pipeline_state(request_params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Initialize ordered stage tracking metadata for a new pipeline run."""
    return {
        "request_params": request_params or {},
        "warnings": [],
        "stages": [
            {
                "stage_name": stage,
                "status": StageStatus.PENDING.value,
                "started_at": None,
                "completed_at": None,
                "duration_seconds": None,
                "error": None,
            }
            for stage in PIPELINE_STAGES
        ],
    }


def _calculate_progress(stages: list[dict[str, Any]]) -> float:
    completed = sum(1 for s in stages if s.get("status") == StageStatus.COMPLETED.value)
    return round((completed / len(PIPELINE_STAGES)) * 100.0, 2)


def _stage_validate_readiness(db: Session, analysis: Analysis, params: dict[str, Any]) -> None:
    repository = db.get(Repository, analysis.repository_id)
    if repository is None:
        raise ValueError(f"Repository {analysis.repository_id} not found.")

    if repository.source_type == RepositorySourceType.ZIP:
        meta = repository.ingestion_metadata or {}
        if not isinstance(meta.get("snapshot_files"), dict):
            raise BaselineSnapshotMissingError(
                "Target ZIP repository has no extracted snapshot. Upload a ZIP archive first."
            )
        baseline_id = params.get("baseline_repository_id")
        if baseline_id is not None:
            baseline_repo = db.get(Repository, baseline_id)
            if baseline_repo is None:
                raise ValueError(f"Baseline repository {baseline_id} not found.")
            if not isinstance((baseline_repo.ingestion_metadata or {}).get("snapshot_files"), dict):
                raise BaselineSnapshotMissingError(
                    f"Baseline repository {baseline_id} has no extracted snapshot."
                )
        elif not isinstance(meta.get("baseline_snapshot_files"), dict):
            raise BaselineSnapshotMissingError(
                "Baseline snapshot is required for ZIP analysis. Provide baseline_repository_id."
            )
    else:
        if not repository.repository_url:
            raise ValueError("GitHub repository does not have a valid repository_url.")


def _stage_diff_analysis(db: Session, analysis: Analysis, params: dict[str, Any]) -> list[dict[str, str]]:
    repository = db.get(Repository, analysis.repository_id)
    if repository is None:
        raise ValueError("Repository not found.")

    # Clear any prior partial diff rows if retrying this stage
    db.execute(delete(ChangedFile).where(ChangedFile.analysis_id == analysis.id))
    db.flush()

    if repository.source_type == RepositorySourceType.ZIP:
        target_meta = repository.ingestion_metadata or {}
        new_snapshot = target_meta["snapshot_files"]
        baseline_id = params.get("baseline_repository_id")
        if baseline_id is not None:
            baseline_repo = db.get(Repository, baseline_id)
            old_snapshot = (baseline_repo.ingestion_metadata or {})["snapshot_files"]  # type: ignore[union-attr]
            analysis.base_commit = f"zip:{baseline_id}"
        else:
            old_snapshot = target_meta["baseline_snapshot_files"]
            analysis.base_commit = "zip:baseline"
        analysis.target_commit = f"zip:{repository.id}"

        file_results, stats, warnings = analyze_repository_changes(
            old_snapshot=old_snapshot,
            new_snapshot=new_snapshot,
            include_unchanged=bool(params.get("include_unchanged", False)),
        )
        _persist_analysis_results(db, analysis, file_results, stats, warnings)
        return warnings

    cloned_path: Path | None = None
    try:
        cloned_path = clone_repository(
            repository_url=repository.repository_url or "",
            branch=repository.default_branch,
        )
        file_results, stats, warnings, resolved_base, resolved_target = (
            analyze_git_repository_changes(
                repo_path=cloned_path,
                base_commit=params.get("base_commit"),
                target_commit=params.get("target_commit", "HEAD"),
            )
        )
        analysis.base_commit = resolved_base
        analysis.target_commit = resolved_target
        _persist_analysis_results(db, analysis, file_results, stats, warnings)
        return warnings
    finally:
        if cloned_path is not None:
            cleanup_repository_workspace(cloned_path.parent)


def _stage_dependency_graph(db: Session, analysis: Analysis, _params: dict[str, Any]) -> list[dict[str, str]]:
    snapshot, repo_name = _load_snapshot_for_analysis(db, analysis)
    built = build_repository_graph(snapshot, repository_name=repo_name)
    serialized = serialize_graph(built.graph, warnings=built.warnings)
    _persist_graph(db, analysis, serialized)
    return list(serialized.get("warnings", []))


def _stage_impact_analysis(db: Session, analysis: Analysis, params: dict[str, Any]) -> list[dict[str, str]]:
    graph, _ = _load_nx_graph_from_db(db, analysis)
    changed_files = list(
        db.execute(select(ChangedFile).where(ChangedFile.analysis_id == analysis.id)).scalars().all()
    )
    payload: list[dict[str, Any]] = []
    for cf in changed_files:
        syms = list(
            db.execute(select(ChangedSymbol).where(ChangedSymbol.changed_file_id == cf.id))
            .scalars()
            .all()
        )
        payload.append(
            {
                "file_path": cf.file_path,
                "change_type": cf.change_type.value,
                "symbols": [
                    {
                        "symbol_name": s.symbol_name,
                        "qualified_name": s.qualified_name,
                        "symbol_type": s.symbol_type,
                        "symbol_change_type": s.symbol_change_type,
                        "signature_changed": s.signature_changed,
                        "start_line": s.start_line,
                        "end_line": s.end_line,
                        "old_start_line": s.old_start_line,
                        "old_end_line": s.old_end_line,
                    }
                    for s in syms
                ],
            }
        )

    specs, _stats, warnings = analyze_change_impact(
        graph=graph,
        changed_files=payload,
        analysis_id=analysis.id,
        max_depth=int(params.get("max_depth", 4)),
    )

    db.execute(delete(EvidenceRecord).where(EvidenceRecord.analysis_id == analysis.id))
    db.execute(delete(ImpactFinding).where(ImpactFinding.analysis_id == analysis.id))
    db.flush()

    for spec in specs:
        row = ImpactFinding(
            analysis_id=analysis.id,
            origin_node_id=spec.origin_node_id,
            affected_node_id=spec.affected_node_id,
            affected_component=spec.affected_component,
            affected_file_path=spec.affected_file_path,
            affected_symbol=spec.affected_symbol,
            impact_score=spec.impact_score,
            impact_level=spec.severity,
            impact_type=spec.impact_type,
            dependency_distance=spec.dependency_distance,
            confidence=spec.confidence,
            explanation=spec.explanation,
            evidence_reference=spec.evidence_reference,
            impact_path_json=spec.impact_path,
            metadata_json={**spec.metadata, "resolution_status": spec.resolution_status},
        )
        db.add(row)
        db.flush()
        for ev in spec.evidence_items:
            db.add(
                EvidenceRecord(
                    analysis_id=analysis.id,
                    finding_id=row.id,
                    source_type=ev["source_type"],
                    source_reference=ev["source_reference"],
                    content=ev["content"],
                    confidence=ev["confidence"],
                    metadata_json=ev["metadata"],
                )
            )
    db.commit()
    return warnings


def _stage_evidence_assessment(db: Session, analysis: Analysis, _params: dict[str, Any]) -> list[dict[str, str]]:
    findings = list(
        db.execute(select(ImpactFinding).where(ImpactFinding.analysis_id == analysis.id))
        .scalars()
        .all()
    )
    if not findings:
        return []
    _run_and_persist_evidence_assessment(db, analysis, findings)
    return []


def _stage_risk_analysis(db: Session, analysis: Analysis, _params: dict[str, Any]) -> list[dict[str, str]]:
    findings = list(
        db.execute(select(ImpactFinding).where(ImpactFinding.analysis_id == analysis.id))
        .scalars()
        .all()
    )
    if not findings:
        return []

    ev_assessments = _run_and_persist_evidence_assessment(db, analysis, findings)
    origin_counts: dict[str, int] = {}
    for f in findings:
        key = f.origin_node_id or ""
        origin_counts[key] = origin_counts.get(key, 0) + 1

    now = datetime.now(timezone.utc)
    warnings: list[dict[str, str]] = []
    for finding, ev in zip(findings, ev_assessments):
        risk = analyze_finding_risk(
            finding=_finding_to_dict(finding),
            evidence_assessment=ev,
            dependent_count=origin_counts.get(finding.origin_node_id or "", 1),
        )
        if risk.low_confidence_warning:
            warnings.append(
                {
                    "file_path": finding.affected_file_path or finding.affected_component,
                    "message": risk.low_confidence_warning,
                }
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
    db.commit()
    return warnings


def _stage_generate_report(db: Session, analysis: Analysis, _params: dict[str, Any]) -> list[dict[str, str]]:
    repository = db.get(Repository, analysis.repository_id)
    changed_files = list(
        db.execute(select(ChangedFile).where(ChangedFile.analysis_id == analysis.id)).scalars().all()
    )
    findings = list(
        db.execute(select(ImpactFinding).where(ImpactFinding.analysis_id == analysis.id)).scalars().all()
    )

    graph_summary: dict[str, Any] = {}
    try:
        graph, _ = _load_nx_graph_from_db(db, analysis)
        cycles = detect_circular_dependencies(graph)
        graph_summary = calculate_graph_statistics(graph, cycles)
    except Exception:
        graph_summary = {}

    diff_meta = analysis.diff_metadata or {}
    change_summary = diff_meta.get("statistics", {})

    files_by_type: dict[str, list[str]] = {
        FileChangeType.ADDED.value: [],
        FileChangeType.MODIFIED.value: [],
        FileChangeType.DELETED.value: [],
        FileChangeType.RENAMED.value: [],
    }
    for cf in changed_files:
        if cf.change_type.value in files_by_type:
            files_by_type[cf.change_type.value].append(cf.file_path)

    risk_dist: dict[str, int] = {level.value: 0 for level in ImpactLevel}
    high_critical: list[dict[str, Any]] = []
    confidences: list[float] = []
    risk_scores: list[float] = []

    for f in findings:
        lvl = f.risk_level or f.impact_level.value
        risk_dist[lvl] = risk_dist.get(lvl, 0) + 1
        if f.evidence_confidence_score is not None:
            confidences.append(f.evidence_confidence_score)
        if f.risk_score is not None:
            risk_scores.append(f.risk_score)
        if lvl in {ImpactLevel.HIGH.value, ImpactLevel.CRITICAL.value}:
            high_critical.append(
                {
                    "finding_id": f.id,
                    "affected_component": f.affected_component,
                    "affected_file_path": f.affected_file_path,
                    "impact_score": f.impact_score,
                    "risk_score": f.risk_score,
                    "risk_level": lvl,
                    "evidence_confidence_score": f.evidence_confidence_score,
                    "explanation": f.explanation,
                }
            )

    avg_risk = round(sum(risk_scores) / len(risk_scores), 2) if risk_scores else 0.0
    avg_conf = round(sum(confidences) / len(confidences), 2) if confidences else 0.0
    p_state = analysis.pipeline_state_json or {}

    report_payload = {
        "repository": {
            "id": repository.id if repository else analysis.repository_id,
            "name": repository.name if repository else "unknown",
            "source_type": repository.source_type.value if repository else "unknown",
            "default_branch": repository.default_branch if repository else "main",
        },
        "analysis": {
            "id": analysis.id,
            "base_commit": analysis.base_commit,
            "target_commit": analysis.target_commit,
            "retry_count": analysis.retry_count,
            "started_at": analysis.started_at.isoformat() if analysis.started_at else None,
        },
        "change_summary": change_summary,
        "changed_files_by_type": files_by_type,
        "dependency_graph_summary": graph_summary,
        "high_and_critical_findings": high_critical,
        "evidence_confidence_summary": {
            "average_confidence_score": avg_conf,
            "total_assessed_findings": len(confidences),
        },
        "risk_distribution": risk_dist,
        "warnings": p_state.get("warnings", []),
        "pipeline_execution_summary": {
            "stages": p_state.get("stages", []),
            "retry_count": analysis.retry_count,
        },
    }

    summary_text = (
        f"Analyzed {change_summary.get('total_files', len(changed_files))} changed file(s); "
        f"identified {len(findings)} impacted component(s) "
        f"({len(high_critical)} high/critical risk, average risk score {avg_risk}/100)."
    )

    db.execute(delete(AnalysisReport).where(AnalysisReport.analysis_id == analysis.id))
    db.add(
        AnalysisReport(
            analysis_id=analysis.id,
            summary=summary_text,
            risk_score=avg_risk,
            report_json=report_payload,
        )
    )
    db.commit()
    return []


_STAGE_HANDLERS = {
    "validate_readiness": _stage_validate_readiness,
    "diff_analysis": _stage_diff_analysis,
    "dependency_graph": _stage_dependency_graph,
    "impact_analysis": _stage_impact_analysis,
    "evidence_assessment": _stage_evidence_assessment,
    "risk_analysis": _stage_risk_analysis,
    "generate_report": _stage_generate_report,
}


def execute_analysis_pipeline(analysis_id: int, bind: Engine | Any) -> None:
    """Execute all non-completed stages of an analysis pipeline using an isolated DB session."""
    if not _acquire_analysis_slot(analysis_id):
        return

    db = Session(bind=bind)
    try:
        analysis = db.get(Analysis, analysis_id)
        if analysis is None:
            return

        state = dict(analysis.pipeline_state_json or create_initial_pipeline_state())
        stages: list[dict[str, Any]] = [dict(s) for s in state.get("stages", [])]
        params: dict[str, Any] = dict(state.get("request_params", {}))
        warnings: list[dict[str, Any]] = list(state.get("warnings", []))

        analysis.status = AnalysisStatus.RUNNING
        if analysis.started_at is None:
            analysis.started_at = datetime.now(timezone.utc)
        db.commit()

        failed = False
        completed_after_validation = any(
            s["stage_name"] != "validate_readiness"
            and s["status"] == StageStatus.COMPLETED.value
            for s in stages
        )

        for idx, stage_info in enumerate(stages):
            stage_name = stage_info["stage_name"]
            if stage_info["status"] == StageStatus.COMPLETED.value:
                continue

            if failed:
                stage_info["status"] = StageStatus.SKIPPED.value
                continue

            started = datetime.now(timezone.utc)
            stage_info["status"] = StageStatus.RUNNING.value
            stage_info["started_at"] = started.isoformat()
            stage_info["error"] = None
            analysis.current_stage = stage_name
            state["stages"] = stages
            analysis.pipeline_state_json = state
            db.commit()

            try:
                handler = _STAGE_HANDLERS[stage_name]
                stage_warnings = handler(db, analysis, params) or []
                if stage_warnings:
                    warnings.extend(stage_warnings)

                finished = datetime.now(timezone.utc)
                stage_info["status"] = StageStatus.COMPLETED.value
                stage_info["completed_at"] = finished.isoformat()
                stage_info["duration_seconds"] = round((finished - started).total_seconds(), 4)
                if stage_name != "validate_readiness":
                    completed_after_validation = True

                state["stages"] = stages
                state["warnings"] = warnings
                analysis.progress_percentage = _calculate_progress(stages)
                analysis.pipeline_state_json = state
                db.commit()
            except Exception as exc:
                db.rollback()
                # Re-fetch analysis after rollback
                analysis = db.get(Analysis, analysis_id)
                if analysis is None:
                    return
                finished = datetime.now(timezone.utc)
                stage_info["status"] = StageStatus.FAILED.value
                stage_info["completed_at"] = finished.isoformat()
                stage_info["duration_seconds"] = round((finished - started).total_seconds(), 4)
                stage_info["error"] = str(exc)
                failed = True

                for rem in stages[idx + 1 :]:
                    rem["status"] = StageStatus.SKIPPED.value

                state["stages"] = stages
                state["warnings"] = warnings
                analysis.progress_percentage = _calculate_progress(stages)
                analysis.pipeline_state_json = state
                analysis.status = (
                    AnalysisStatus.PARTIALLY_COMPLETED
                    if completed_after_validation
                    else AnalysisStatus.FAILED
                )
                analysis.completed_at = finished
                db.commit()
                break

        if not failed:
            analysis.status = AnalysisStatus.COMPLETED
            analysis.current_stage = None
            analysis.progress_percentage = 100.0
            analysis.completed_at = datetime.now(timezone.utc)
            state["stages"] = stages
            state["warnings"] = warnings
            analysis.pipeline_state_json = state
            db.commit()
    finally:
        db.close()
        _release_analysis_slot(analysis_id)
