"""Change detection, unified diff generation, and changed-line extraction service."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.db.models import FileChangeType
from app.services.ast_change_service import SymbolChange, detect_python_ast_changes
from app.services.github_service import (
    BINARY_EXTENSIONS,
    GitHubIngestionError,
    _detect_language,
    _directory_size_mb,
    _run_git_command,
    sanitize_message,
    validate_github_url,
)

_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

# Commit refs: SHAs, branch/tag names, and ancestry/reflog syntax. Must start with an
# alphanumeric so a ref can never be interpreted as a git command-line option.
_COMMIT_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/@{}~^-]*$")
_MAX_COMMIT_REF_LENGTH = 255
_FULL_SHA_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_ANCESTRY_RE = re.compile(r"^(?P<anchor>.+?)(?P<suffix>(?:[~^]\d*)+)$")
_ANCESTRY_STEP_RE = re.compile(r"([~^])(\d*)")
_MAX_DEEPEN_DEPTH = 1000


class DiffAnalysisError(Exception):
    """Base error for diff analysis failures."""


class GitHistoryUnavailableError(DiffAnalysisError):
    """Raised when required Git commits are missing (e.g., shallow clone)."""


class GitHistoryFetchError(GitHistoryUnavailableError):
    """Raised when fetching missing history from the remote fails (network, auth, size)."""


class CommitNotFoundError(GitHistoryUnavailableError):
    """Raised when a commit definitively does not exist, even after fetching full history."""


class InvalidCommitReferenceError(GitHistoryUnavailableError):
    """Raised when a supplied commit ref is syntactically unsafe or invalid."""


class BaselineSnapshotMissingError(DiffAnalysisError):
    """Raised when a ZIP repository has no baseline snapshot to compare against."""


@dataclass
class FileDiffResult:
    """Structured diff and AST result for a single repository file."""

    file_path: str
    previous_file_path: str | None
    change_type: FileChangeType
    language: str | None
    old_content: str | None
    new_content: str | None
    unified_diff: str
    changed_lines: dict[str, Any]
    symbol_changes: list[SymbolChange] = field(default_factory=list)
    warnings: list[dict[str, str]] = field(default_factory=list)


def _normalize_newlines(text: str) -> str:
    """Normalize CRLF/CR line endings to LF for consistent diffing."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _is_binary_payload(file_path: str, raw: bytes | str | None) -> bool:
    """Detect binary files by extension or null bytes."""
    if Path(file_path).suffix.lower() in BINARY_EXTENSIONS:
        return True
    if isinstance(raw, bytes) and b"\x00" in raw[:8192]:
        return True
    return False


def _decode_text_content(
    file_path: str,
    raw: bytes | str | None,
    max_file_size_bytes: int,
) -> tuple[str | None, str | None]:
    """Safely decode raw bytes/str into normalized UTF-8 text or return a warning reason."""
    if raw is None:
        return None, None

    if _is_binary_payload(file_path, raw):
        return None, "Binary file skipped for text diff."

    if isinstance(raw, bytes):
        if len(raw) > max_file_size_bytes:
            return None, f"File exceeds maximum diff size limit ({max_file_size_bytes} bytes)."
        try:
            decoded = raw.decode("utf-8")
        except UnicodeDecodeError:
            return None, "UTF-8 decoding failed; file skipped."
        return _normalize_newlines(decoded), None

    encoded_size = len(raw.encode("utf-8", errors="replace"))
    if encoded_size > max_file_size_bytes:
        return None, f"File exceeds maximum diff size limit ({max_file_size_bytes} bytes)."
    return _normalize_newlines(raw), None


def classify_file_change(
    old_content: str | None,
    new_content: str | None,
    is_renamed: bool = False,
) -> FileChangeType:
    """Classify a file change into added, modified, deleted, renamed, or unchanged."""
    if is_renamed:
        return FileChangeType.RENAMED
    if old_content is None and new_content is not None:
        return FileChangeType.ADDED
    if old_content is not None and new_content is None:
        return FileChangeType.DELETED
    if old_content == new_content:
        return FileChangeType.UNCHANGED
    return FileChangeType.MODIFIED


