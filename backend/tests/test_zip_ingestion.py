"""Tests for secure ZIP repository ingestion service and upload endpoint."""

from __future__ import annotations

import io
import stat
import zipfile
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.models import IngestionStatus, Repository, RepositorySourceType
from app.db.session import Base, get_db
from app.main import app
from app.services.zip_ingestion_service import (
    InvalidZipArchiveError,
    ZipSecurityError,
    ZipSizeLimitError,
    cleanup_zip_workspace,
    extract_zip_repository,
    inspect_zip_archive,
    validate_zip_file,
)


def _build_zip_bytes(entries: list[tuple[str, bytes | str, int | None]]) -> bytes:
    """Create an in-memory ZIP archive from (arcname, content, optional_external_attr)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, content, ext_attr in entries:
            data = content.encode("utf-8") if isinstance(content, str) else content
            info = zipfile.ZipInfo(arcname)
            info.compress_type = zipfile.ZIP_DEFLATED
            if ext_attr is not None:
                info.external_attr = ext_attr
            zf.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    """Provide a TestClient backed by an isolated SQLite DB and temp ZIP workspace."""
    workspace_root = tmp_path / "zip_workspaces"
    workspace_root.mkdir()
    monkeypatch.setenv("ZIP_INGESTION_WORKSPACE_DIR", str(workspace_root))
    get_settings.cache_clear()

    db_file = tmp_path / "test_zip_ingestion.db"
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
        get_settings.cache_clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_upload_valid_zip_repository_and_metadata(client: TestClient) -> None:
    archive_bytes = _build_zip_bytes(
        [
            ("my-project/README.md", "# My Project\n", None),
            ("my-project/requirements.txt", "fastapi==0.115.6\n", None),
            ("my-project/src/app.py", "def run() -> int:\n    return 1\n", None),
            ("my-project/src/utils.ts", "export const ok = true;\n", None),
            ("my-project/node_modules/ignored.js", "console.log('skip');\n", None),
            ("my-project/logo.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", None),
        ]
    )

    resp = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "my-zip-project"},
        files={"file": ("my-project.zip", archive_bytes, "application/zip")},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "my-zip-project"
    assert data["source_type"] == RepositorySourceType.ZIP.value
    assert data["ingestion_status"] == IngestionStatus.COMPLETED.value
    assert data["metadata"]["project_name"] == "my-zip-project"
    assert data["metadata"]["detected_project_root"] == "my-project"
    assert data["metadata"]["total_file_count"] == 4
    assert "python" in data["metadata"]["languages"]
    assert "typescript" in data["metadata"]["languages"]
    assert "README.md" in data["metadata"]["present_project_files"]
    assert "requirements.txt" in data["metadata"]["present_project_files"]

    rel_paths = {item["relative_path"] for item in data["files"]}
    assert "src/app.py" in rel_paths
    assert "node_modules/ignored.js" not in rel_paths
    assert "logo.png" not in rel_paths

    # Verify DB persistence via GET /api/v1/repositories/{id}
    repo_resp = client.get(f"/api/v1/repositories/{data['repository_id']}")
    assert repo_resp.status_code == 200
    assert repo_resp.json()["ingestion_status"] == IngestionStatus.COMPLETED.value
    assert repo_resp.json()["source_type"] == "zip"


def test_reject_empty_zip_upload(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "empty-zip"},
        files={"file": ("empty.zip", b"", "application/zip")},
    )
    assert resp.status_code == 400


def test_reject_invalid_zip_content(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "not-a-zip"},
        files={"file": ("fake.zip", b"not actually a zip archive", "application/zip")},
    )
    assert resp.status_code == 400


def test_reject_zip_slip_path_traversal(tmp_path: Path) -> None:
    bad_zip = tmp_path / "traversal.zip"
    bad_zip.write_bytes(_build_zip_bytes([("../evil.py", "print('pwn')", None)]))

    with pytest.raises(ZipSecurityError):
        inspect_zip_archive(bad_zip)


def test_reject_absolute_and_drive_letter_paths(tmp_path: Path) -> None:
    abs_zip = tmp_path / "abs.zip"
    abs_zip.write_bytes(_build_zip_bytes([("/etc/passwd", "root:x:0:0:", None)]))
    with pytest.raises(ZipSecurityError):
        inspect_zip_archive(abs_zip)

    drive_zip = tmp_path / "drive.zip"
    drive_zip.write_bytes(_build_zip_bytes([("C:\\Windows\\win.ini", "data", None)]))
    with pytest.raises(ZipSecurityError):
        inspect_zip_archive(drive_zip)


def test_reject_symlink_entry(tmp_path: Path) -> None:
    symlink_attr = (stat.S_IFLNK | 0o777) << 16
    sym_zip = tmp_path / "symlink.zip"
    sym_zip.write_bytes(_build_zip_bytes([("link.py", "/etc/passwd", symlink_attr)]))

    with pytest.raises(ZipSecurityError):
        inspect_zip_archive(sym_zip)


def test_reject_oversized_upload(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MAX_ZIP_UPLOAD_SIZE_MB", "0")
    get_settings.cache_clear()

    archive_bytes = _build_zip_bytes([("app.py", "x = 1\n", None)])
    resp = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "too-large"},
        files={"file": ("too-large.zip", archive_bytes, "application/zip")},
    )
    assert resp.status_code == 413


def test_reject_excessive_entry_count(tmp_path: Path) -> None:
    entries = [(f"file_{i}.py", "x = 1\n", None) for i in range(6)]
    many_zip = tmp_path / "many.zip"
    many_zip.write_bytes(_build_zip_bytes(entries))

    with pytest.raises(ZipSizeLimitError):
        inspect_zip_archive(many_zip, max_entries=3)


def test_reject_excessive_extracted_size(tmp_path: Path) -> None:
    big_zip = tmp_path / "big.zip"
    big_zip.write_bytes(_build_zip_bytes([("big.txt", "A" * 2048, None)]))

    with pytest.raises(ZipSizeLimitError):
        inspect_zip_archive(big_zip, max_extracted_bytes=1024)


def test_reject_excessive_compression_ratio(tmp_path: Path) -> None:
    # Highly compressible repeated bytes trigger ratio limit
    bomb_zip = tmp_path / "bomb.zip"
    bomb_zip.write_bytes(_build_zip_bytes([("bomb.txt", "0" * 50000, None)]))

    with pytest.raises(ZipSecurityError):
        inspect_zip_archive(bomb_zip, max_compression_ratio=5.0)


def test_reject_duplicate_conflicting_archive_paths(tmp_path: Path) -> None:
    dup_zip = tmp_path / "dup.zip"
    dup_zip.write_bytes(
        _build_zip_bytes(
            [
                ("src/App.py", "a = 1\n", None),
                ("src/app.py", "a = 2\n", None),
            ]
        )
    )

    with pytest.raises(ZipSecurityError):
        inspect_zip_archive(dup_zip)


def test_failure_sets_failed_status_and_cleans_workspace(
    client: TestClient,
    tmp_path: Path,
) -> None:
    workspace_root = Path(get_settings().ZIP_INGESTION_WORKSPACE_DIR)
    bad_bytes = _build_zip_bytes([("../../escape.py", "x = 1\n", None)])

    resp = client.post(
        "/api/v1/repositories/upload-zip",
        data={"name": "failing-zip"},
        files={"file": ("bad.zip", bad_bytes, "application/zip")},
    )
    assert resp.status_code == 400

    # Workspace directory must have no leftover zip_* folders or upload_*.zip temp files
    assert list(workspace_root.iterdir()) == []

    # Repository record should reflect failed ingestion status
    list_resp = client.get("/api/v1/repositories/")
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    assert len(items) == 1
    assert items[0]["name"] == "failing-zip"
    assert items[0]["ingestion_status"] == IngestionStatus.FAILED.value


def test_extract_and_cleanup_workspace_containment(tmp_path: Path) -> None:
    ws_root = tmp_path / "ws"
    valid_zip = tmp_path / "valid.zip"
    valid_zip.write_bytes(_build_zip_bytes([("proj/main.py", "print('ok')\n", None)]))

    validate_zip_file(valid_zip)
    extracted = extract_zip_repository(valid_zip, workspace_root=ws_root)
    assert extracted.exists()
    assert (extracted / "proj" / "main.py").is_file()

    cleanup_zip_workspace(extracted, workspace_root=ws_root)
    assert not extracted.exists()
