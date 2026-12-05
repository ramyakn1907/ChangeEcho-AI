"""Tests for resolving comparison history in shallow GitHub clones (diff_service + API)."""

from __future__ import annotations

import subprocess
import tempfile
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.models import Analysis
from app.db.session import Base, get_db
from app.main import app
from app.services import diff_service
from app.services.diff_service import (
    CommitNotFoundError,
    GitHistoryFetchError,
    GitHistoryUnavailableError,
    InvalidCommitReferenceError,
    analyze_git_repository_changes,
)
from app.services.github_service import GitHubIngestionError

FAKE_TOKEN = "ghp_FAKEtoken1234567890abcdefSECRET"


# --------------------------------------------------------------------------- helpers


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)
    return proc.stdout.strip()


def _create_repo(repo_dir: Path, versions: list[str]) -> list[str]:
    """Create a repo with one commit per entry in versions (content of app.py); return SHAs."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    _git(repo_dir, "init", "-b", "main")
    _git(repo_dir, "config", "user.email", "test@example.com")
    _git(repo_dir, "config", "user.name", "Test User")
    shas: list[str] = []
    for idx, body in enumerate(versions):
        (repo_dir / "app.py").write_text(body, encoding="utf-8")
        _git(repo_dir, "add", "app.py")
        _git(repo_dir, "commit", "-m", f"commit {idx}")
        shas.append(_git(repo_dir, "rev-parse", "HEAD"))
    return shas


THREE_VERSIONS = [
    "def greet():\n    return 'hello'\n",
    "def greet():\n    return 'hello world'\n",
    "def greet(name):\n    return f'hello {name}'\n",
]


def _shallow_clone(origin_dir: Path, dest: Path) -> Path:
    """Mirror the ingestion clone (--depth 1 --single-branch) from a local origin."""
    subprocess.run(
        ["git", "clone", "--depth", "1", "--single-branch", origin_dir.as_uri(), str(dest)],
        check=True,
        capture_output=True,
        text=True,
    )
    assert _git(dest, "rev-parse", "--is-shallow-repository") == "true"
    assert _git(dest, "rev-list", "--count", "HEAD") == "1"
    return dest


@pytest.fixture()
def allow_local_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests use a local file:// origin; production requires a validated GitHub HTTPS origin."""
    monkeypatch.setattr(diff_service, "validate_github_url", lambda _url: None)


