"""Change detection and diff analysis API endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    Analysis,
    AnalysisStatus,
    ChangedFile,
    ChangedSymbol,
    Repository,
    RepositorySourceType,
)
from app.db.session import get_db
from app.schemas.diff import (
    AnalysisListResponse,
    AnalysisSummaryResponse,
    AnalyzeChangesRequest,
    ChangedLineResponse,
    ChangedSymbolResponse,
    DiffAnalysisResponse,
    DiffStatisticsResponse,
    DiffWarningResponse,
    FileChangeResponse,
)
from app.services.diff_service import (
    BaselineSnapshotMissingError,
    DiffAnalysisError,
    FileDiffResult,
    GitHistoryFetchError,
    GitHistoryUnavailableError,
    analyze_git_repository_changes,
    analyze_repository_changes,
)
from app.services.github_service import (
    GitHubIngestionError,
    cleanup_repository_workspace,
    clone_repository,
)
from app.services.repository_service import RepositoryNotFoundError, get_repository_by_id

router = APIRouter()


def _get_analysis_or_404(db: Session, analysis_id: int) -> Analysis:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} was not found.",
        )
    return analysis


def _persist_analysis_results(
    db: Session,
    analysis: Analysis,
    file_results: list[FileDiffResult],
    stats: dict[str, Any],
    warnings: list[dict[str, str]],
) -> None:
    """Persist ChangedFile and ChangedSymbol records for an Analysis."""
    for fc in file_results:
        cf_record = ChangedFile(
            analysis_id=analysis.id,
            file_path=fc.file_path,
            previous_file_path=fc.previous_file_path,
            change_type=fc.change_type,
            old_content=fc.old_content,
            new_content=fc.new_content,
            language=fc.language,
            added_lines=int(fc.changed_lines.get("total_additions", 0)),
            deleted_lines=int(fc.changed_lines.get("total_deletions", 0)),
            diff_summary=fc.unified_diff,
            diff_metadata={
                "changed_lines": fc.changed_lines,
                "warnings": fc.warnings,
            },
        )
        db.add(cf_record)
        db.flush()

        for sym in fc.symbol_changes:
            db.add(
                ChangedSymbol(
                    changed_file_id=cf_record.id,
                    symbol_name=sym.symbol_name,
                    symbol_type=sym.symbol_type,
                    qualified_name=sym.qualified_name,
                    symbol_change_type=sym.change_type,
                    start_line=sym.new_start_line,
                    end_line=sym.new_end_line,
                    old_start_line=sym.old_start_line,
                    old_end_line=sym.old_end_line,
                    signature_changed=sym.signature_changed,
                    old_signature=sym.old_signature,
                    new_signature=sym.new_signature,
                    metadata_json={
                        "decorators": sym.decorators,
                        "is_async": sym.is_async,
                    },
                )
            )

    analysis.diff_metadata = {
        "statistics": stats,
        "warnings": warnings,
    }


def _build_analysis_response(analysis: Analysis) -> DiffAnalysisResponse:
    """Serialize an Analysis ORM instance and its changed files/symbols."""
    meta = analysis.diff_metadata or {}
    stats_dict = meta.get("statistics", {})
    warnings_list = meta.get("warnings", [])

    file_responses: list[FileChangeResponse] = []
    for cf in analysis.changed_files:
        cf_meta = cf.diff_metadata or {}
        changed_lines_data = cf_meta.get("changed_lines", {})
        cf_warnings = cf_meta.get("warnings", [])
        file_responses.append(
            FileChangeResponse(
                file_path=cf.file_path,
                previous_file_path=cf.previous_file_path,
                change_type=cf.change_type,
                language=cf.language,
                added_lines=cf.added_lines,
                deleted_lines=cf.deleted_lines,
                unified_diff=cf.diff_summary or "",
                changed_lines=ChangedLineResponse(**changed_lines_data),
                symbols=[ChangedSymbolResponse.model_validate(sym) for sym in cf.changed_symbols],
                warnings=[DiffWarningResponse(**w) for w in cf_warnings],
            )
        )

    return DiffAnalysisResponse(
        analysis_id=analysis.id,
        repository_id=analysis.repository_id,
        status=analysis.status,
        base_commit=analysis.base_commit,
        target_commit=analysis.target_commit,
        started_at=analysis.started_at,
        completed_at=analysis.completed_at,
        statistics=DiffStatisticsResponse(**stats_dict),
        files=file_responses,
        warnings=[DiffWarningResponse(**w) for w in warnings_list],
    )


def _record_change_detection_stages(
    analysis: Analysis,
    started_at: datetime,
    payload: AnalyzeChangesRequest,
) -> None:
    """Record pipeline stage state for a direct change analysis.

    Only readiness validation and diff analysis actually ran, so exactly those two stages are
    marked completed; downstream stages stay pending and progress uses the pipeline's own
    formula. The UI therefore never shows a completed analysis as 0% or as fully processed.
    """
    # Local import: orchestration_service imports from this module.
    from app.services.orchestration_service import (
        StageStatus,
        _calculate_progress,
        create_initial_pipeline_state,
    )

    finished_at = datetime.now(timezone.utc)
    state = create_initial_pipeline_state(
        {
            "base_commit": payload.base_commit,
            "target_commit": payload.target_commit,
            "baseline_repository_id": payload.baseline_repository_id,
            "include_unchanged": payload.include_unchanged,
            "source": "analyze_changes",
        }
    )
    for stage in state["stages"]:
        if stage["stage_name"] in {"validate_readiness", "diff_analysis"}:
            stage["status"] = StageStatus.COMPLETED.value
            stage["started_at"] = started_at.isoformat()
            stage["completed_at"] = finished_at.isoformat()
            stage["duration_seconds"] = round((finished_at - started_at).total_seconds(), 3)
    analysis.pipeline_state_json = state
    analysis.current_stage = None
    analysis.progress_percentage = _calculate_progress(state["stages"])


@router.get(
    "/analyses",
    response_model=AnalysisListResponse,
    status_code=status.HTTP_200_OK,
    summary="List analyses",
    description="List persisted analyses, newest first, optionally filtered by repository and status.",
    responses={404: {"description": "Repository not found (when repository_id is supplied)."}},
)
def list_analyses_endpoint(
    repository_id: int | None = Query(default=None, ge=1),
    status_filter: AnalysisStatus | None = Query(default=None, alias="status"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> AnalysisListResponse:
    """Return analysis summaries so the UI can navigate using real, persisted analysis IDs."""
    if repository_id is not None:
        try:
            get_repository_by_id(db, repository_id)
        except RepositoryNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    filters = []
    if repository_id is not None:
        filters.append(Analysis.repository_id == repository_id)
    if status_filter is not None:
        filters.append(Analysis.status == status_filter)
    total = int(db.execute(select(func.count(Analysis.id)).where(*filters)).scalar_one())

    file_counts = (
        select(ChangedFile.analysis_id, func.count(ChangedFile.id).label("file_count"))
        .group_by(ChangedFile.analysis_id)
        .subquery()
    )
    rows = db.execute(
        select(Analysis, Repository.name, func.coalesce(file_counts.c.file_count, 0))
        .join(Repository, Repository.id == Analysis.repository_id)
        .outerjoin(file_counts, file_counts.c.analysis_id == Analysis.id)
        .where(*filters)
        .order_by(Analysis.id.desc())
        .offset(skip)
        .limit(limit)
    ).all()

    items = [
        AnalysisSummaryResponse(
            analysis_id=analysis.id,
            repository_id=analysis.repository_id,
            repository_name=repo_name,
            status=analysis.status,
            base_commit=analysis.base_commit,
            target_commit=analysis.target_commit,
            current_stage=analysis.current_stage,
            progress_percentage=analysis.progress_percentage or 0.0,
            changed_file_count=int(file_count),
            started_at=analysis.started_at,
            completed_at=analysis.completed_at,
            created_at=analysis.created_at,
        )
        for analysis, repo_name, file_count in rows
    ]
    return AnalysisListResponse(total=total, skip=skip, limit=limit, items=items)


@router.post(
    "/repositories/{repository_id}/analyze-changes",
    response_model=DiffAnalysisResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Analyze repository changes",
    description="Detect file, line, and Python AST symbol changes for a GitHub or ZIP repository.",
    responses={
        400: {"description": "Missing baseline snapshot or invalid repository state."},
        404: {"description": "Repository or baseline repository not found."},
        422: {"description": "Invalid commit reference, or the requested commit does not exist."},
        502: {"description": "Failed to clone the repository or fetch the Git history needed for comparison."},
    },
)
def analyze_repository_changes_endpoint(
    repository_id: int,
    payload: AnalyzeChangesRequest = AnalyzeChangesRequest(),
    db: Session = Depends(get_db),
) -> DiffAnalysisResponse:
    """Validate the comparison, run diff + AST analysis, then persist an Analysis record.

    The Analysis record is created only after the comparison has been validated and the diff
    computed, so an invalid comparison (missing baseline, unavailable commit, fetch failure)
    never leaves an empty or failed Analysis behind.
    """
    try:
        repository: Repository = get_repository_by_id(db, repository_id)
    except RepositoryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    started_at = datetime.now(timezone.utc)
    base_commit_value: str | None = payload.base_commit
    target_commit_value: str = payload.target_commit

    cloned_path: Path | None = None
    try:
        if repository.source_type == RepositorySourceType.ZIP:
            target_meta = repository.ingestion_metadata or {}
            new_snapshot = target_meta.get("snapshot_files")
            if new_snapshot is None:
                raise BaselineSnapshotMissingError(
                    "Target ZIP repository has no extracted snapshot. Upload a ZIP archive first."
                )

            if payload.baseline_repository_id is not None:
                try:
                    baseline_repo = get_repository_by_id(db, payload.baseline_repository_id)
                except RepositoryNotFoundError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Baseline repository {payload.baseline_repository_id} was not found.",
                    ) from exc
                baseline_meta = baseline_repo.ingestion_metadata or {}
                old_snapshot = baseline_meta.get("snapshot_files")
            else:
                old_snapshot = target_meta.get("baseline_snapshot_files")

            if old_snapshot is None:
                raise BaselineSnapshotMissingError(
                    "Baseline snapshot is required for ZIP change analysis. "
                    "Provide baseline_repository_id."
                )

            file_results, stats, warnings = analyze_repository_changes(
                old_snapshot=old_snapshot,
                new_snapshot=new_snapshot,
                include_unchanged=payload.include_unchanged,
            )
            base_commit_value = (
                f"zip:{payload.baseline_repository_id}"
                if payload.baseline_repository_id is not None
                else "zip:baseline"
            )
            target_commit_value = f"zip:{repository.id}"
        else:
            if not repository.repository_url:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="GitHub repository does not have a valid repository_url.",
                )
            cloned_path = clone_repository(
                repository_url=repository.repository_url,
                branch=repository.default_branch,
            )
            file_results, stats, warnings, resolved_base, resolved_target = (
                analyze_git_repository_changes(
                    repo_path=cloned_path,
                    base_commit=payload.base_commit,
                    target_commit=payload.target_commit,
                )
            )
            base_commit_value = resolved_base
            target_commit_value = resolved_target
    except BaselineSnapshotMissingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except GitHistoryFetchError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except GitHistoryUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except (GitHubIngestionError, DiffAnalysisError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to analyze repository changes.",
        ) from exc
    finally:
        if cloned_path is not None:
            cleanup_repository_workspace(cloned_path.parent)

    # Persist the Analysis and all of its results in a single transaction: either a complete
    # analysis is committed, or (on any persistence error) nothing is.
    analysis = Analysis(
        repository_id=repository.id,
        status=AnalysisStatus.RUNNING,
        base_commit=base_commit_value,
        target_commit=target_commit_value,
        started_at=started_at,
    )
    try:
        db.add(analysis)
        db.flush()
        _persist_analysis_results(db, analysis, file_results, stats, warnings)
        _record_change_detection_stages(analysis, started_at, payload)
        analysis.status = AnalysisStatus.COMPLETED
        analysis.completed_at = datetime.now(timezone.utc)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(analysis)
    return _build_analysis_response(analysis)


@router.get(
    "/analyses/{analysis_id}/changes",
    response_model=DiffAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Get analysis file and symbol changes",
    description="Return persisted file changes, line ranges, and AST symbol changes for an analysis.",
)
def get_analysis_changes_endpoint(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> DiffAnalysisResponse:
    """Return full change analysis results for a given analysis ID."""
    analysis = _get_analysis_or_404(db, analysis_id)
    return _build_analysis_response(analysis)


@router.get(
    "/analyses/{analysis_id}/diff",
    response_model=list[FileChangeResponse],
    status_code=status.HTTP_200_OK,
    summary="Get unified diffs for analysis",
    description="Return per-file unified diffs and changed line details for an analysis.",
)
def get_analysis_diff_endpoint(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> list[FileChangeResponse]:
    """Return per-file unified diffs for an analysis."""
    analysis = _get_analysis_or_404(db, analysis_id)
    return _build_analysis_response(analysis).files


@router.get(
    "/analyses/{analysis_id}/statistics",
    response_model=DiffStatisticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get analysis change statistics",
    description="Return aggregate file, line, and symbol change statistics for an analysis.",
)
def get_analysis_statistics_endpoint(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> DiffStatisticsResponse:
    """Return aggregate statistics for an analysis."""
    analysis = _get_analysis_or_404(db, analysis_id)
    return _build_analysis_response(analysis).statistics
