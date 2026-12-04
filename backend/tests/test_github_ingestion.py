"""Tests for GitHub repository ingestion service and API endpoints."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import IngestionStatus
from app.db.session import Base, get_db
from app.main import app
from app.services import github_service
from app.services.github_service import (
    GitHubAuthenticationError,
    GitHubIngestionError,
    GitHubSecurityError,
    InvalidGitHubURLError,
    _build_git_env,
    cleanup_repository_workspace,
    clone_repository,
    get_commit_history,
    get_default_branch,
    get_latest_commit,
    get_repository_files,
    get_repository_metadata,
    sanitize_message,
    validate_github_url,
)


def _init_sample_git_repo(repo_dir: Path) -> Path:
    """Create a real local Git repository with source, ignored, and binary files."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    (repo_dir / ".gitignore").write_text("ignored_dir/\n*.secret\n", encoding="utf-8")
    (repo_dir / "app").mkdir()
    (repo_dir / "app" / "main.py").write_text("def hello() -> str:\n    return 'world'\n", encoding="utf-8")
    (repo_dir / "README.md").write_text("# Sample Repo\n", encoding="utf-8")
    (repo_dir / "node_modules").mkdir()
    (repo_dir / "node_modules" / "pkg.js").write_text("console.log('ignored');\n", encoding="utf-8")
    (repo_dir / "__pycache__").mkdir()
    (repo_dir / "__pycache__" / "main.cpython-312.pyc").write_bytes(b"\x00\x01\x02\x03")
    (repo_dir / "ignored_dir").mkdir()
    (repo_dir / "ignored_dir" / "temp.py").write_text("x = 1\n", encoding="utf-8")
    (repo_dir / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    (repo_dir / "raw_binary.dat").write_bytes(b"abc\x00def\x00ghi")

    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "ci@example.com"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "CI Bot"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "Initial commit"], cwd=repo_dir, check=True, capture_output=True)
    return repo_dir


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """Provide a TestClient backed by an isolated temporary SQLite database."""
    db_file = tmp_path / "test_ingestion.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_validate_github_url_valid_and_git_suffix() -> None:
    parsed_no_git = validate_github_url("https://github.com/octocat/Hello-World")
    assert parsed_no_git.owner == "octocat"
    assert parsed_no_git.repo == "Hello-World"
    assert parsed_no_git.normalized_url == "https://github.com/octocat/Hello-World.git"

    parsed_with_git = validate_github_url("https://github.com/octocat/Hello-World.git")
    assert parsed_with_git.owner == "octocat"
    assert parsed_with_git.repo == "Hello-World"
    assert parsed_with_git.normalized_url == "https://github.com/octocat/Hello-World.git"


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://gitlab.com/octocat/Hello-World",
        "https://github.com.evil.com/octocat/Hello-World",
        "http://github.com/octocat/Hello-World",
        "ssh://git@github.com/octocat/Hello-World.git",
        "file:///tmp/local-repo",
        "/var/repos/local-repo",
        "https://user:secret@github.com/octocat/Hello-World",
        "https://github.com/octocat",
        "https://github.com/octocat/Hello-World/extra",
        "https://github.com/octocat/Hello-World?foo=bar",
        "",
    ],
)
def test_validate_github_url_rejects_invalid_domains_and_formats(bad_url: str) -> None:
    with pytest.raises(InvalidGitHubURLError):
        validate_github_url(bad_url)


def test_private_repo_auth_config_and_token_sanitization() -> None:
    secret_token = "ghp_super_secret_test_token_12345"
    env = _build_git_env(token=secret_token)
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert env["GIT_CONFIG_KEY_0"] == "http.https://github.com/.extraheader"
    assert "AUTHORIZATION: basic " in env["GIT_CONFIG_VALUE_0"]
    assert secret_token not in env["GIT_CONFIG_VALUE_0"]

    raw_err = f"fatal: Authentication failed for https://x-access-token:{secret_token}@github.com/org/repo.git"
    sanitized = sanitize_message(raw_err, token=secret_token)
    assert secret_token not in sanitized
    assert "[REDACTED]" in sanitized


