"""Business logic and database operations for repository management."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import Repository, RepositorySourceType
from app.schemas.repository import RepositoryCreate, RepositoryUpdate


class RepositoryNotFoundError(Exception):
    """Raised when a requested repository does not exist."""


class DuplicateRepositoryError(Exception):
    """Raised when registering or updating a repository conflicts with an existing one."""


class RepositoryValidationError(Exception):
    """Raised when a repository state transition violates domain validation rules."""


class RepositoryServiceError(Exception):
    """Raised on unexpected database failures without leaking internal details."""


def _ensure_no_duplicate(
    db: Session,
    name: str,
    source_type: RepositorySourceType,
    repository_url: str | None,
    exclude_id: int | None = None,
) -> None:
    """Check for duplicate repository registrations by URL or (name, source_type)."""
    if repository_url:
        stmt = select(Repository).where(Repository.repository_url == repository_url)
        if exclude_id is not None:
            stmt = stmt.where(Repository.id != exclude_id)
        if db.execute(stmt).scalar_one_or_none() is not None:
            raise DuplicateRepositoryError(
                "A repository with this repository_url is already registered."
            )

    name_stmt = select(Repository).where(
        Repository.name == name,
        Repository.source_type == source_type,
    )
    if exclude_id is not None:
        name_stmt = name_stmt.where(Repository.id != exclude_id)
    if db.execute(name_stmt).scalar_one_or_none() is not None:
        raise DuplicateRepositoryError(
            "A repository with this name and source_type is already registered."
        )


def create_repository(db: Session, payload: RepositoryCreate) -> Repository:
    """Create and persist a new Repository record."""
    try:
        _ensure_no_duplicate(
            db=db,
            name=payload.name,
            source_type=payload.source_type,
            repository_url=payload.repository_url,
        )
        repository = Repository(
            name=payload.name,
            source_type=payload.source_type,
            repository_url=payload.repository_url,
            default_branch=payload.default_branch,
        )
        db.add(repository)
        db.commit()
        db.refresh(repository)
        return repository
    except (DuplicateRepositoryError, RepositoryValidationError):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise RepositoryServiceError("Failed to create repository.") from exc


def get_repository_by_id(db: Session, repository_id: int) -> Repository:
    """Retrieve a repository by ID or raise RepositoryNotFoundError."""
    try:
        repository = db.get(Repository, repository_id)
    except SQLAlchemyError as exc:
        raise RepositoryServiceError("Failed to retrieve repository.") from exc

    if repository is None:
        raise RepositoryNotFoundError(f"Repository with id {repository_id} was not found.")
    return repository


def get_all_repositories(
    db: Session,
    skip: int = 0,
    limit: int = 100,
) -> tuple[list[Repository], int]:
    """Return paginated repositories and total count."""
    try:
        total = db.execute(select(func.count()).select_from(Repository)).scalar_one()
        stmt = select(Repository).order_by(Repository.id.asc()).offset(skip).limit(limit)
        items = list(db.execute(stmt).scalars().all())
        return items, int(total)
    except SQLAlchemyError as exc:
        raise RepositoryServiceError("Failed to list repositories.") from exc


def update_repository(
    db: Session,
    repository_id: int,
    payload: RepositoryUpdate,
) -> Repository:
    """Update an existing repository's fields and persist changes."""
    try:
        repository = get_repository_by_id(db, repository_id)
        updates = payload.model_dump(exclude_unset=True)

        next_name = updates.get("name", repository.name)
        next_source_type = updates.get("source_type", repository.source_type)
        next_url = updates.get("repository_url", repository.repository_url)

        if next_source_type == RepositorySourceType.GITHUB and not next_url:
            raise RepositoryValidationError(
                "GitHub repositories must include a valid repository_url."
            )

        _ensure_no_duplicate(
            db=db,
            name=next_name,
            source_type=next_source_type,
            repository_url=next_url,
            exclude_id=repository_id,
        )

        for field, value in updates.items():
            setattr(repository, field, value)

        db.commit()
        db.refresh(repository)
        return repository
    except (RepositoryNotFoundError, DuplicateRepositoryError, RepositoryValidationError):
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise RepositoryServiceError("Failed to update repository.") from exc


def delete_repository(db: Session, repository_id: int) -> None:
    """Delete a repository by ID or raise RepositoryNotFoundError."""
    try:
        repository = get_repository_by_id(db, repository_id)
        db.delete(repository)
        db.commit()
    except RepositoryNotFoundError:
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise RepositoryServiceError("Failed to delete repository.") from exc
