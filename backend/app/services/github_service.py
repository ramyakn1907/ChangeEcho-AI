"""Secure GitHub repository ingestion service using the Git CLI."""

from __future__ import annotations

import base64
import logging
import os
import re
import shutil
import stat
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_GITHUB_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")

IGNORED_DIRECTORIES: frozenset[str] = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "dist",
        "build",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".tox",
        ".eggs",
    }
)

BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".bmp",
        ".ico",
        ".webp",
        ".svg",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".7z",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".pyd",
        ".pyc",
        ".pyo",
        ".class",
        ".jar",
        ".woff",
        ".woff2",
        ".ttf",
        ".eot",
        ".mp3",
        ".mp4",
        ".wav",
        ".avi",
        ".mov",
        ".sqlite",
        ".db",
    }
)

EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".java": "java",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "csharp",
    ".cpp": "cpp",
    ".c": "c",
    ".h": "c",
    ".hpp": "cpp",
    ".html": "html",
    ".css": "css",
    ".scss": "scss",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".md": "markdown",
    ".sql": "sql",
    ".sh": "shell",
    ".ps1": "powershell",
}


class GitHubIngestionError(Exception):
    """Base error for GitHub repository ingestion failures."""


class InvalidGitHubURLError(GitHubIngestionError):
    """Raised when a repository URL is not a valid GitHub HTTPS repository URL."""


class GitHubSecurityError(GitHubIngestionError):
    """Raised when a security boundary (such as workspace containment) is violated."""


class GitHubAuthenticationError(GitHubIngestionError):
    """Raised when private repository authentication fails."""


class GitHubRepositoryNotFoundError(GitHubIngestionError):
    """Raised when the target GitHub repository cannot be found."""


@dataclass(frozen=True)
class ParsedGitHubURL:
    """Normalized GitHub repository coordinates."""

    owner: str
    repo: str
    normalized_url: str


def sanitize_message(message: str, token: str | None = None) -> str:
    """Remove any GitHub token or authorization header from error/log strings."""
    cleaned = message
    if token:
        cleaned = cleaned.replace(token, "[REDACTED]")
    cleaned = re.sub(r"x-access-token:[^\s@]+@", "x-access-token:[REDACTED]@", cleaned)
    cleaned = re.sub(r"AUTHORIZATION:\s*basic\s+[A-Za-z0-9+/=]+", "AUTHORIZATION: [REDACTED]", cleaned, flags=re.IGNORECASE)
    return cleaned


def validate_github_url(url: str) -> ParsedGitHubURL:
    """Validate and normalize a public/private GitHub HTTPS repository URL."""
    if not isinstance(url, str) or not url.strip():
        raise InvalidGitHubURLError("Repository URL must be a non-empty string.")

    raw = url.strip()
    parsed = urlparse(raw)

    if parsed.scheme != "https":
        raise InvalidGitHubURLError("Only HTTPS GitHub repository URLs are supported.")

    if parsed.username or parsed.password:
        raise InvalidGitHubURLError("Repository URL must not embed credentials.")

    if parsed.hostname is None or parsed.hostname.lower() != "github.com":
        raise InvalidGitHubURLError("Only github.com repository URLs are supported.")

    if parsed.query or parsed.fragment:
        raise InvalidGitHubURLError("Repository URL must not contain query parameters or fragments.")

    path_parts = [part for part in parsed.path.split("/") if part]
    if len(path_parts) != 2:
        raise InvalidGitHubURLError(
            "GitHub repository URL must follow the format https://github.com/<owner>/<repo>."
        )

    owner, repo_part = path_parts
    repo = repo_part[:-4] if repo_part.endswith(".git") else repo_part

    if not owner or not repo or owner in {".", ".."} or repo in {".", ".."}:
        raise InvalidGitHubURLError("Invalid GitHub owner or repository name.")

    if not _GITHUB_SEGMENT_RE.match(owner) or not _GITHUB_SEGMENT_RE.match(repo):
        raise InvalidGitHubURLError("GitHub owner or repository name contains invalid characters.")

    normalized = f"https://github.com/{owner}/{repo}.git"
    return ParsedGitHubURL(owner=owner, repo=repo, normalized_url=normalized)


def get_workspace_root(workspace_root: Path | None = None) -> Path:
    """Return the resolved, dedicated temporary workspace root directory."""
    if workspace_root is not None:
        root = workspace_root.resolve()
    else:
        settings = get_settings()
        if settings.INGESTION_WORKSPACE_DIR:
            root = Path(settings.INGESTION_WORKSPACE_DIR).resolve()
        else:
            root = (Path(tempfile.gettempdir()) / "changeecho_workspaces").resolve()

    root.mkdir(parents=True, exist_ok=True)
    return root


