"""Unit tests for SandboxWorkspaceManager isolation, path checks, and cleanup."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.db.models import GeneratedTestCodeRecord
from app.sandbox.config import SandboxConfig
from app.sandbox.workspace_manager import SandboxWorkspaceError, SandboxWorkspaceManager


def _artifact(
    *,
    analysis_id: int = 1,
    code_id: str = "code_1",
    file_name: str = "test_sample.py",
    source_code: str = "def test_ok():\n    assert True\n",
) -> GeneratedTestCodeRecord:
    return GeneratedTestCodeRecord(
        analysis_id=analysis_id,
        code_identifier=code_id,
        test_case_id="tc_1",
        language="python",
        framework="pytest",
        file_name=file_name,
        source_code=source_code,
        generation_status="generated",
        generation_mode="deterministic_fallback",
        human_review_required=False,
    )


def test_workspace_creation_and_cleanup(tmp_path: Path) -> None:
    cfg = SandboxConfig(workspace_root=tmp_path)
    mgr = SandboxWorkspaceManager()

    ws = mgr.create_workspace(
        execution_id=10,
        analysis_id=1,
        artifacts=[_artifact()],
        config=cfg,
    )
    assert ws.workspace_dir.exists()
    assert ws.tests_dir.exists()
    assert len(ws.written_files) == 1
    assert ws.written_files[0].parent == ws.tests_dir
    assert ws.total_bytes > 0

    mgr.cleanup_workspace(ws.workspace_dir)
    assert not ws.workspace_dir.exists()


def test_workspace_rejects_traversal_absolute_symlink_oversized_and_wrong_analysis(
    tmp_path: Path,
) -> None:
    cfg = SandboxConfig(workspace_root=tmp_path, max_file_size_bytes=1024, max_workspace_size_bytes=4096)
    mgr = SandboxWorkspaceManager()

    # Path traversal
    with pytest.raises(SandboxWorkspaceError):
        mgr.create_workspace(
            execution_id=1,
            analysis_id=1,
            artifacts=[_artifact(file_name="../escape.py")],
            config=cfg,
        )

    # Absolute path
    with pytest.raises(SandboxWorkspaceError):
        mgr.create_workspace(
            execution_id=2,
            analysis_id=1,
            artifacts=[_artifact(file_name="/etc/passwd.py")],
            config=cfg,
        )

    # Wrong analysis ownership
    with pytest.raises(SandboxWorkspaceError):
        mgr.create_workspace(
            execution_id=3,
            analysis_id=1,
            artifacts=[_artifact(analysis_id=999)],
            config=cfg,
        )

    # Oversized artifact
    with pytest.raises(SandboxWorkspaceError):
        mgr.create_workspace(
            execution_id=4,
            analysis_id=1,
            artifacts=[_artifact(source_code="x = 'a'\n" * 500)],
            config=cfg,
        )

    # Symbolic link rejection
    sym_root = tmp_path / "sym_root"
    target = tmp_path / "real_dir"
    target.mkdir()
    try:
        sym_root.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation requires elevated privileges on this Windows host.")
    sym_cfg = SandboxConfig(workspace_root=sym_root)
    with pytest.raises(SandboxWorkspaceError):
        mgr.create_workspace(
            execution_id=5,
            analysis_id=1,
            artifacts=[_artifact()],
            config=sym_cfg,
        )