def detect_renamed_files(
    deleted_contents: dict[str, str],
    added_contents: dict[str, str],
    similarity_threshold: float = 0.75,
) -> tuple[list[tuple[str, str]], set[str], set[str]]:
    """Match deleted and added files with high content similarity as renames."""
    renames: list[tuple[str, str]] = []
    matched_old: set[str] = set()
    matched_new: set[str] = set()

    for old_path in sorted(deleted_contents.keys()):
        old_text = deleted_contents[old_path]
        best_new: str | None = None
        best_ratio = 0.0
        for new_path in sorted(added_contents.keys()):
            if new_path in matched_new:
                continue
            new_text = added_contents[new_path]
            if not old_text and not new_text:
                ratio = 1.0 if Path(old_path).name == Path(new_path).name else 0.0
            else:
                ratio = difflib.SequenceMatcher(None, old_text, new_text).ratio()
            if ratio >= similarity_threshold and ratio > best_ratio:
                best_ratio = ratio
                best_new = new_path
        if best_new is not None:
            renames.append((old_path, best_new))
            matched_old.add(old_path)
            matched_new.add(best_new)

    return renames, matched_old, matched_new


def generate_unified_diff(
    file_path: str,
    old_content: str | None,
    new_content: str | None,
    previous_file_path: str | None = None,
    context_lines: int = 3,
) -> str:
    """Generate a standard unified diff string between old and new file contents."""
    old_lines = (old_content or "").splitlines(keepends=True)
    new_lines = (new_content or "").splitlines(keepends=True)

    from_file = f"a/{previous_file_path or file_path}" if old_content is not None else "/dev/null"
    to_file = f"b/{file_path}" if new_content is not None else "/dev/null"

    diff_lines = list(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=from_file,
            tofile=to_file,
            n=context_lines,
        )
    )
    return "".join(diff_lines)


def _collapse_line_ranges(lines: list[int]) -> list[dict[str, int]]:
    """Collapse sorted 1-based line numbers into contiguous {start, end} ranges."""
    if not lines:
        return []
    sorted_lines = sorted(set(lines))
    ranges: list[dict[str, int]] = []
    start = prev = sorted_lines[0]
    for num in sorted_lines[1:]:
        if num == prev + 1:
            prev = num
        else:
            ranges.append({"start": start, "end": prev})
            start = prev = num
    ranges.append({"start": start, "end": prev})
    return ranges


def extract_changed_lines(unified_diff: str) -> dict[str, Any]:
    """Extract added/deleted line numbers, modified ranges, and context ranges from a unified diff."""
    added_lines: list[int] = []
    deleted_lines: list[int] = []
    context_lines: list[int] = []

    old_line = 0
    new_line = 0

    for line in unified_diff.splitlines():
        if line.startswith("--- ") or line.startswith("+++ "):
            continue
        hunk_match = _HUNK_HEADER_RE.match(line)
        if hunk_match:
            old_line = int(hunk_match.group(1))
            new_line = int(hunk_match.group(3))
            continue
        if line.startswith("+"):
            added_lines.append(new_line)
            new_line += 1
        elif line.startswith("-"):
            deleted_lines.append(old_line)
            old_line += 1
        elif line.startswith(" "):
            context_lines.append(new_line)
            old_line += 1
            new_line += 1

    return {
        "added_lines": added_lines,
        "deleted_lines": deleted_lines,
        "modified_line_ranges": _collapse_line_ranges(added_lines),
        "context_ranges": _collapse_line_ranges(context_lines),
        "total_additions": len(added_lines),
        "total_deletions": len(deleted_lines),
    }


def calculate_change_statistics(file_changes: list[FileDiffResult]) -> dict[str, Any]:
    """Compute aggregate file, line, and symbol change counts."""
    counts = {
        FileChangeType.ADDED.value: 0,
        FileChangeType.MODIFIED.value: 0,
        FileChangeType.DELETED.value: 0,
        FileChangeType.RENAMED.value: 0,
        FileChangeType.UNCHANGED.value: 0,
    }
    total_additions = 0
    total_deletions = 0
    total_symbol_changes = 0
    languages: set[str] = set()

    for fc in file_changes:
        counts[fc.change_type.value] = counts.get(fc.change_type.value, 0) + 1
        total_additions += int(fc.changed_lines.get("total_additions", 0))
        total_deletions += int(fc.changed_lines.get("total_deletions", 0))
        total_symbol_changes += len(fc.symbol_changes)
        if fc.language:
            languages.add(fc.language)

    return {
        "total_files": len(file_changes),
        "added_files": counts[FileChangeType.ADDED.value],
        "modified_files": counts[FileChangeType.MODIFIED.value],
        "deleted_files": counts[FileChangeType.DELETED.value],
        "renamed_files": counts[FileChangeType.RENAMED.value],
        "unchanged_files": counts[FileChangeType.UNCHANGED.value],
        "total_additions": total_additions,
        "total_deletions": total_deletions,
        "total_symbol_changes": total_symbol_changes,
        "languages": sorted(languages),
    }