def _ensure_within_workspace(target_path: Path, workspace_root: Path) -> Path:
    """Verify target_path is strictly inside workspace_root to prevent path traversal."""
    resolved_root = workspace_root.resolve()
    resolved_target = target_path.resolve()
    if resolved_target == resolved_root or not resolved_target.is_relative_to(resolved_root):
        raise GitHubSecurityError("Target path escapes the configured ingestion workspace root.")
    return resolved_target


def _build_git_env(token: str | None = None) -> dict[str, str]:
    """Build a sanitized environment for git subprocesses."""
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = "echo"
    if token:
        encoded = base64.b64encode(f"x-access-token:{token}".encode("utf-8")).decode("ascii")
        env["GIT_CONFIG_COUNT"] = "1"
        env["GIT_CONFIG_KEY_0"] = "http.https://github.com/.extraheader"
        env["GIT_CONFIG_VALUE_0"] = f"AUTHORIZATION: basic {encoded}"
    return env


def _run_git_command(
    args: list[str],
    cwd: Path | None = None,
    token: str | None = None,
    timeout_seconds: int = 60,
) -> subprocess.CompletedProcess[str]:
    """Execute a git CLI command safely without shell=True."""
    cmd = ["git", *args]
    try:
        return subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            env=_build_git_env(token),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            shell=False,
            check=True,
        )
    except subprocess.TimeoutExpired as exc:
        raise GitHubIngestionError("Git operation timed out.") from exc
    except subprocess.CalledProcessError as exc:
        stderr = sanitize_message(exc.stderr or "", token)
        lowered = stderr.lower()
        if "authentication failed" in lowered or "could not read username" in lowered or "403" in lowered:
            raise GitHubAuthenticationError("GitHub authentication failed.") from exc
        if "repository not found" in lowered or "not found" in lowered or "404" in lowered:
            raise GitHubRepositoryNotFoundError("GitHub repository was not found.") from exc
        raise GitHubIngestionError(f"Git command failed: {stderr.strip() or 'unknown error'}") from exc
    except OSError as exc:
        raise GitHubIngestionError("Git CLI is not available in the runtime environment.") from exc


def _directory_size_mb(path: Path) -> float:
    """Compute total directory size in megabytes without following symlinks."""
    total_bytes = 0
    for root, _dirs, files in os.walk(path, followlinks=False):
        for filename in files:
            file_path = Path(root) / filename
            if not file_path.is_symlink():
                total_bytes += file_path.stat().st_size
    return total_bytes / (1024 * 1024)


