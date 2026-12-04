"""Secure ZIP repository ingestion service."""

from __future__ import annotations

import os
import re
import shutil
import stat
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.services.github_service import (
    IGNORED_DIRECTORIES,
    _detect_language,
    _ensure_within_workspace,
    _handle_remove_readonly,
    _is_binary_file,
)

_DRIVE_LETTER_RE = re.compile(r"^[A-Za-z]:")
_ZIP_IGNORED_DIRS: frozenset[str] = IGNORED_DIRECTORIES | {"__MACOSX"}
_COMMON_PROJECT_FILES: tuple[str, ...] = (
    "README.md",
    "package.json",
    "requirements.txt",
    "pyproject.toml",
    "pom.xml",
    "build.gradle",
    "Cargo.toml",
    "go.mod",
)
_STREAM_CHUNK_SIZE = 65536


class ZipIngestionError(Exception):
    """Base exception for ZIP repository ingestion failures."""


class InvalidZipArchiveError(ZipIngestionError):
    """Raised when an uploaded file is empty, malformed, or not a valid ZIP."""


class ZipSecurityError(ZipIngestionError):
    """Raised when a ZIP archive violates security constraints (e.g., ZIP Slip, symlink, bomb)."""


class ZipSizeLimitError(ZipIngestionError):
    """Raised when upload, entry count, or extracted size exceeds configured limits."""


@dataclass(frozen=True)
class ZipInspectionSummary:
    """Validated metadata produced before extracting a ZIP archive."""

    entry_count: int
    total_compressed_bytes: int
    total_uncompressed_bytes: int
    validated_entries: list[str]


def get_zip_workspace_root(workspace_root: Path | None = None) -> Path:
    """Return the resolved dedicated workspace root for ZIP extraction."""
    if workspace_root is not None:
        root = workspace_root.resolve()
    else:
        settings = get_settings()
        if settings.ZIP_INGESTION_WORKSPACE_DIR:
            root = Path(settings.ZIP_INGESTION_WORKSPACE_DIR).resolve()
        else:
            root = (Path(tempfile.gettempdir()) / "changeecho_zip_workspaces").resolve()

    root.mkdir(parents=True, exist_ok=True)
    return root