def _analyze_single_file(
    file_path: str,
    previous_file_path: str | None,
    old_text: str | None,
    new_text: str | None,
    change_type: FileChangeType,
    extra_warnings: list[dict[str, str]] | None = None,
) -> FileDiffResult:
    """Build unified diff, changed-line extraction, and AST symbol changes for one file."""
    language = _detect_language(Path(file_path))
    warnings = list(extra_warnings or [])

    if change_type == FileChangeType.UNCHANGED or warnings:
        unified = ""
        changed_lines = extract_changed_lines("")
        symbol_changes: list[SymbolChange] = []
    else:
        unified = generate_unified_diff(
            file_path=file_path,
            old_content=old_text,
            new_content=new_text,
            previous_file_path=previous_file_path,
        )
        changed_lines = extract_changed_lines(unified)
        ast_result = detect_python_ast_changes(old_text, new_text, language=language)
        symbol_changes = ast_result.symbol_changes
        for warn in ast_result.warnings:
            warnings.append({"file_path": file_path, "message": warn})

    return FileDiffResult(
        file_path=file_path,
        previous_file_path=previous_file_path,
        change_type=change_type,
        language=language,
        old_content=old_text,
        new_content=new_text,
        unified_diff=unified,
        changed_lines=changed_lines,
        symbol_changes=symbol_changes,
        warnings=warnings,
    )


def detect_file_changes(
    old_snapshot: dict[str, bytes | str | None],
    new_snapshot: dict[str, bytes | str | None],
    max_file_size_bytes: int | None = None,
    include_unchanged: bool = False,
) -> tuple[list[FileDiffResult], list[dict[str, str]]]:
    """Compare two path->content snapshots and detect added, modified, deleted, renamed, and unchanged files."""
    settings = get_settings()
    size_limit = (
        max_file_size_bytes
        if max_file_size_bytes is not None
        else settings.MAX_DIFF_FILE_SIZE_BYTES
    )

    all_paths = sorted(set(old_snapshot.keys()) | set(new_snapshot.keys()))
    decoded_old: dict[str, str] = {}
    decoded_new: dict[str, str] = {}
    file_warnings: dict[str, list[dict[str, str]]] = {}

    for path in all_paths:
        if path in old_snapshot:
            text, warn = _decode_text_content(path, old_snapshot[path], size_limit)
            if warn:
                file_warnings.setdefault(path, []).append({"file_path": path, "message": warn})
            elif text is not None:
                decoded_old[path] = text
        if path in new_snapshot:
            text, warn = _decode_text_content(path, new_snapshot[path], size_limit)
            if warn:
                file_warnings.setdefault(path, []).append({"file_path": path, "message": warn})
            elif text is not None:
                decoded_new[path] = text

    only_old = {
        p: decoded_old[p]
        for p in old_snapshot
        if p not in new_snapshot and p in decoded_old
    }
    only_new = {
        p: decoded_new[p]
        for p in new_snapshot
        if p not in old_snapshot and p in decoded_new
    }
    renames, matched_old, matched_new = detect_renamed_files(only_old, only_new)

    results: list[FileDiffResult] = []
    all_warnings: list[dict[str, str]] = []

    for old_path, new_path in renames:
        res = _analyze_single_file(
            file_path=new_path,
            previous_file_path=old_path,
            old_text=decoded_old[old_path],
            new_text=decoded_new[new_path],
            change_type=FileChangeType.RENAMED,
        )
        results.append(res)
        all_warnings.extend(res.warnings)

    for path in all_paths:
        if path in matched_old or path in matched_new:
            continue

        warns = file_warnings.get(path, [])
        in_old = path in old_snapshot
        in_new = path in new_snapshot

        if warns:
            ctype = (
                FileChangeType.ADDED
                if not in_old
                else FileChangeType.DELETED
                if not in_new
                else FileChangeType.MODIFIED
            )
            res = _analyze_single_file(
                file_path=path,
                previous_file_path=None,
                old_text=None,
                new_text=None,
                change_type=ctype,
                extra_warnings=warns,
            )
            results.append(res)
            all_warnings.extend(res.warnings)
            continue

        old_text = decoded_old.get(path)
        new_text = decoded_new.get(path)
        ctype = classify_file_change(old_text, new_text)

        if ctype == FileChangeType.UNCHANGED and not include_unchanged:
            continue

        res = _analyze_single_file(
            file_path=path,
            previous_file_path=None,
            old_text=old_text,
            new_text=new_text,
            change_type=ctype,
        )
        results.append(res)
        all_warnings.extend(res.warnings)

    return results, all_warnings