def _handle_remove_readonly(func: Any, path: str, _exc_info: Any) -> None:
    """Ensure read-only files (e.g. inside .git on Windows) can be removed."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def cleanup_repository_workspace(
    workspace_path: Path,
    workspace_root: Path | None = None,
) -> None:
    """Safely delete a temporary workspace directory inside workspace_root."""
    root = get_workspace_root(workspace_root)
    resolved_target = _ensure_within_workspace(workspace_path, root)
    if resolved_target.exists():
        shutil.rmtree(resolved_target, onerror=_handle_remove_readonly)


def clone_repository(
    repository_url: str,
    workspace_root: Path | None = None,
    branch: str | None = None,
    token: str | None = None,
    timeout_seconds: int | None = None,
) -> Path:
    """Securely clone a validated GitHub repository into a unique temporary workspace."""
    parsed = validate_github_url(repository_url)
    settings = get_settings()
    resolved_root = get_workspace_root(workspace_root)
    effective_token = token if token is not None else (settings.GITHUB_TOKEN or None)
    effective_timeout = timeout_seconds or settings.GIT_CLONE_TIMEOUT_SECONDS

    workspace_dir = Path(tempfile.mkdtemp(prefix="repo_", dir=resolved_root))
    _ensure_within_workspace(workspace_dir, resolved_root)
    clone_target = workspace_dir / parsed.repo
    _ensure_within_workspace(clone_target, resolved_root)

    args = [
        "clone",
        "--depth",
        "1",
        "--single-branch",
        "-c",
        f"core.hooksPath={os.devnull}",
        "-c",
        "protocol.file.allow=never",
    ]
    if branch:
        args.extend(["--branch", branch])
    args.extend([parsed.normalized_url, str(clone_target)])

    try:
        _run_git_command(args, token=effective_token, timeout_seconds=effective_timeout)
        if _directory_size_mb(clone_target) > settings.MAX_CLONE_SIZE_MB:
            raise GitHubIngestionError(
                f"Cloned repository exceeds maximum allowed size of {settings.MAX_CLONE_SIZE_MB} MB."
            )
        return clone_target
    except Exception:
        cleanup_repository_workspace(workspace_dir, resolved_root)
        raise


def get_default_branch(repo_path: Path) -> str:
    """Detect the active/default branch of a cloned repository."""
    try:
        proc = _run_git_command(["symbolic-ref", "--short", "HEAD"], cwd=repo_path)
        branch = proc.stdout.strip()
        if branch:
            return branch
    except GitHubIngestionError:
        pass

    proc = _run_git_command(["rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_path)
    return proc.stdout.strip() or "main"


def get_latest_commit(repo_path: Path) -> dict[str, str]:
    """Retrieve metadata for the latest commit on HEAD."""
    proc = _run_git_command(
        ["log", "-1", "--format=%H%n%s%n%cI%n%an"],
        cwd=repo_path,
    )
    lines = proc.stdout.splitlines()
    return {
        "sha": lines[0] if len(lines) > 0 else "",
        "message": lines[1] if len(lines) > 1 else "",
        "timestamp": lines[2] if len(lines) > 2 else "",
        "author": lines[3] if len(lines) > 3 else "",
    }


def get_commit_history(repo_path: Path, limit: int = 10) -> list[dict[str, str]]:
    """Retrieve recent commit history entries up to limit."""
    safe_limit = max(1, min(limit, 100))
    proc = _run_git_command(
        ["log", f"-n{safe_limit}", "--format=%H%x1f%s%x1f%cI%x1f%an%x1e"],
        cwd=repo_path,
    )
    commits: list[dict[str, str]] = []
    for record in proc.stdout.split("\x1e"):
        cleaned = record.strip()
        if not cleaned:
            continue
        parts = cleaned.split("\x1f")
        commits.append(
            {
                "sha": parts[0] if len(parts) > 0 else "",
                "message": parts[1] if len(parts) > 1 else "",
                "timestamp": parts[2] if len(parts) > 2 else "",
                "author": parts[3] if len(parts) > 3 else "",
            }
        )
    return commits


def _is_binary_file(file_path: Path) -> bool:
    """Detect binary files by extension or null-byte presence."""
    if file_path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    try:
        with file_path.open("rb") as handle:
            chunk = handle.read(8192)
        return b"\x00" in chunk
    except OSError:
        return True


def _detect_language(file_path: Path) -> str | None:
    """Map file extension to a programming language name."""
    return EXTENSION_LANGUAGE_MAP.get(file_path.suffix.lower())


def get_repository_files(
    repo_path: Path,
    max_files: int | None = None,
    max_file_size_bytes: int | None = None,
) -> list[dict[str, Any]]:
    """Recursively discover non-binary, non-ignored files inside repo_path."""
    settings = get_settings()
    file_limit = max_files if max_files is not None else settings.MAX_REPO_FILES
    size_limit = (
        max_file_size_bytes if max_file_size_bytes is not None else settings.MAX_FILE_SIZE_BYTES
    )

    resolved_repo = repo_path.resolve()
    discovered: list[dict[str, Any]] = []

    # Use git ls-files to respect .gitignore while still enforcing directory/binary/size filters.
    candidate_rel_paths: list[str]
    try:
        proc = _run_git_command(
            ["ls-files", "--cached", "--others", "--exclude-standard"],
            cwd=resolved_repo,
        )
        candidate_rel_paths = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    except GitHubIngestionError:
        candidate_rel_paths = []
        for root, dirs, files in os.walk(resolved_repo, followlinks=False):
            dirs[:] = [d for d in dirs if d not in IGNORED_DIRECTORIES]
            for name in files:
                rel = (Path(root) / name).relative_to(resolved_repo).as_posix()
                candidate_rel_paths.append(rel)

    for rel_path in sorted(candidate_rel_paths):
        if len(discovered) >= file_limit:
            break

        parts = Path(rel_path).parts
        if any(part in IGNORED_DIRECTORIES for part in parts):
            continue

        full_path = (resolved_repo / rel_path).resolve()
        if not full_path.is_relative_to(resolved_repo) or full_path.is_symlink():
            continue
        if not full_path.is_file():
            continue

        try:
            size_bytes = full_path.stat().st_size
        except OSError:
            continue

        if size_bytes > size_limit:
            continue
        if _is_binary_file(full_path):
            continue

        discovered.append(
            {
                "relative_path": Path(rel_path).as_posix(),
                "extension": full_path.suffix.lower(),
                "language": _detect_language(full_path),
                "size_bytes": size_bytes,
            }
        )

    return discovered


def get_repository_metadata(repo_path: Path, remote_url: str) -> dict[str, Any]:
    """Extract structured metadata for a cloned GitHub repository."""
    parsed = validate_github_url(remote_url)
    default_branch = get_default_branch(repo_path)
    latest_commit = get_latest_commit(repo_path)

    branch_proc = _run_git_command(["branch", "-a"], cwd=repo_path)
    branches = [
        line.strip()
        for line in branch_proc.stdout.splitlines()
        if line.strip() and "->" not in line
    ]
    files = get_repository_files(repo_path)

    return {
        "repository_name": parsed.repo,
        "owner": parsed.owner,
        "remote_url": parsed.normalized_url,
        "default_branch": default_branch,
        "commit_sha": latest_commit["sha"],
        "latest_commit_message": latest_commit["message"],
        "latest_commit_timestamp": latest_commit["timestamp"],
        "commit_author": latest_commit["author"],
        "branch_count": len(branches),
        "file_count": len(files),
    }
