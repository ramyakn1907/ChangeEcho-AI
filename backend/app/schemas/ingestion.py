"""Pydantic v2 schemas for GitHub repository ingestion endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from app.db.models import IngestionStatus, RepositorySourceType


class GitHubMetadataResponse(BaseModel):
    """Structured metadata extracted from an ingested GitHub repository."""

    repository_name: str
    owner: str
    remote_url: str
    default_branch: str
    commit_sha: str
    latest_commit_message: str
    latest_commit_timestamp: str
    commit_author: str
    branch_count: int
    file_count: int


class DiscoveredFileResponse(BaseModel):
    """Metadata for a single discovered non-binary repository file."""

    relative_path: str
    extension: str
    language: Optional[str] = None
    size_bytes: int


class RepositoryIngestionResponse(BaseModel):
    """Response returned after triggering GitHub repository ingestion."""

    repository_id: int
    ingestion_status: IngestionStatus
    last_ingested_at: Optional[datetime] = None
    metadata: GitHubMetadataResponse
    discovered_files_count: int = Field(ge=0)


class RepositoryFilesResponse(BaseModel):
    """Response containing discovered files for an ingested repository."""

    repository_id: int
    total: int
    files: list[DiscoveredFileResponse]


class ZipMetadataResponse(BaseModel):
    """Structured metadata extracted from an uploaded ZIP repository."""

    project_name: str
    detected_project_root: str
    total_file_count: int
    total_extracted_size_bytes: int
    extensions: list[str]
    languages: list[str]
    present_project_files: list[str]


class ZipRepositoryIngestionResponse(BaseModel):
    """Response returned after uploading and ingesting a ZIP repository."""

    repository_id: int
    name: str
    source_type: RepositorySourceType
    ingestion_status: IngestionStatus
    last_ingested_at: Optional[datetime] = None
    metadata: ZipMetadataResponse
    discovered_files_count: int = Field(ge=0)
    files: list[DiscoveredFileResponse]
