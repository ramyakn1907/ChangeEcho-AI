"""GitHub repository ingestion API endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import tempfile

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import IngestionStatus, Repository, RepositorySourceType
from app.db.session import get_db
from app.schemas.ingestion import (
    DiscoveredFileResponse,
    GitHubMetadataResponse,
    RepositoryFilesResponse,
    RepositoryIngestionResponse,
    ZipMetadataResponse,
    ZipRepositoryIngestionResponse,
)
from app.services.github_service import (
    GitHubAuthenticationError,
    GitHubIngestionError,
    GitHubRepositoryNotFoundError,
    InvalidGitHubURLError,
    cleanup_repository_workspace,
    clone_repository,
    get_repository_files,
    get_repository_metadata,
    sanitize_message,
)
from app.services.repository_service import RepositoryNotFoundError, get_repository_by_id
from app.services.zip_ingestion_service import (
    InvalidZipArchiveError,
    ZipIngestionError,
    ZipSecurityError,
    ZipSizeLimitError,
    cleanup_zip_workspace,
    detect_project_root,
    extract_zip_repository,
    get_zip_repository_files,
    get_zip_repository_metadata,
    get_zip_workspace_root,
)

router = APIRouter()


def _get_github_repository_or_error(db: Session, repository_id: int) -> Repository:
    """Fetch repository by ID and ensure it is a GitHub repository."""
    try:
        repository = get_repository_by_id(db, repository_id)
    except RepositoryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if repository.source_type != RepositorySourceType.GITHUB:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="GitHub ingestion is only supported for repositories with source_type='github'.",
        )
    if not repository.repository_url:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Repository does not have a valid repository_url.",
        )
    return repository


@router.post(
    "/{repository_id}/ingest",
    response_model=RepositoryIngestionResponse,
    status_code=status.HTTP_200_OK,
    summary="Ingest GitHub repository",
    description="Securely clone a registered GitHub repository, extract metadata, and discover files.",
    responses={
        400: {"description": "Repository is not a GitHub repository."},
        401: {"description": "GitHub authentication failed."},
        404: {"description": "Repository not found."},
        422: {"description": "Invalid GitHub repository URL."},
        502: {"description": "GitHub ingestion failed."},
    },
)
def ingest_github_repository_endpoint(
    repository_id: int,
    db: Session = Depends(get_db),
) -> RepositoryIngestionResponse:
    """Trigger secure GitHub ingestion for a registered repository."""
    repository = _get_github_repository_or_error(db, repository_id)
    settings = get_settings()

    repository.ingestion_status = IngestionStatus.CLONING
    repository.ingestion_error = None
    db.commit()

    cloned_path = None
    try:
        cloned_path = clone_repository(
            repository_url=repository.repository_url or "",
            branch=repository.default_branch,
        )
        metadata = get_repository_metadata(cloned_path, repository.repository_url or "")
        files = get_repository_files(cloned_path)

        now = datetime.now(timezone.utc)
        repository.ingestion_status = IngestionStatus.COMPLETED
        repository.last_ingested_at = now
        repository.default_branch = metadata["default_branch"]
        repository.ingestion_error = None
        repository.ingestion_metadata = {
            "metadata": metadata,
            "files": files,
        }
        db.commit()
        db.refresh(repository)

        return RepositoryIngestionResponse(
            repository_id=repository.id,
            ingestion_status=repository.ingestion_status,
            last_ingested_at=repository.last_ingested_at,
            metadata=GitHubMetadataResponse(**metadata),
            discovered_files_count=len(files),
        )
    except InvalidGitHubURLError as exc:
        repository.ingestion_status = IngestionStatus.FAILED
        repository.ingestion_error = sanitize_message(str(exc), settings.GITHUB_TOKEN or None)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=repository.ingestion_error,
        ) from exc
    except GitHubAuthenticationError as exc:
        repository.ingestion_status = IngestionStatus.FAILED
        repository.ingestion_error = "GitHub authentication failed."
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="GitHub authentication failed.",
        ) from exc
    except GitHubRepositoryNotFoundError as exc:
        repository.ingestion_status = IngestionStatus.FAILED
        repository.ingestion_error = "GitHub repository was not found."
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="GitHub repository was not found.",
        ) from exc
    except GitHubIngestionError as exc:
        safe_msg = sanitize_message(str(exc), settings.GITHUB_TOKEN or None)
        repository.ingestion_status = IngestionStatus.FAILED
        repository.ingestion_error = safe_msg
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="GitHub repository ingestion failed.",
        ) from exc
    finally:
        if cloned_path is not None:
            cleanup_repository_workspace(cloned_path.parent)


@router.get(
    "/{repository_id}/metadata",
    response_model=GitHubMetadataResponse,
    status_code=status.HTTP_200_OK,
    summary="Get ingested repository metadata",
    description="Return extracted GitHub metadata from the latest completed ingestion.",
    responses={
        400: {"description": "Repository is not a GitHub repository."},
        404: {"description": "Repository not found or not yet ingested."},
    },
)
def get_repository_metadata_endpoint(
    repository_id: int,
    db: Session = Depends(get_db),
) -> GitHubMetadataResponse:
    """Return stored ingestion metadata for a GitHub repository."""
    repository = _get_github_repository_or_error(db, repository_id)
    if not repository.ingestion_metadata or "metadata" not in repository.ingestion_metadata:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository has not been ingested yet.",
        )
    return GitHubMetadataResponse(**repository.ingestion_metadata["metadata"])


@router.get(
    "/{repository_id}/files",
    response_model=RepositoryFilesResponse,
    status_code=status.HTTP_200_OK,
    summary="List discovered repository files",
    description="Return non-binary source files discovered during the latest ingestion.",
    responses={
        400: {"description": "Repository is not a GitHub repository."},
        404: {"description": "Repository not found or not yet ingested."},
    },
)
def get_repository_files_endpoint(
    repository_id: int,
    db: Session = Depends(get_db),
) -> RepositoryFilesResponse:
    """Return discovered relative file paths and metadata for an ingested repository."""
    repository = _get_github_repository_or_error(db, repository_id)
    if not repository.ingestion_metadata or "files" not in repository.ingestion_metadata:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository has not been ingested yet.",
        )
    files = [DiscoveredFileResponse(**item) for item in repository.ingestion_metadata["files"]]
    return RepositoryFilesResponse(
        repository_id=repository.id,
        total=len(files),
        files=files,
    )


@router.post(
    "/upload-zip",
    response_model=ZipRepositoryIngestionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and ingest ZIP repository",
    description="Upload a ZIP source archive, validate it for security, extract safely, and register metadata.",
    responses={
        400: {"description": "Invalid or unsafe ZIP archive."},
        409: {"description": "Duplicate ZIP repository name."},
        413: {"description": "ZIP upload or extracted size exceeds configured limits."},
        422: {"description": "Invalid form input."},
    },
)
async def upload_zip_repository_endpoint(
    name: str = Form(..., description="Human-readable name for the ZIP repository."),
    file: UploadFile = File(..., description="ZIP archive containing project source code."),
    db: Session = Depends(get_db),
) -> ZipRepositoryIngestionResponse:
    """Securely upload, validate, extract, and register a ZIP repository."""
    cleaned_name = name.strip()
    if not cleaned_name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Repository name must not be empty.",
        )

    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file must have a .zip extension.",
        )

    existing = db.execute(
        select(Repository).where(
            Repository.name == cleaned_name,
            Repository.source_type == RepositorySourceType.ZIP,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A ZIP repository with this name is already registered.",
        )

    settings = get_settings()
    max_upload_bytes = settings.MAX_ZIP_UPLOAD_SIZE_MB * 1024 * 1024
    workspace_root = get_zip_workspace_root()

    temp_fd, temp_name = tempfile.mkstemp(prefix="upload_", suffix=".zip", dir=workspace_root)
    temp_zip_path = Path(temp_name)
    extracted_dir: Path | None = None
    repository: Repository | None = None

    try:
        total_written = 0
        with os.fdopen(temp_fd, "wb") as out_file:
            while True:
                chunk = await file.read(65536)
                if not chunk:
                    break
                total_written += len(chunk)
                if total_written > max_upload_bytes:
                    raise ZipSizeLimitError(
                        f"Uploaded ZIP file exceeds maximum allowed size of {settings.MAX_ZIP_UPLOAD_SIZE_MB} MB."
                    )
                out_file.write(chunk)

        repository = Repository(
            name=cleaned_name,
            source_type=RepositorySourceType.ZIP,
            repository_url=None,
            default_branch="main",
            ingestion_status=IngestionStatus.CLONING,
        )
        db.add(repository)
        db.commit()
        db.refresh(repository)

        extracted_dir = extract_zip_repository(temp_zip_path, workspace_root=workspace_root)
        project_root = detect_project_root(extracted_dir)
        files = get_zip_repository_files(project_root)
        metadata = get_zip_repository_metadata(
            project_root=project_root,
            extracted_root=extracted_dir,
            project_name=cleaned_name,
            files=files,
        )

        snapshot_files: dict[str, str] = {}
        for item in files:
            rel = item["relative_path"]
            candidate = (project_root / rel).resolve()
            if candidate.is_file() and item["size_bytes"] <= settings.MAX_DIFF_FILE_SIZE_BYTES:
                try:
                    snapshot_files[rel] = candidate.read_text(encoding="utf-8")
                except (UnicodeDecodeError, OSError):
                    pass

        repository.ingestion_status = IngestionStatus.COMPLETED
        repository.last_ingested_at = datetime.now(timezone.utc)
        repository.ingestion_error = None
        repository.ingestion_metadata = {
            "metadata": metadata,
            "files": files,
            "snapshot_files": snapshot_files,
        }
        db.commit()
        db.refresh(repository)

        return ZipRepositoryIngestionResponse(
            repository_id=repository.id,
            name=repository.name,
            source_type=repository.source_type,
            ingestion_status=repository.ingestion_status,
            last_ingested_at=repository.last_ingested_at,
            metadata=ZipMetadataResponse(**metadata),
            discovered_files_count=len(files),
            files=[DiscoveredFileResponse(**item) for item in files],
        )
    except ZipSizeLimitError as exc:
        if repository is not None:
            repository.ingestion_status = IngestionStatus.FAILED
            repository.ingestion_error = str(exc)
            db.commit()
        else:
            db.rollback()
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=str(exc),
        ) from exc
    except (InvalidZipArchiveError, ZipSecurityError, ZipIngestionError) as exc:
        if repository is not None:
            repository.ingestion_status = IngestionStatus.FAILED
            repository.ingestion_error = str(exc)
            db.commit()
        else:
            db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    finally:
        await file.close()
        if temp_zip_path.exists():
            temp_zip_path.unlink(missing_ok=True)
        if extracted_dir is not None:
            cleanup_zip_workspace(extracted_dir, workspace_root=workspace_root)