def test_local_git_fixture_metadata_commits_and_file_discovery(tmp_path: Path) -> None:
    repo_dir = _init_sample_git_repo(tmp_path / "fixture_repo")

    assert get_default_branch(repo_dir) == "main"

    latest = get_latest_commit(repo_dir)
    assert len(latest["sha"]) == 40
    assert latest["message"] == "Initial commit"
    assert latest["author"] == "CI Bot"
    assert latest["timestamp"]

    history = get_commit_history(repo_dir, limit=5)
    assert len(history) == 1
    assert history[0]["sha"] == latest["sha"]

    files = get_repository_files(repo_dir)
    rel_paths = {item["relative_path"] for item in files}
    assert "app/main.py" in rel_paths
    assert "README.md" in rel_paths
    # Generated directories, .gitignore targets, and binary files must be excluded
    assert "node_modules/pkg.js" not in rel_paths
    assert "__pycache__/main.cpython-312.pyc" not in rel_paths
    assert "ignored_dir/temp.py" not in rel_paths
    assert "logo.png" not in rel_paths
    assert "raw_binary.dat" not in rel_paths

    py_file = next(item for item in files if item["relative_path"] == "app/main.py")
    assert py_file["language"] == "python"
    assert py_file["extension"] == ".py"

    metadata = get_repository_metadata(repo_dir, "https://github.com/octocat/fixture-repo")
    assert metadata["owner"] == "octocat"
    assert metadata["repository_name"] == "fixture-repo"
    assert metadata["default_branch"] == "main"
    assert metadata["commit_sha"] == latest["sha"]
    assert metadata["file_count"] == len(files)


def test_file_count_and_file_size_limits(tmp_path: Path) -> None:
    repo_dir = _init_sample_git_repo(tmp_path / "limits_repo")
    (repo_dir / "large.txt").write_text("a" * 2048, encoding="utf-8")
    (repo_dir / "extra1.py").write_text("x = 1\n", encoding="utf-8")
    (repo_dir / "extra2.py").write_text("x = 2\n", encoding="utf-8")

    # Size limit excludes large.txt
    size_filtered = get_repository_files(repo_dir, max_file_size_bytes=512)
    assert "large.txt" not in {item["relative_path"] for item in size_filtered}

    # File count limit caps returned files
    count_filtered = get_repository_files(repo_dir, max_files=2)
    assert len(count_filtered) == 2


def test_workspace_cleanup_and_containment_security(tmp_path: Path) -> None:
    workspace_root = tmp_path / "workspaces"
    workspace_root.mkdir()
    inside = workspace_root / "repo_abc"
    inside.mkdir()
    (inside / "file.txt").write_text("ok", encoding="utf-8")

    cleanup_repository_workspace(inside, workspace_root=workspace_root)
    assert not inside.exists()

    outside = tmp_path / "outside_dir"
    outside.mkdir()
    with pytest.raises(GitHubSecurityError):
        cleanup_repository_workspace(outside, workspace_root=workspace_root)
    assert outside.exists()


def test_clone_failure_cleans_up_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace_root = tmp_path / "ws"

    def failing_run(*_args, **_kwargs):
        raise GitHubAuthenticationError("GitHub authentication failed.")

    monkeypatch.setattr(github_service, "_run_git_command", failing_run)

    with pytest.raises(GitHubAuthenticationError):
        clone_repository("https://github.com/octocat/private-repo", workspace_root=workspace_root)

    # Workspace root should have no leftover repo_* directories
    assert list(workspace_root.iterdir()) == []