def _git_commit_exists(repo_path: Path, commit_ref: str) -> bool:
    """Return True if commit_ref resolves to a commit object in repo_path."""
    try:
        _run_git_command(["cat-file", "-e", f"{commit_ref}^{{commit}}"], cwd=repo_path)
        return True
    except GitHubIngestionError:
        return False


def _git_read_blob(repo_path: Path, commit_ref: str, rel_path: str) -> bytes | None:
    """Read raw file bytes at commit_ref:rel_path from Git."""
    try:
        proc = _run_git_command(["show", f"{commit_ref}:{rel_path}"], cwd=repo_path)
        return proc.stdout.encode("utf-8", errors="surrogateescape")
    except GitHubIngestionError:
        return None


def _is_shallow_repository(repo_path: Path) -> bool:
    """Return True if repo_path is a shallow Git clone."""
    try:
        proc = _run_git_command(["rev-parse", "--is-shallow-repository"], cwd=repo_path)
        return proc.stdout.strip().lower() == "true"
    except GitHubIngestionError:
        return False


def _validate_commit_ref(ref: str | None, label: str) -> str:
    """Validate a user-supplied commit ref so it can never be parsed as a git option or range."""
    cleaned = (ref or "").strip()
    if (
        not cleaned
        or len(cleaned) > _MAX_COMMIT_REF_LENGTH
        or not _COMMIT_REF_RE.match(cleaned)
        or ".." in cleaned
    ):
        raise InvalidCommitReferenceError(
            f"Invalid {label} commit reference '{cleaned[:80]}'. Provide a commit SHA, branch, "
            "tag, or ancestry expression such as HEAD~1."
        )
    return cleaned


def _ancestry_depth(ref: str) -> int | None:
    """Return how many generations a ref like '<x>~2' or '<x>^' walks back, or None if not ancestry."""
    match = _ANCESTRY_RE.match(ref)
    if not match:
        return None
    depth = 0
    for operator, digits in _ANCESTRY_STEP_RE.findall(match.group("suffix")):
        if operator == "~":
            depth += int(digits) if digits else 1
        else:
            # '^N' selects the Nth parent: one generation back ('^0' is the commit itself).
            depth += 0 if digits == "0" else 1
    return depth


def _validated_origin_remote(repo_path: Path) -> str:
    """Return the fetch remote name after verifying it points at a valid GitHub HTTPS URL.

    History is only ever fetched from the repository's own validated GitHub origin, so the
    credential header (scoped to https://github.com/) is never sent to any other host.
    """
    try:
        url = _run_git_command(["remote", "get-url", "origin"], cwd=repo_path).stdout.strip()
        validate_github_url(url)
    except GitHubIngestionError as exc:
        raise GitHistoryUnavailableError(
            "Additional Git history cannot be fetched: the repository's origin remote is not a "
            "valid GitHub HTTPS repository URL."
        ) from exc
    return "origin"