@pytest.fixture()
def git_calls(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Record every git invocation made by diff_service while delegating to the real runner."""
    calls: list[list[str]] = []
    real = diff_service._run_git_command

    def spy(args: list[str], *a: Any, **kw: Any):  # type: ignore[no-untyped-def]
        calls.append(list(args))
        return real(args, *a, **kw)

    monkeypatch.setattr(diff_service, "_run_git_command", spy)
    return calls


def _fetch_calls(calls: list[list[str]]) -> list[list[str]]:
    return [c for c in calls if c and c[0] == "fetch"]


# --------------------------------------------------------------------------- service tests


def test_normal_repository_with_complete_history_does_not_fetch(
    tmp_path: Path, git_calls: list[list[str]]
) -> None:
    shas = _create_repo(tmp_path / "full", THREE_VERSIONS)

    diffs, stats, warnings, base, target = analyze_git_repository_changes(tmp_path / "full")

    assert (base, target) == (shas[1], shas[2])
    assert [d.file_path for d in diffs] == ["app.py"]
    assert stats["modified_files"] == 1
    assert warnings == []
    assert _fetch_calls(git_calls) == []


def test_shallow_repository_with_only_head_deepens_and_compares(
    tmp_path: Path, allow_local_origin: None, git_calls: list[list[str]]
) -> None:
    shas = _create_repo(tmp_path / "origin", THREE_VERSIONS)
    shallow = _shallow_clone(tmp_path / "origin", tmp_path / "ws" / "repo")
    marker = shallow / "untracked_marker.txt"
    marker.write_text("workspace must be preserved", encoding="utf-8")

    diffs, stats, _, base, target = analyze_git_repository_changes(shallow)

    assert (base, target) == (shas[1], shas[2])
    assert [d.file_path for d in diffs] == ["app.py"]
    assert "hello {name}" in (diffs[0].new_content or "")
    assert "hello world" in (diffs[0].old_content or "")
    assert stats["modified_files"] == 1
    # Only the single generation needed was fetched; the clone was extended in place.
    fetches = _fetch_calls(git_calls)
    assert len(fetches) == 1 and "--deepen=1" in fetches[0]
    assert marker.exists()
    assert _git(shallow, "rev-list", "--count", "HEAD") == "2"


def test_shallow_repository_explicit_base_sha_is_fetched(
    tmp_path: Path, allow_local_origin: None, git_calls: list[list[str]]
) -> None:
    shas = _create_repo(tmp_path / "origin", THREE_VERSIONS)
    shallow = _shallow_clone(tmp_path / "origin", tmp_path / "ws" / "repo")

    _, stats, _, base, target = analyze_git_repository_changes(
        shallow, base_commit=shas[0], target_commit=shas[2]
    )

    assert (base, target) == (shas[0], shas[2])
    assert stats["modified_files"] == 1
    assert _fetch_calls(git_calls), "expected history to be fetched for the explicit base SHA"


def test_unavailable_base_commit_in_full_repository(tmp_path: Path) -> None:
    _create_repo(tmp_path / "full", THREE_VERSIONS)
    with pytest.raises(CommitNotFoundError, match="does not exist"):
        analyze_git_repository_changes(tmp_path / "full", base_commit="deadbeef" * 5)


def test_unavailable_base_commit_in_shallow_repository_after_fetch(
    tmp_path: Path, allow_local_origin: None, git_calls: list[list[str]]
) -> None:
    _create_repo(tmp_path / "origin", THREE_VERSIONS)
    shallow = _shallow_clone(tmp_path / "origin", tmp_path / "ws" / "repo")

    with pytest.raises(CommitNotFoundError, match="does not exist"):
        analyze_git_repository_changes(shallow, base_commit="deadbeef" * 5)

    # History was fully fetched before concluding the commit genuinely does not exist.
    assert any("--unshallow" in c for c in _fetch_calls(git_calls))
    assert _git(shallow, "rev-parse", "--is-shallow-repository") == "false"


def test_unavailable_target_commit_in_shallow_repository(
    tmp_path: Path, allow_local_origin: None, git_calls: list[list[str]]
) -> None:
    _create_repo(tmp_path / "origin", THREE_VERSIONS)
    shallow = _shallow_clone(tmp_path / "origin", tmp_path / "ws" / "repo")

    with pytest.raises(CommitNotFoundError, match="target commit .* does not exist"):
        analyze_git_repository_changes(shallow, target_commit="abcdef12" * 5)
    assert _fetch_calls(git_calls), "history must be fetched before declaring the target missing"
    # No diff was attempted.
    assert not any(c and c[0] == "diff" for c in git_calls)


def test_initial_commit_has_no_default_base(tmp_path: Path) -> None:
    _create_repo(tmp_path / "single", THREE_VERSIONS[:1])
    with pytest.raises(GitHistoryUnavailableError, match="no parent commit.*explicit base"):
        analyze_git_repository_changes(tmp_path / "single")


@pytest.mark.parametrize("bad_ref", ["--output=pwned.txt", "-p", "HEAD..main", "a b", "HEAD:app.py", ""])
def test_unsafe_commit_refs_are_rejected_before_git_runs(
    tmp_path: Path, bad_ref: str, git_calls: list[list[str]]
) -> None:
    _create_repo(tmp_path / "full", THREE_VERSIONS)
    with pytest.raises(InvalidCommitReferenceError):
        analyze_git_repository_changes(tmp_path / "full", base_commit=bad_ref)
    assert git_calls == []
    assert not (tmp_path / "full" / "pwned.txt").exists()


def test_git_fetch_failure_raises_actionable_error_without_token(
    tmp_path: Path, allow_local_origin: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _create_repo(tmp_path / "origin", THREE_VERSIONS)
    shallow = _shallow_clone(tmp_path / "origin", tmp_path / "ws" / "repo")

    settings_with_token = get_settings().model_copy(update={"GITHUB_TOKEN": FAKE_TOKEN})
    monkeypatch.setattr(diff_service, "get_settings", lambda: settings_with_token)

    real = diff_service._run_git_command
    seen_tokens: list[str | None] = []

    def failing_fetch(args: list[str], *a: Any, **kw: Any):  # type: ignore[no-untyped-def]
        if args and args[0] == "fetch":
            seen_tokens.append(kw.get("token"))
            # Simulate a git error whose raw text includes the credential.
            raise GitHubIngestionError(f"Git command failed: fatal: unable to access {FAKE_TOKEN}")
        return real(args, *a, **kw)

    monkeypatch.setattr(diff_service, "_run_git_command", failing_fetch)

    with pytest.raises(GitHistoryFetchError) as excinfo:
        analyze_git_repository_changes(shallow)

    message = str(excinfo.value)
    assert "Unable to fetch the Git history" in message
    assert FAKE_TOKEN not in message
    assert "[REDACTED]" in message
    assert seen_tokens and all(t == FAKE_TOKEN for t in seen_tokens)


def test_real_git_fetch_failure_when_remote_unreachable(
    tmp_path: Path, allow_local_origin: None
) -> None:
    _create_repo(tmp_path / "origin", THREE_VERSIONS)
    shallow = _shallow_clone(tmp_path / "origin", tmp_path / "ws" / "repo")
    _git(shallow, "remote", "set-url", "origin", (tmp_path / "missing_origin").as_uri())

    with pytest.raises(GitHistoryFetchError, match="Unable to fetch the Git history"):
        analyze_git_repository_changes(shallow)


def test_shallow_fetch_refused_for_non_github_origin(tmp_path: Path, git_calls: list[list[str]]) -> None:
    _create_repo(tmp_path / "origin", THREE_VERSIONS)
    shallow = _shallow_clone(tmp_path / "origin", tmp_path / "ws" / "repo")

    with pytest.raises(GitHistoryUnavailableError, match="not a valid GitHub HTTPS"):
        analyze_git_repository_changes(shallow)
    assert _fetch_calls(git_calls) == []


# --------------------------------------------------------------------------- API tests


@pytest.fixture()
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[tuple[TestClient, sessionmaker], None, None]:
    get_settings.cache_clear()
    engine = create_engine(f"sqlite:///{tmp_path / 'api.db'}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr("app.api.v1.analyses.cleanup_repository_workspace", lambda *_a, **_k: None)
    try:
        with TestClient(app) as test_client:
            yield test_client, TestingSession
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _install_shallow_clone(monkeypatch: pytest.MonkeyPatch, origin: Path, ws_root: Path) -> None:
    ws_root.mkdir(parents=True, exist_ok=True)

    def fake_clone(**_kwargs: Any) -> Path:
        return _shallow_clone(origin, Path(tempfile.mkdtemp(dir=ws_root)) / "repo")

    monkeypatch.setattr("app.api.v1.analyses.clone_repository", fake_clone)


def _create_github_repo(client: TestClient) -> int:
    resp = client.post(
        "/api/v1/repositories/",
        json={
            "name": "shallow-repo",
            "source_type": "github",
            "repository_url": "https://github.com/octocat/shallow-repo",
        },
    )
    assert resp.status_code in (200, 201), resp.text
    return int(resp.json()["id"])


def _analysis_count(session_factory: sessionmaker) -> int:
    with session_factory() as db:
        return int(db.execute(select(func.count()).select_from(Analysis)).scalar_one())


def test_api_shallow_clone_analysis_succeeds(
    api: tuple[TestClient, sessionmaker],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    allow_local_origin: None,
) -> None:
    client, sessions = api
    shas = _create_repo(tmp_path / "origin", THREE_VERSIONS)
    _install_shallow_clone(monkeypatch, tmp_path / "origin", tmp_path / "ws")
    repo_id = _create_github_repo(client)

    resp = client.post(f"/api/v1/repositories/{repo_id}/analyze-changes", json={})

    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["base_commit"] == shas[1]
    assert body["target_commit"] == shas[2]
    assert body["statistics"]["modified_files"] == 1
    assert _analysis_count(sessions) == 1


def test_api_invalid_comparison_creates_no_analysis_record(
    api: tuple[TestClient, sessionmaker],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    allow_local_origin: None,
) -> None:
    client, sessions = api
    _create_repo(tmp_path / "origin", THREE_VERSIONS)
    _install_shallow_clone(monkeypatch, tmp_path / "origin", tmp_path / "ws")
    repo_id = _create_github_repo(client)

    missing = client.post(
        f"/api/v1/repositories/{repo_id}/analyze-changes",
        json={"base_commit": "0" * 40},
    )
    assert missing.status_code == 422
    assert "does not exist" in missing.json()["detail"]

    unsafe = client.post(
        f"/api/v1/repositories/{repo_id}/analyze-changes",
        json={"base_commit": "--output=x"},
    )
    assert unsafe.status_code == 422
    assert "Invalid base commit reference" in unsafe.json()["detail"]

    assert _analysis_count(sessions) == 0


def test_api_fetch_failure_returns_reason_and_creates_no_record(
    api: tuple[TestClient, sessionmaker],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    allow_local_origin: None,
) -> None:
    client, sessions = api
    _create_repo(tmp_path / "origin", THREE_VERSIONS)
    ws_root = tmp_path / "ws"
    ws_root.mkdir()

    def clone_then_lose_remote(**_kwargs: Any) -> Path:
        dest = _shallow_clone(tmp_path / "origin", Path(tempfile.mkdtemp(dir=ws_root)) / "repo")
        _git(dest, "remote", "set-url", "origin", (tmp_path / "gone").as_uri())
        return dest

    monkeypatch.setattr("app.api.v1.analyses.clone_repository", clone_then_lose_remote)
    repo_id = _create_github_repo(client)

    resp = client.post(f"/api/v1/repositories/{repo_id}/analyze-changes", json={})

    assert resp.status_code == 502
    assert "Unable to fetch the Git history" in resp.json()["detail"]
    assert _analysis_count(sessions) == 0