def test_api_ingest_public_github_repository_and_query_endpoints(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture_repo = _init_sample_git_repo(tmp_path / "sample_source")
    workspace_root = tmp_path / "api_ws"

    def fake_clone(
        repository_url: str,
        workspace_root: Path | None = None,
        branch: str | None = None,
        token: str | None = None,
        timeout_seconds: int | None = None,
    ) -> Path:
        dest_parent = workspace_root or (tmp_path / "api_ws")
        dest_parent.mkdir(parents=True, exist_ok=True)
        ws_dir = dest_parent / "repo_test_ws"
        ws_dir.mkdir(parents=True, exist_ok=True)
        target = ws_dir / "sample-repo"
        shutil.copytree(fixture_repo, target)
        return target

    monkeypatch.setattr("app.api.v1.ingestion.clone_repository", lambda **kwargs: fake_clone(**kwargs, workspace_root=workspace_root))
    monkeypatch.setattr(
        "app.api.v1.ingestion.cleanup_repository_workspace",
        lambda path: cleanup_repository_workspace(path, workspace_root=workspace_root),
    )

    create_resp = client.post(
        "/api/v1/repositories/",
        json={
            "name": "sample-repo",
            "source_type": "github",
            "repository_url": "https://github.com/octocat/sample-repo",
        },
    )
    assert create_resp.status_code == 201
    repo_id = create_resp.json()["id"]

    ingest_resp = client.post(f"/api/v1/repositories/{repo_id}/ingest")
    assert ingest_resp.status_code == 200
    ingest_data = ingest_resp.json()
    assert ingest_data["repository_id"] == repo_id
    assert ingest_data["ingestion_status"] == IngestionStatus.COMPLETED.value
    assert ingest_data["metadata"]["owner"] == "octocat"
    assert ingest_data["metadata"]["repository_name"] == "sample-repo"
    assert ingest_data["discovered_files_count"] >= 2

    # Workspace should be cleaned up after ingestion completes
    assert list(workspace_root.iterdir()) == []

    meta_resp = client.get(f"/api/v1/repositories/{repo_id}/metadata")
    assert meta_resp.status_code == 200
    assert meta_resp.json()["commit_sha"] == ingest_data["metadata"]["commit_sha"]

    files_resp = client.get(f"/api/v1/repositories/{repo_id}/files")
    assert files_resp.status_code == 200
    files_data = files_resp.json()
    assert files_data["total"] == ingest_data["discovered_files_count"]
    assert any(item["relative_path"] == "app/main.py" for item in files_data["files"])


def test_api_ingest_rejects_missing_and_zip_repositories(client: TestClient) -> None:
    missing_resp = client.post("/api/v1/repositories/999999/ingest")
    assert missing_resp.status_code == 404

    zip_repo = client.post(
        "/api/v1/repositories/",
        json={"name": "zip-only", "source_type": "zip"},
    ).json()
    zip_ingest_resp = client.post(f"/api/v1/repositories/{zip_repo['id']}/ingest")
    assert zip_ingest_resp.status_code == 400


def test_api_ingest_handles_auth_failure_without_token_leak(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "ghp_leak_check_token_98765"
    monkeypatch.setenv("GITHUB_TOKEN", secret)

    create_resp = client.post(
        "/api/v1/repositories/",
        json={
            "name": "private-repo",
            "source_type": "github",
            "repository_url": "https://github.com/octocat/private-repo",
        },
    )
    repo_id = create_resp.json()["id"]

    def raise_auth_error(**_kwargs):
        raise GitHubAuthenticationError("GitHub authentication failed.")

    monkeypatch.setattr("app.api.v1.ingestion.clone_repository", raise_auth_error)

    resp = client.post(f"/api/v1/repositories/{repo_id}/ingest")
    assert resp.status_code == 401
    assert secret not in resp.text

    repo_resp = client.get(f"/api/v1/repositories/{repo_id}")
    assert repo_resp.status_code == 200
    assert repo_resp.json()["ingestion_status"] == IngestionStatus.FAILED.value
    assert secret not in repo_resp.text