def _fetch_history(repo_path: Path, remote: str, fetch_args: list[str], ref: str, label: str) -> None:
    """Fetch extra history into an existing clone; failures surface as GitHistoryFetchError."""
    settings = get_settings()
    token = settings.GITHUB_TOKEN or None
    try:
        _run_git_command(
            ["fetch", "--no-tags", "--no-recurse-submodules", *fetch_args, remote],
            cwd=repo_path,
            token=token,
            timeout_seconds=settings.GIT_CLONE_TIMEOUT_SECONDS,
        )
    except GitHubIngestionError as exc:
        reason = sanitize_message(str(exc), token)[:300]
        raise GitHistoryFetchError(
            f"Unable to fetch the Git history needed to resolve the {label} commit '{ref}' "
            f"from GitHub: {reason}"
        ) from exc

    if _directory_size_mb(repo_path) > settings.MAX_CLONE_SIZE_MB:
        raise GitHistoryFetchError(
            f"Fetching the Git history needed for the {label} commit '{ref}' would exceed the "
            f"maximum allowed repository size of {settings.MAX_CLONE_SIZE_MB} MB. "
            "Specify a more recent base commit."
        )


def _fetch_specific_commit(repo_path: Path, remote: str, sha: str) -> None:
    """Best-effort fetch of a single commit by full SHA (works across branches on GitHub)."""
    settings = get_settings()
    token = settings.GITHUB_TOKEN or None
    try:
        _run_git_command(
            ["fetch", "--no-tags", "--no-recurse-submodules", "--depth=1", remote, sha],
            cwd=repo_path,
            token=token,
            timeout_seconds=settings.GIT_CLONE_TIMEOUT_SECONDS,
        )
    except GitHubIngestionError:
        # Fall back to unshallowing, which gives a definitive answer on existence.
        return


def _ensure_commit_available(repo_path: Path, ref: str, label: str) -> None:
    """Make sure ref resolves to a commit, fetching history from GitHub when the clone is shallow.

    Order of attempts (each only when the previous one did not make the commit available):
      1. Already present locally -> nothing to do.
      2. Ancestry refs (e.g. <sha>~1): deepen the shallow clone by exactly the needed depth.
      3. Full commit SHA: fetch just that commit.
      4. Unshallow the existing clone (no delete/re-clone).
    If the commit is still missing, it genuinely does not exist and a clear error is raised.
    """
    if _git_commit_exists(repo_path, ref):
        return

    if _is_shallow_repository(repo_path):
        remote = _validated_origin_remote(repo_path)

        depth = _ancestry_depth(ref)
        if depth is not None and 0 < depth <= _MAX_DEEPEN_DEPTH:
            _fetch_history(repo_path, remote, [f"--deepen={depth}"], ref, label)
            if _git_commit_exists(repo_path, ref):
                return
        elif _FULL_SHA_RE.match(ref.lower()):
            _fetch_specific_commit(repo_path, remote, ref.lower())
            if _git_commit_exists(repo_path, ref):
                return

        if _is_shallow_repository(repo_path):
            _fetch_history(repo_path, remote, ["--unshallow"], ref, label)
            if _git_commit_exists(repo_path, ref):
                return

    raise CommitNotFoundError(
        f"The {label} commit '{ref}' does not exist in the repository's Git history. "
        "Verify the commit SHA or ref name."
    )


