"""Isolated temporary workspace manager for Docker sandbox test execution."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.db.models import GeneratedTestCodeRecord
from app.sandbox.config import SandboxConfig

_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,120}\.py$")
_FORBIDDEN_FILENAMES = frozenset({".env", "conftest.py", "secrets.py", "credentials.py"})


class SandboxWorkspaceError(Exception):
    """Raised when workspace creation, path validation, or artifact limits fail."""


@dataclass(frozen=True)
class SandboxWorkspace:
    """Prepared isolated workspace containing only validated generated test files."""

    execution_id: int
    analysis_id: int
    workspace_dir: Path
    tests_dir: Path
    written_files: list[Path]
    total_bytes: int


class SandboxWorkspaceManager:
    """Creates and cleans up isolated temporary workspaces for sandbox runs."""

    @staticmethod
    def validate_safe_filename(raw_name: str) -> str:
        """Validate a generated test filename, rejecting traversal, absolute paths, and unsafe names."""
        if not raw_name or not isinstance(raw_name, str):
            raise SandboxWorkspaceError("Artifact filename is missing.")
        candidate = raw_name.strip()
        if (
            candidate.startswith("/")
            or candidate.startswith("\\")
            or candidate.startswith(".")
            or ":" in candidate
            or "/" in candidate
            or "\\" in candidate
            or ".." in candidate
        ):
            raise SandboxWorkspaceError(f"Unsafe or non-relative artifact filename '{raw_name}'.")
        if candidate.lower() in _FORBIDDEN_FILENAMES or ".env" in candidate.lower():
            raise SandboxWorkspaceError(f"Forbidden artifact filename '{raw_name}'.")
        if not _SAFE_FILENAME_RE.match(candidate):
            raise SandboxWorkspaceError(
                f"Artifact filename '{raw_name}' must be a simple .py filename."
            )
        return candidate

    @staticmethod
    def _ensure_no_symlinks(path: Path) -> None:
        if path.exists() and path.is_symlink():
            raise SandboxWorkspaceError(f"Symbolic link detected and rejected: '{path.name}'.")

    def create_workspace(
        self,
        *,
        execution_id: int,
        analysis_id: int,
        artifacts: list[GeneratedTestCodeRecord],
        config: SandboxConfig,
    ) -> SandboxWorkspace:
        """Create a unique temporary workspace and write validated test artifacts."""
        if not artifacts:
            raise SandboxWorkspaceError("No generated test code artifacts provided for workspace.")

        root_arg: str | None = None
        if config.workspace_root is not None:
            config.workspace_root.mkdir(parents=True, exist_ok=True)
            self._ensure_no_symlinks(config.workspace_root)
            root_arg = str(config.workspace_root)

        workspace_dir = Path(
            tempfile.mkdtemp(prefix=f"changeecho_sbx_{execution_id}_", dir=root_arg)
        ).resolve()
        tests_dir = (workspace_dir / "tests").resolve()

        written_files: list[Path] = []
        total_bytes = 0
        used_names: set[str] = set()

        try:
            tests_dir.mkdir(parents=False, exist_ok=False)
            self._ensure_no_symlinks(workspace_dir)
            self._ensure_no_symlinks(tests_dir)

            for idx, artifact in enumerate(artifacts, start=1):
                if artifact.analysis_id != analysis_id:
                    raise SandboxWorkspaceError(
                        f"Artifact '{artifact.code_identifier}' belongs to analysis {artifact.analysis_id}, not {analysis_id}."
                    )

                safe_name = self.validate_safe_filename(artifact.file_name)
                if safe_name in used_names:
                    stem = safe_name[:-3]
                    safe_name = f"{stem}_{idx}.py"
                used_names.add(safe_name)

                encoded = (artifact.source_code or "").encode("utf-8")
                if len(encoded) > config.max_file_size_bytes:
                    raise SandboxWorkspaceError(
                        f"Artifact '{artifact.code_identifier}' size ({len(encoded)} bytes) exceeds max_file_size_bytes={config.max_file_size_bytes}."
                    )
                if total_bytes + len(encoded) > config.max_workspace_size_bytes:
                    raise SandboxWorkspaceError(
                        f"Total workspace size exceeds max_workspace_size_bytes={config.max_workspace_size_bytes}."
                    )

                target = (tests_dir / safe_name).resolve()
                if target.parent != tests_dir:
                    raise SandboxWorkspaceError(f"Path containment violation for '{safe_name}'.")
                self._ensure_no_symlinks(target)

                fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
                try:
                    os.write(fd, encoded)
                finally:
                    os.close(fd)

                written_files.append(target)
                total_bytes += len(encoded)

            return SandboxWorkspace(
                execution_id=execution_id,
                analysis_id=analysis_id,
                workspace_dir=workspace_dir,
                tests_dir=tests_dir,
                written_files=written_files,
                total_bytes=total_bytes,
            )
        except Exception:
            self.cleanup_workspace(workspace_dir)
            raise

    @staticmethod
    def cleanup_workspace(workspace_dir: Path | None) -> None:
        """Remove temporary workspace directory safely (including after failure or timeout)."""
        if workspace_dir is None:
            return
        shutil.rmtree(workspace_dir, ignore_errors=True)
