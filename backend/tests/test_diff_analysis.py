"""Tests for diff analysis service and change detection API endpoints."""

from __future__ import annotations

import io
import shutil
import subprocess
import zipfile
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.models import Analysis, AnalysisStatus, ChangedFile, ChangedSymbol, FileChangeType
from app.db.session import Base, get_db
from app.main import app
from app.services.diff_service import (
    analyze_git_repository_changes,
    analyze_repository_changes,
    extract_changed_lines,
    generate_unified_diff,
)


def _zip_bytes(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    ws_root = tmp_path / "zip_ws"
    ws_root.mkdir()
    monkeypatch.setenv("ZIP_INGESTION_WORKSPACE_DIR", str(ws_root))
    get_settings.cache_clear()

    db_file = tmp_path / "test_diff.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSession()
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
        get_settings.cache_clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_file_classifications_added_modified_deleted_renamed_unchanged() -> None:
    old_snap = {
        "mod.py": "def f():\n    return 1\n",
        "del.py": "x = 1\n",
        "old_name.py": "def stable_helper(a, b):\n    return a + b\n",
        "same.py": "CONST = 42\n",
    }
    new_snap = {
        "add.py": "def added():\n    return True\n",
        "mod.py": "def f():\n    return 2\n",
        "new_name.py": "def stable_helper(a, b):\n    return a + b\n",
        "same.py": "CONST = 42\n",
    }

    results, stats, warnings = analyze_repository_changes(
        old_snap, new_snap, include_unchanged=True
    )
    assert warnings == []
    by_path = {r.file_path: r for r in results}

    assert by_path["add.py"].change_type == FileChangeType.ADDED
    assert by_path["mod.py"].change_type == FileChangeType.MODIFIED
    assert by_path["del.py"].change_type == FileChangeType.DELETED
    assert by_path["new_name.py"].change_type == FileChangeType.RENAMED
    assert by_path["new_name.py"].previous_file_path == "old_name.py"
    assert by_path["same.py"].change_type == FileChangeType.UNCHANGED

    assert stats["added_files"] == 1
    assert stats["modified_files"] == 1
    assert stats["deleted_files"] == 1
    assert stats["renamed_files"] == 1
    assert stats["unchanged_files"] == 1


def test_unified_diff_and_changed_line_numbers() -> None:
    old_text = "line1\nline2\nline3\n"
    new_text = "line1\nline2_updated\nline3\nline4\n"
    diff = generate_unified_diff("sample.py", old_text, new_text)
    assert "--- a/sample.py" in diff
    assert "+++ b/sample.py" in diff
    assert "-line2" in diff
    assert "+line2_updated" in diff
    assert "+line4" in diff

    lines = extract_changed_lines(diff)
    assert lines["deleted_lines"] == [2]
    assert lines["added_lines"] == [2, 4]
    assert lines["total_additions"] == 2
    assert lines["total_deletions"] == 1


def test_empty_binary_invalid_utf8_and_large_files_handled_gracefully() -> None:
    old_snap: dict[str, bytes | str | None] = {
        "empty.py": "",
        "img.png": b"\x89PNG\r\n\x1a\n\x00",
        "bad_utf8.py": b"\xff\xfe\x80\x81",
        "huge.py": "x = 1\n" * 100,
    }
    new_snap: dict[str, bytes | str | None] = {
        "empty.py": "",
        "img.png": b"\x89PNG\r\n\x1a\n\x00\x01",
        "bad_utf8.py": b"valid = True\n",
        "huge.py": "x = 2\n" * 100,
    }

    results, _stats, warnings = analyze_repository_changes(
        old_snap,
        new_snap,
        max_file_size_bytes=100,
        include_unchanged=True,
    )
    by_path = {r.file_path: r for r in results}
    assert by_path["empty.py"].change_type == FileChangeType.UNCHANGED
    assert len(warnings) >= 3
    assert any("Binary file" in w["message"] for w in warnings)
    assert any("UTF-8" in w["message"] for w in warnings)
    assert any("size limit" in w["message"] for w in warnings)


def test_zip_snapshot_comparison_and_missing_baseline_api(client: TestClient) -> None:
    base_bytes = _zip_bytes({"proj/calc.py": "def add(a, b):\n    return a + b\n"})
    new_bytes = _zip_bytes(
        {
            "proj/calc.py": "def add(a, b, c=0):\n    return a + b + c\n",
            "proj/extra.py": "def ping():\n    return 'pong'\n",
        }
    )

    base_repo = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "zip-v1"},
        files={"file": ("v1.zip", base_bytes, "application/zip")},
    ).json()
    new_repo = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "zip-v2"},
        files={"file": ("v2.zip", new_bytes, "application/zip")},
    ).json()

    # Missing baseline_repository_id must fail cleanly (not compare against empty)
    missing_base = client.post(
        f"/api/v1/repositories/{new_repo['repository_id']}/analyze-changes",
        json={},
    )
    assert missing_base.status_code == 400

    # Valid ZIP snapshot comparison
    resp = client.post(
        f"/api/v1/repositories/{new_repo['repository_id']}/analyze-changes",
        json={"baseline_repository_id": base_repo["repository_id"]},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == AnalysisStatus.COMPLETED.value
    assert data["statistics"]["modified_files"] == 1
    assert data["statistics"]["added_files"] == 1
    assert data["statistics"]["total_symbol_changes"] == 2

    analysis_id = data["analysis_id"]
    changes_resp = client.get(f"/api/v1/analyses/{analysis_id}/changes")
    assert changes_resp.status_code == 200
    assert len(changes_resp.json()["files"]) == 2

    diff_resp = client.get(f"/api/v1/analyses/{analysis_id}/diff")
    assert diff_resp.status_code == 200
    assert any(f["file_path"] == "calc.py" for f in diff_resp.json())

    stats_resp = client.get(f"/api/v1/analyses/{analysis_id}/statistics")
    assert stats_resp.status_code == 200
    assert stats_resp.json()["modified_files"] == 1


def test_git_repository_comparison_and_missing_base_commit(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo_dir = tmp_path / "git_repo"
    repo_dir.mkdir()
    (repo_dir / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "ci@example.com"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "CI"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "v1"], cwd=repo_dir, check=True, capture_output=True)

    (repo_dir / "service.py").write_text("def run(fast=True):\n    return 2\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "v2"], cwd=repo_dir, check=True, capture_output=True)

    results, stats, warnings, base_sha, target_sha = analyze_git_repository_changes(repo_dir)
    assert len(results) == 1
    assert results[0].file_path == "service.py"
    assert results[0].change_type == FileChangeType.MODIFIED
    assert results[0].symbol_changes[0].signature_changed is True
    assert stats["modified_files"] == 1
    assert base_sha != target_sha

    # Missing base commit error via API
    ws_root = tmp_path / "git_ws"
    ws_root.mkdir()

    def fake_clone(**_kwargs) -> Path:
        import tempfile

        ws_sub = Path(tempfile.mkdtemp(dir=ws_root))
        dest = ws_sub / "git_repo"
        shutil.copytree(repo_dir, dest)
        return dest

    monkeypatch.setattr("app.api.v1.analyses.clone_repository", fake_clone)
    monkeypatch.setattr("app.api.v1.analyses.cleanup_repository_workspace", lambda *_a, **_k: None)

    gh_repo = client.post(
        "/api/v1/repositories/",
        json={
            "name": "git-diff-repo",
            "source_type": "github",
            "repository_url": "https://github.com/octocat/git-diff-repo",
        },
    ).json()

    missing_commit_resp = client.post(
        f"/api/v1/repositories/{gh_repo['id']}/analyze-changes",
        json={"base_commit": "0000000000000000000000000000000000000000"},
    )
    assert missing_commit_resp.status_code == 422

    ok_resp = client.post(
        f"/api/v1/repositories/{gh_repo['id']}/analyze-changes",
        json={},
    )
    assert ok_resp.status_code == 201
    assert ok_resp.json()["statistics"]["modified_files"] == 1