def _resolve_commit_sha(repo_path: Path, ref: str) -> str:
    """Resolve an already-validated ref to a full commit SHA."""
    sha = _run_git_command(["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], cwd=repo_path).stdout.strip()
    if not _FULL_SHA_RE.match(sha):
        raise GitHistoryUnavailableError(f"Unable to resolve commit '{ref}' to a commit SHA.")
    return sha


def analyze_git_repository_changes(
    repo_path: Path,
    base_commit: str | None = None,
    target_commit: str = "HEAD",
    max_file_size_bytes: int | None = None,
) -> tuple[list[FileDiffResult], dict[str, Any], list[dict[str, str]], str, str]:
    """Analyze changes between base_commit and target_commit in a local Git repository.

    Shallow clones are transparently extended with only the history required for the
    comparison. Raises GitHistoryUnavailableError (or a subclass) before any diff work if
    either commit cannot be made available.
    """
    target_ref = _validate_commit_ref(target_commit, "target")
    base_ref = _validate_commit_ref(base_commit, "base") if base_commit is not None else None

    _ensure_commit_available(repo_path, target_ref, "target")
    resolved_target = _resolve_commit_sha(repo_path, target_ref)

    if base_ref is None:
        default_base = f"{resolved_target}~1"
        try:
            _ensure_commit_available(repo_path, default_base, "base")
        except CommitNotFoundError as exc:
            raise GitHistoryUnavailableError(
                f"Target commit {resolved_target[:12]} has no parent commit (it is the first "
                "commit in the repository history), so there is no default base to compare "
                "against. Specify an explicit base commit."
            ) from exc
        resolved_base = _resolve_commit_sha(repo_path, default_base)
    else:
        _ensure_commit_available(repo_path, base_ref, "base")
        resolved_base = _resolve_commit_sha(repo_path, base_ref)

    diff_proc = _run_git_command(
        ["diff", "--name-status", "-M", resolved_base, resolved_target],
        cwd=repo_path,
    )

    settings = get_settings()
    size_limit = (
        max_file_size_bytes
        if max_file_size_bytes is not None
        else settings.MAX_DIFF_FILE_SIZE_BYTES
    )

    results: list[FileDiffResult] = []
    all_warnings: list[dict[str, str]] = []

    for line in diff_proc.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        status_code = parts[0]

        if status_code.startswith("R") and len(parts) >= 3:
            old_path, new_path = parts[1], parts[2]
            old_raw = _git_read_blob(repo_path, resolved_base, old_path)
            new_raw = _git_read_blob(repo_path, resolved_target, new_path)
            old_text, old_warn = _decode_text_content(old_path, old_raw, size_limit)
            new_text, new_warn = _decode_text_content(new_path, new_raw, size_limit)
            warns = [
                {"file_path": new_path, "message": w}
                for w in (old_warn, new_warn)
                if w
            ]
            res = _analyze_single_file(
                file_path=new_path,
                previous_file_path=old_path,
                old_text=old_text,
                new_text=new_text,
                change_type=FileChangeType.RENAMED,
                extra_warnings=warns,
            )
        elif status_code == "A" and len(parts) >= 2:
            new_path = parts[1]
            new_raw = _git_read_blob(repo_path, resolved_target, new_path)
            new_text, warn = _decode_text_content(new_path, new_raw, size_limit)
            warns = [{"file_path": new_path, "message": warn}] if warn else []
            res = _analyze_single_file(
                file_path=new_path,
                previous_file_path=None,
                old_text=None,
                new_text=new_text,
                change_type=FileChangeType.ADDED,
                extra_warnings=warns,
            )
        elif status_code == "D" and len(parts) >= 2:
            old_path = parts[1]
            old_raw = _git_read_blob(repo_path, resolved_base, old_path)
            old_text, warn = _decode_text_content(old_path, old_raw, size_limit)
            warns = [{"file_path": old_path, "message": warn}] if warn else []
            res = _analyze_single_file(
                file_path=old_path,
                previous_file_path=None,
                old_text=old_text,
                new_text=None,
                change_type=FileChangeType.DELETED,
                extra_warnings=warns,
            )
        elif len(parts) >= 2:
            mod_path = parts[1]
            old_raw = _git_read_blob(repo_path, resolved_base, mod_path)
            new_raw = _git_read_blob(repo_path, resolved_target, mod_path)
            old_text, old_warn = _decode_text_content(mod_path, old_raw, size_limit)
            new_text, new_warn = _decode_text_content(mod_path, new_raw, size_limit)
            warns = [
                {"file_path": mod_path, "message": w}
                for w in (old_warn, new_warn)
                if w
            ]
            res = _analyze_single_file(
                file_path=mod_path,
                previous_file_path=None,
                old_text=old_text,
                new_text=new_text,
                change_type=FileChangeType.MODIFIED,
                extra_warnings=warns,
            )
        else:
            continue

        results.append(res)
        all_warnings.extend(res.warnings)

    stats = calculate_change_statistics(results)
    return results, stats, all_warnings, resolved_base, resolved_target


def analyze_repository_changes(
    old_snapshot: dict[str, bytes | str | None],
    new_snapshot: dict[str, bytes | str | None],
    max_file_size_bytes: int | None = None,
    include_unchanged: bool = False,
) -> tuple[list[FileDiffResult], dict[str, Any], list[dict[str, str]]]:
    """Analyze changes between two file snapshots and return diffs, stats, and warnings."""
    file_changes, warnings = detect_file_changes(
        old_snapshot=old_snapshot,
        new_snapshot=new_snapshot,
        max_file_size_bytes=max_file_size_bytes,
        include_unchanged=include_unchanged,
    )
    stats = calculate_change_statistics(file_changes)
    return file_changes, stats, warnings
