"""Change detection and diff analysis API endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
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


@router.post(
    "/repositories/{repository_id}/analyze-changes",
    response_model=DiffAnalysisResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Analyze repository changes",
    description="Detect file, line, and Python AST symbol changes for a GitHub or ZIP repository.",
    responses={
        400: {"description": "Missing baseline snapshot or invalid repository state."},
        404: {"description": "Repository or baseline repository not found."},
        422: {"description": "Required Git history unavailable (e.g., shallow clone)."},
        502: {"description": "Failed to clone GitHub repository for diff analysis."},
    },
)
def analyze_repository_changes_endpoint(
    repository_id: int,
    payload: AnalyzeChangesRequest = AnalyzeChangesRequest(),
    db: Session = Depends(get_db),
) -> DiffAnalysisResponse:
    """Create an Analysis record, run diff + AST analysis, and persist results."""
    try:
        repository: Repository = get_repository_by_id(db, repository_id)
    except RepositoryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    now = datetime.now(timezone.utc)
    analysis = Analysis(
        repository_id=repository.id,
        status=AnalysisStatus.RUNNING,
        base_commit=payload.base_commit,
        target_commit=payload.target_commit,
        started_at=now,
    )
    db.add(analysis)
    db.commit()
    db.refresh(analysis)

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
            analysis.base_commit = (
                f"zip:{payload.baseline_repository_id}"
                if payload.baseline_repository_id is not None
                else "zip:baseline"
            )
            analysis.target_commit = f"zip:{repository.id}"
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
            analysis.base_commit = resolved_base
            analysis.target_commit = resolved_target

        _persist_analysis_results(db, analysis, file_results, stats, warnings)
        analysis.status = AnalysisStatus.COMPLETED
        analysis.completed_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(analysis)
        return _build_analysis_response(analysis)
    except HTTPException:
        analysis.status = AnalysisStatus.FAILED
        analysis.completed_at = datetime.now(timezone.utc)
        db.commit()
        raise
    except BaselineSnapshotMissingError as exc:
        analysis.status = AnalysisStatus.FAILED
        analysis.completed_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except GitHistoryUnavailableError as exc:
        analysis.status = AnalysisStatus.FAILED
        analysis.completed_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except (GitHubIngestionError, DiffAnalysisError) as exc:
        analysis.status = AnalysisStatus.FAILED
        analysis.completed_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to analyze repository changes.",
        ) from exc
    finally:
        if cloned_path is not None:
            cleanup_repository_workspace(cloned_path.parent)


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
