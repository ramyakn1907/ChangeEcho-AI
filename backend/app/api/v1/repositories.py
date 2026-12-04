"""Repository management API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.repository import (
    RepositoryCreate,
    RepositoryListResponse,
    RepositoryResponse,
    RepositoryUpdate,
)
from app.services.repository_service import (
    DuplicateRepositoryError,
    RepositoryNotFoundError,
    RepositoryServiceError,
    RepositoryValidationError,
    create_repository,
    delete_repository,
    get_all_repositories,
    get_repository_by_id,
    update_repository,
)

router = APIRouter()


@router.post(
    "/",
    response_model=RepositoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new repository",
    description="Register a GitHub or ZIP-based repository for change impact analysis.",
    responses={
        409: {"description": "Duplicate repository registration."},
        422: {"description": "Validation error in repository payload."},
        500: {"description": "Internal database error."},
    },
)
def create_repository_endpoint(
    payload: RepositoryCreate,
    db: Session = Depends(get_db),
) -> RepositoryResponse:
    """Create a new repository record."""
    try:
        repository = create_repository(db, payload)
        return RepositoryResponse.model_validate(repository)
    except DuplicateRepositoryError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except RepositoryValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except RepositoryServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while creating the repository.",
        ) from exc


@router.get(
    "/",
    response_model=RepositoryListResponse,
    status_code=status.HTTP_200_OK,
    summary="List registered repositories",
    description="Retrieve a paginated list of registered repositories.",
    responses={
        500: {"description": "Internal database error."},
    },
)
def list_repositories_endpoint(
    skip: int = Query(default=0, ge=0, description="Number of records to skip."),
    limit: int = Query(default=100, ge=1, le=500, description="Maximum records to return."),
    db: Session = Depends(get_db),
) -> RepositoryListResponse:
    """List all registered repositories."""
    try:
        items, total = get_all_repositories(db, skip=skip, limit=limit)
        return RepositoryListResponse(
            items=[RepositoryResponse.model_validate(item) for item in items],
            total=total,
        )
    except RepositoryServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while listing repositories.",
        ) from exc


@router.get(
    "/{repository_id}",
    response_model=RepositoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get repository by ID",
    description="Retrieve metadata for a single registered repository.",
    responses={
        404: {"description": "Repository not found."},
        500: {"description": "Internal database error."},
    },
)
def get_repository_endpoint(
    repository_id: int,
    db: Session = Depends(get_db),
) -> RepositoryResponse:
    """Retrieve a repository by its ID."""
    try:
        repository = get_repository_by_id(db, repository_id)
        return RepositoryResponse.model_validate(repository)
    except RepositoryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RepositoryServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while retrieving the repository.",
        ) from exc


@router.put(
    "/{repository_id}",
    response_model=RepositoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Update repository",
    description="Update metadata for an existing registered repository.",
    responses={
        404: {"description": "Repository not found."},
        409: {"description": "Duplicate repository conflict."},
        422: {"description": "Validation error in update payload."},
        500: {"description": "Internal database error."},
    },
)
def update_repository_endpoint(
    repository_id: int,
    payload: RepositoryUpdate,
    db: Session = Depends(get_db),
) -> RepositoryResponse:
    """Update an existing repository."""
    try:
        repository = update_repository(db, repository_id, payload)
        return RepositoryResponse.model_validate(repository)
    except RepositoryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DuplicateRepositoryError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except RepositoryValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except RepositoryServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while updating the repository.",
        ) from exc


@router.delete(
    "/{repository_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete repository",
    description="Delete a registered repository and its associated records.",
    responses={
        404: {"description": "Repository not found."},
        500: {"description": "Internal database error."},
    },
)
def delete_repository_endpoint(
    repository_id: int,
    db: Session = Depends(get_db),
) -> Response:
    """Delete a repository by its ID."""
    try:
        delete_repository(db, repository_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except RepositoryNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RepositoryServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while deleting the repository.",
        ) from exc
