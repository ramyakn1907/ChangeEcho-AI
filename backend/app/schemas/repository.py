"""Pydantic v2 schemas for Repository Management APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Optional
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.db.models import IngestionStatus, RepositorySourceType


def _validate_http_url(url: str) -> str:
    """Validate that a URL uses http/https and includes a network host."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("repository_url must be a valid http or https URL.")
    return cleaned


class RepositoryCreate(BaseModel):
    """Request schema for registering a new repository."""

    name: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="Human-readable name of the repository.",
        examples=["changeecho-ai"],
    )
    source_type: RepositorySourceType = Field(
        ...,
        description="Repository ingestion source type ('github' or 'zip').",
        examples=["github"],
    )
    repository_url: Optional[str] = Field(
        default=None,
        max_length=1024,
        description="Repository URL (required when source_type is 'github').",
        examples=["https://github.com/example/changeecho-ai"],
    )
    default_branch: str = Field(
        default="main",
        min_length=1,
        max_length=255,
        description="Default branch name for repository analysis.",
        examples=["main"],
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Repository name must not be empty.")
        return cleaned

    @field_validator("default_branch")
    @classmethod
    def validate_default_branch(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Default branch must not be empty.")
        return cleaned

    @field_validator("repository_url")
    @classmethod
    def validate_repository_url_format(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        return _validate_http_url(cleaned)

    @model_validator(mode="after")
    def validate_source_requirements(self) -> "RepositoryCreate":
        if self.source_type == RepositorySourceType.GITHUB and not self.repository_url:
            raise ValueError("GitHub repositories must include a valid repository_url.")
        return self


class RepositoryUpdate(BaseModel):
    """Request schema for updating an existing repository."""

    name: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=255,
        description="Updated repository name.",
    )
    source_type: Optional[RepositorySourceType] = Field(
        default=None,
        description="Updated repository source type ('github' or 'zip').",
    )
    repository_url: Optional[str] = Field(
        default=None,
        max_length=1024,
        description="Updated repository URL.",
    )
    default_branch: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=255,
        description="Updated default branch name.",
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Repository name must not be empty.")
        return cleaned

    @field_validator("default_branch")
    @classmethod
    def validate_default_branch(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Default branch must not be empty.")
        return cleaned

    @field_validator("repository_url")
    @classmethod
    def validate_repository_url_format(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        return _validate_http_url(cleaned)


class RepositoryResponse(BaseModel):
    """Response schema representing a single repository."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    source_type: RepositorySourceType
    repository_url: Optional[str] = None
    default_branch: str
    ingestion_status: IngestionStatus = IngestionStatus.PENDING
    last_ingested_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class RepositoryListResponse(BaseModel):
    """Response schema for a list of repositories."""

    items: list[RepositoryResponse]
    total: int
