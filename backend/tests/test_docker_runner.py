"""Unit tests for DockerSandboxRunner with mocked Docker SDK client."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest
from docker.errors import DockerException, ImageNotFound

from app.db.models import GeneratedTestCodeRecord
from app.sandbox.config import SandboxConfig
from app.sandbox.docker_runner import (
    FIXED_PYTEST_COMMAND,
    DockerImageMissingError,
    DockerSandboxRunner,
    DockerUnavailableError,
)
from app.sandbox.workspace_manager import SandboxWorkspaceManager


class _FakeContainer:
    def __init__(
        self,
        *,
        exit_code: int = 0,
        stdout: bytes = b"1 passed in 0.01s\n",
        stderr: bytes = b"",
        never_exit: bool = False,
    ) -> None:
        self.id = "fake-container-123"
        self.status = "created"
        self.attrs: dict[str, Any] = {"State": {"Status": "created", "Running": True}}
        self._exit_code = exit_code
        self._stdout = stdout
        self._stderr = stderr
        self._never_exit = never_exit
        self.killed = False
        self.removed = False
        self.archive_calls = 0

    def put_archive(self, path: str, data: bytes) -> bool:
        assert path == "/workspace"
        assert len(data) > 0
        self.archive_calls += 1
        return True

    def start(self) -> None:
        self.status = "running"

    def reload(self) -> None:
        if not self._never_exit and not self.killed:
            self.status = "exited"
            self.attrs = {
                "State": {"Status": "exited", "Running": False, "ExitCode": self._exit_code}
            }

    def wait(self, timeout: int = 2) -> dict[str, int]:
        return {"StatusCode": self._exit_code}

    def logs(self, *, stdout: bool = True, stderr: bool = True) -> bytes:
        if stdout and not stderr:
            return self._stdout
        if stderr and not stdout:
            return self._stderr
        return self._stdout + self._stderr

    def kill(self) -> None:
        self.killed = True
        self.status = "exited"
        self.attrs = {"State": {"Status": "exited", "Running": False, "ExitCode": 137}}

    def remove(self, force: bool = False) -> None:
        self.removed = True


class _FakeContainersAPI:
    def __init__(self, container: _FakeContainer) -> None:
        self._container = container
        self.created_kwargs: dict[str, Any] = {}

    def create(self, **kwargs: Any) -> _FakeContainer:
        self.created_kwargs = kwargs
        return self._container

    def get(self, container_id: str) -> _FakeContainer:
        return self._container


class _FakeImagesAPI:
    def __init__(self, *, missing: bool = False) -> None:
        self._missing = missing

    def get(self, name: str) -> dict[str, str]:
        if self._missing:
            raise ImageNotFound(f"{name} not found")
        return {"Id": "sha256:fake"}


class _FakeDockerClient:
    def __init__(
        self,
        *,
        ping_fails: bool = False,
        image_missing: bool = False,
        container: _FakeContainer | None = None,
    ) -> None:
        self._ping_fails = ping_fails
        self.images = _FakeImagesAPI(missing=image_missing)
        self.containers = _FakeContainersAPI(container or _FakeContainer())

    def ping(self) -> bool:
        if self._ping_fails:
            raise DockerException("daemon down")
        return True


def _make_ws(tmp_path: Path):
    cfg = SandboxConfig(enabled=True, workspace_root=tmp_path, max_output_bytes=1024)
    art = GeneratedTestCodeRecord(
        analysis_id=1,
        code_identifier="c1",
        test_case_id="tc1",
        language="python",
        framework="pytest",
        file_name="test_ok.py",
        source_code="def test_ok():\n    assert True\n",
        generation_status="generated",
        generation_mode="deterministic_fallback",
        human_review_required=False,
    )
    ws = SandboxWorkspaceManager().create_workspace(
        execution_id=1, analysis_id=1, artifacts=[art], config=cfg
    )
    return cfg, ws


def test_runner_security_options_fixed_command_and_success(tmp_path: Path) -> None:
    cfg, ws = _make_ws(tmp_path)
    fake_container = _FakeContainer(
        exit_code=0,
        stdout=f"passed in {ws.workspace_dir}/tests\n".encode("utf-8"),
    )
    fake_client = _FakeDockerClient(container=fake_container)
    runner = DockerSandboxRunner(client_factory=lambda _cfg: fake_client)

    try:
        res = runner.run_workspace(workspace=ws, config=cfg)
        kwargs = fake_client.containers.created_kwargs
        assert kwargs["command"] == list(FIXED_PYTEST_COMMAND)
        assert kwargs["network_mode"] == "none"
        assert kwargs["read_only"] is True
        assert kwargs["cap_drop"] == ["ALL"]
        assert "no-new-privileges:true" in kwargs["security_opt"]
        assert kwargs["privileged"] is False
        assert kwargs["user"] == "65534:65534"
        assert kwargs["environment"] == {}
        assert "volumes" not in kwargs

        assert res.exit_code == 0
        assert "/workspace/tests" in res.stdout
        assert str(ws.workspace_dir) not in res.stdout
        assert fake_container.removed is True
    finally:
        SandboxWorkspaceManager.cleanup_workspace(ws.workspace_dir)


def test_runner_docker_unavailable_and_image_missing(tmp_path: Path) -> None:
    cfg, ws = _make_ws(tmp_path)
    try:
        r_down = DockerSandboxRunner(client_factory=lambda _c: _FakeDockerClient(ping_fails=True))
        with pytest.raises(DockerUnavailableError):
            r_down.run_workspace(workspace=ws, config=cfg)

        r_img = DockerSandboxRunner(client_factory=lambda _c: _FakeDockerClient(image_missing=True))
        with pytest.raises(DockerImageMissingError):
            r_img.run_workspace(workspace=ws, config=cfg)
    finally:
        SandboxWorkspaceManager.cleanup_workspace(ws.workspace_dir)


def test_runner_timeout_cancellation_and_output_truncation(tmp_path: Path) -> None:
    cfg, ws = _make_ws(tmp_path)
    try:
        # Timeout
        c_timeout = _FakeContainer(never_exit=True)
        r_timeout = DockerSandboxRunner(
            client_factory=lambda _c: _FakeDockerClient(container=c_timeout)
        )
        res_to = r_timeout.run_workspace(workspace=ws, config=cfg, timeout_seconds=0.1)  # type: ignore[arg-type]
        assert res_to.timed_out is True
        assert c_timeout.killed is True
        assert c_timeout.removed is True

        # Cancellation
        c_cancel = _FakeContainer(never_exit=True)
        r_cancel = DockerSandboxRunner(
            client_factory=lambda _c: _FakeDockerClient(container=c_cancel)
        )
        ev = threading.Event()
        ev.set()
        res_can = r_cancel.run_workspace(workspace=ws, config=cfg, cancel_event=ev)
        assert res_can.cancelled is True
        assert c_cancel.killed is True
        assert c_cancel.removed is True

        # Output truncation
        c_trunc = _FakeContainer(exit_code=0, stdout=b"A" * 5000)
        r_trunc = DockerSandboxRunner(
            client_factory=lambda _c: _FakeDockerClient(container=c_trunc)
        )
        res_tr = r_trunc.run_workspace(workspace=ws, config=cfg)
        assert res_tr.output_truncated is True
        assert "[output truncated]" in res_tr.stdout
    finally:
        SandboxWorkspaceManager.cleanup_workspace(ws.workspace_dir)