def validate_zip_file(
    file_path: Path,
    max_upload_size_bytes: int | None = None,
) -> None:
    """Validate that file_path exists, is non-empty, within size limits, and has a ZIP signature."""
    if not file_path.exists() or not file_path.is_file():
        raise InvalidZipArchiveError("Uploaded ZIP file does not exist.")

    settings = get_settings()
    size_limit = (
        max_upload_size_bytes
        if max_upload_size_bytes is not None
        else settings.MAX_ZIP_UPLOAD_SIZE_MB * 1024 * 1024
    )

    file_size = file_path.stat().st_size
    if file_size == 0:
        raise InvalidZipArchiveError("Uploaded ZIP file is empty.")
    if file_size > size_limit:
        raise ZipSizeLimitError(
            f"Uploaded ZIP file exceeds maximum allowed size of {settings.MAX_ZIP_UPLOAD_SIZE_MB} MB."
        )

    with file_path.open("rb") as handle:
        magic = handle.read(4)
    if magic not in {b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"} or not zipfile.is_zipfile(file_path):
        raise InvalidZipArchiveError("Uploaded file is not a valid ZIP archive.")


def _validate_archive_entry_path(raw_name: str) -> str:
    """Validate a ZIP entry path against traversal, absolute paths, and drive letters."""
    if "\x00" in raw_name:
        raise ZipSecurityError("ZIP archive contains an entry with null bytes.")

    normalized = raw_name.replace("\\", "/")
    if not normalized or normalized.startswith("/") or _DRIVE_LETTER_RE.match(normalized):
        raise ZipSecurityError("ZIP archive contains an unsafe absolute or drive-letter path.")

    parts = [part for part in normalized.split("/") if part]
    if not parts or any(part in {".", ".."} for part in parts):
        raise ZipSecurityError("ZIP archive contains a path traversal entry.")

    return "/".join(parts)


def _is_symlink_zip_entry(info: zipfile.ZipInfo) -> bool:
    """Return True if the ZipInfo Unix mode bits indicate a symbolic link."""
    unix_mode = (info.external_attr >> 16) & 0o170000
    return stat.S_ISLNK(unix_mode)


def inspect_zip_archive(
    zip_path: Path,
    max_entries: int | None = None,
    max_extracted_bytes: int | None = None,
    max_compression_ratio: float | None = None,
) -> ZipInspectionSummary:
    """Inspect and validate every ZIP entry before any extraction occurs."""
    settings = get_settings()
    entry_limit = max_entries if max_entries is not None else settings.MAX_ZIP_ENTRIES
    extracted_limit = (
        max_extracted_bytes
        if max_extracted_bytes is not None
        else settings.MAX_ZIP_EXTRACTED_SIZE_MB * 1024 * 1024
    )
    ratio_limit = (
        max_compression_ratio
        if max_compression_ratio is not None
        else settings.MAX_ZIP_COMPRESSION_RATIO
    )

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = zf.infolist()
    except (zipfile.BadZipFile, OSError) as exc:
        raise InvalidZipArchiveError("Malformed or corrupted ZIP archive.") from exc

    if not infos:
        raise InvalidZipArchiveError("ZIP archive contains no entries.")
    if len(infos) > entry_limit:
        raise ZipSizeLimitError(f"ZIP archive exceeds maximum entry limit of {entry_limit}.")

    seen_paths: set[str] = set()
    validated_files: list[str] = []
    total_compressed = 0
    total_uncompressed = 0

    for info in infos:
        if _is_symlink_zip_entry(info):
            raise ZipSecurityError("ZIP archive contains a forbidden symbolic link entry.")

        safe_rel = _validate_archive_entry_path(info.filename)
        is_dir = info.is_dir() or info.filename.replace("\\", "/").endswith("/")

        if not is_dir:
            dedup_key = safe_rel.lower()
            if dedup_key in seen_paths:
                raise ZipSecurityError("ZIP archive contains duplicate or conflicting file paths.")
            seen_paths.add(dedup_key)

            if info.file_size > extracted_limit:
                raise ZipSizeLimitError("ZIP archive contains an oversized extracted file.")

            if info.compress_size == 0 and info.file_size > 0:
                raise ZipSecurityError("ZIP archive contains suspicious compression metadata.")
            if info.compress_size > 0 and (info.file_size / info.compress_size) > ratio_limit:
                raise ZipSecurityError("ZIP archive exceeds maximum allowed compression ratio.")

            total_compressed += info.compress_size
            total_uncompressed += info.file_size
            if total_uncompressed > extracted_limit:
                raise ZipSizeLimitError("ZIP archive exceeds maximum total extracted size.")

            validated_files.append(safe_rel)

    if not validated_files:
        raise InvalidZipArchiveError("ZIP archive contains no extractable files.")

    return ZipInspectionSummary(
        entry_count=len(infos),
        total_compressed_bytes=total_compressed,
        total_uncompressed_bytes=total_uncompressed,
        validated_entries=validated_files,
    )


def cleanup_zip_workspace(
    workspace_path: Path,
    workspace_root: Path | None = None,
) -> None:
    """Safely delete an extracted ZIP workspace inside workspace_root."""
    root = get_zip_workspace_root(workspace_root)
    resolved_target = _ensure_within_workspace(workspace_path, root)
    if resolved_target.exists():
        shutil.rmtree(resolved_target, onerror=_handle_remove_readonly)


def extract_zip_repository(
    zip_path: Path,
    workspace_root: Path | None = None,
    max_entries: int | None = None,
    max_extracted_bytes: int | None = None,
    max_compression_ratio: float | None = None,
) -> Path:
    """Validate and safely extract a ZIP repository into an isolated workspace directory."""
    settings = get_settings()
    extracted_limit = (
        max_extracted_bytes
        if max_extracted_bytes is not None
        else settings.MAX_ZIP_EXTRACTED_SIZE_MB * 1024 * 1024
    )

    validate_zip_file(zip_path)
    inspect_zip_archive(
        zip_path,
        max_entries=max_entries,
        max_extracted_bytes=extracted_limit,
        max_compression_ratio=max_compression_ratio,
    )

    resolved_root = get_zip_workspace_root(workspace_root)
    workspace_dir = Path(tempfile.mkdtemp(prefix="zip_", dir=resolved_root))
    _ensure_within_workspace(workspace_dir, resolved_root)

    actual_extracted_bytes = 0
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for info in zf.infolist():
                if _is_symlink_zip_entry(info):
                    raise ZipSecurityError("ZIP archive contains a forbidden symbolic link entry.")

                safe_rel = _validate_archive_entry_path(info.filename)
                is_dir = info.is_dir() or info.filename.replace("\\", "/").endswith("/")
                dest_path = _ensure_within_workspace(workspace_dir / safe_rel, workspace_dir)

                if is_dir:
                    dest_path.mkdir(parents=True, exist_ok=True)
                    continue

                dest_path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, dest_path.open("wb") as dst:
                    while True:
                        chunk = src.read(_STREAM_CHUNK_SIZE)
                        if not chunk:
                            break
                        actual_extracted_bytes += len(chunk)
                        if actual_extracted_bytes > extracted_limit:
                            raise ZipSizeLimitError(
                                "ZIP archive exceeds maximum total extracted size during extraction."
                            )
                        dst.write(chunk)

        return workspace_dir
    except Exception:
        cleanup_zip_workspace(workspace_dir, resolved_root)
        raise


def detect_project_root(extracted_dir: Path) -> Path:
    """Detect the project root directory inside an extracted ZIP workspace."""
    entries = [
        entry
        for entry in extracted_dir.iterdir()
        if entry.name not in {"__MACOSX", ".DS_Store"}
    ]
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return extracted_dir


def get_zip_repository_files(
    project_root: Path,
    max_files: int | None = None,
    max_file_size_bytes: int | None = None,
) -> list[dict[str, Any]]:
    """Recursively discover non-binary, non-ignored files inside an extracted ZIP project."""
    settings = get_settings()
    file_limit = max_files if max_files is not None else settings.MAX_REPO_FILES
    size_limit = (
        max_file_size_bytes if max_file_size_bytes is not None else settings.MAX_FILE_SIZE_BYTES
    )

    resolved_root = project_root.resolve()
    discovered: list[dict[str, Any]] = []

    for root, dirs, files in os.walk(resolved_root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in _ZIP_IGNORED_DIRS)
        for filename in sorted(files):
            if len(discovered) >= file_limit:
                return discovered

            full_path = (Path(root) / filename).resolve()
            if not full_path.is_relative_to(resolved_root) or full_path.is_symlink():
                continue
            if not full_path.is_file():
                continue

            try:
                size_bytes = full_path.stat().st_size
            except OSError:
                continue

            if size_bytes > size_limit or _is_binary_file(full_path):
                continue

            rel_path = full_path.relative_to(resolved_root).as_posix()
            discovered.append(
                {
                    "relative_path": rel_path,
                    "extension": full_path.suffix.lower(),
                    "language": _detect_language(full_path),
                    "size_bytes": size_bytes,
                }
            )

    return discovered


def get_zip_repository_metadata(
    project_root: Path,
    extracted_root: Path,
    project_name: str,
    files: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Extract structured metadata from an extracted ZIP repository."""
    discovered = files if files is not None else get_zip_repository_files(project_root)

    rel_root = project_root.resolve().relative_to(extracted_root.resolve()).as_posix()
    extensions = sorted({item["extension"] for item in discovered if item["extension"]})
    languages = sorted({item["language"] for item in discovered if item["language"]})
    total_size = sum(int(item["size_bytes"]) for item in discovered)
    present_project_files = [
        marker for marker in _COMMON_PROJECT_FILES if (project_root / marker).is_file()
    ]

    return {
        "project_name": project_name,
        "detected_project_root": rel_root,
        "total_file_count": len(discovered),
        "total_extracted_size_bytes": total_size,
        "extensions": extensions,
        "languages": languages,
        "present_project_files": present_project_files,
    }
