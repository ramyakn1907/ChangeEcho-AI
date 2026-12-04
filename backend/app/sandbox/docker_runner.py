"""Docker-based isolated sandbox runner for approved pytest artifacts."""

from __future__ import annotations

import io
import tarfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

import docker
from docker.errors import DockerException, ImageNotFound

from app.sandbox.config import SandboxConfig
from app.sandbox.workspace_manager import SandboxWorkspace

FIXED_PYTEST_COMMAND: tuple[str, ...] = (
    "python",
    "-m",
    "pytest",
    "-q",
    "--tb=short",
    "/workspace/tests",
)


class DockerUnavailableError(Exception):
    """Raised when the Docker daemon cannot be reached."""


class DockerImageMissingError(Exception):
    """Raised when the configured sandbox Docker image is not available locally."""


class DockerExecutionInfraError(Exception):
    """Raised when Docker container creation, copy, or execution fails at the infrastructure level."""


@dataclass(frozen=True)
class SandboxRunResult:
    """Structured output captured from a Docker sandbox execution."""

    container_id: Optional[str]
    exit_code: Optional[int]
    stdout: str
    stderr: str
    output_truncated: bool
    timed_out: bool
    cancelled: bool
    duration_seconds: float
    error_message: Optional[str] = None


def _truncate_and_sanitize(
    raw: bytes | str,
    max_bytes: int,
    workspace_dir: Path | None = None,
) -> tuple[str, bool]:
    if isinstance(raw, bytes):
        text = raw.decode("utf-8", errors="replace")
    else:
        text = raw or ""

    if workspace_dir is not None:
        text = text.replace(str(workspace_dir), "/workspace")

    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= max_bytes:
        return text, False
    truncated = encoded[:max_bytes].decode("utf-8", errors="ignore") + "\n... [output truncated]"
    return truncated, True


def _build_tests_tar_archive(workspace: SandboxWorkspace) -> bytes:
    """Package approved test files into an in-memory tar archive under `tests/`."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        dir_info = tarfile.TarInfo(name="tests")
        dir_info.type = tarfile.DIRTYPE
        dir_info.mode = 0o755
        tf.addfile(dir_info)

        for file_path in workspace.written_files:
            data = file_path.read_bytes()
            info = tarfile.TarInfo(name=f"tests/{file_path.name}")
            info.size = len(data)
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(data))
    buf.seek(0)
    return buf.read()


class DockerSandboxRunner:
    """Runs approved pytest workspaces inside tightly restricted Docker containers."""

    def __init__(self, client_factory: Callable[[SandboxConfig], Any] | None = None) -> None:
        self._client_factory = client_factory

    def get_client(self, config: SandboxConfig) -> Any:
        try:
            if self._client_factory is not None:
                return self._client_factory(config)
            if config.docker_base_url:
                return docker.DockerClient(base_url=config.docker_base_url)
            return docker.from_env()
        except DockerException as exc:
            raise DockerUnavailableError(f"Docker daemon is unavailable: {exc}") from exc
        except Exception as exc:
            raise DockerUnavailableError(f"Failed to initialize Docker client: {exc}") from exc

    def check_connectivity(self, config: SandboxConfig) -> Any:
        client = self.get_client(config)
        try:
            client.ping()
            return client
        except DockerException as exc:
            raise DockerUnavailableError(f"Docker ping failed: {exc}") from exc
        except Exception as exc:
            raise DockerUnavailableError(f"Docker ping failed: {exc}") from exc

    def verify_local_image(self, client: Any, image_name: str) -> None:
        """Verify the configured image exists locally without ever pulling remote images."""
        try:
            client.images.get(image_name)
        except ImageNotFound as exc:
            raise DockerImageMissingError(
                f"Configured sandbox image '{image_name}' is not available locally."
            ) from exc
        except DockerException as exc:
            raise DockerImageMissingError(
                f"Unable to inspect local sandbox image '{image_name}': {exc}"
            ) from exc

    @staticmethod
    def build_container_kwargs(config: SandboxConfig) -> dict[str, Any]:
        """Build container creation arguments with maximum practical isolation."""
        return {
            "image": config.image_name,
            "command": list(FIXED_PYTEST_COMMAND),
            "network_mode": "none",
            "read_only": True,
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "privileged": False,
            "user": config.user,
            "mem_limit": config.memory_limit,
            "nano_cpus": int(config.cpu_limit * 1_000_000_000),
            "pids_limit": config.pid_limit,
            "tmpfs": {
                "/tmp": f"rw,noexec,nosuid,nodev,size={config.tmpfs_size}",
                "/workspace": f"rw,noexec,nosuid,nodev,size={config.tmpfs_size}",
            },
            "environment": {},
            "working_dir": "/workspace",
            "detach": True,
        }

    def run_workspace(
        self,
        *,
        workspace: SandboxWorkspace,
        config: SandboxConfig,
        timeout_seconds: int | None = None,
        cancel_event: threading.Event | None = None,
        on_container_created: Callable[[str], None] | None = None,
    ) -> SandboxRunResult:
        """Execute fixed pytest command against workspace in an isolated container."""
        effective_timeout = min(
            timeout_seconds if timeout_seconds is not None else config.timeout_seconds,
            config.max_timeout_seconds,
        )
        client = self.check_connectivity(config)
        self.verify_local_image(client, config.image_name)

        container = None
        container_id: str | None = None
        started = time.monotonic()
        timed_out = False
        cancelled = False
        exit_code: int | None = None

        try:
            kwargs = self.build_container_kwargs(config)
            container = client.containers.create(**kwargs)
            container_id = getattr(container, "id", None)
            if container_id and on_container_created is not None:
                on_container_created(container_id)

            tar_bytes = _build_tests_tar_archive(workspace)
            container.put_archive("/workspace", tar_bytes)
            container.start()

            deadline = started + effective_timeout
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    cancelled = True
                    try:
                        container.kill()
                    except Exception:
                        pass
                    break

                container.reload()
                state = getattr(container, "attrs", {}).get("State", {})
                status = getattr(container, "status", None) or state.get("Status")
                if status in {"exited", "dead"} or state.get("Running") is False:
                    exit_code = state.get("ExitCode")
                    if exit_code is None:
                        wait_res = container.wait(timeout=2)
                        exit_code = int(wait_res.get("StatusCode", 1))
                    break

                if time.monotonic() >= deadline:
                    timed_out = True
                    try:
                        container.kill()
                    except Exception:
                        pass
                    break

                time.sleep(0.05)

            if exit_code is None and not timed_out and not cancelled:
                wait_res = container.wait(timeout=2)
                exit_code = int(wait_res.get("StatusCode", 1))

            raw_stdout = container.logs(stdout=True, stderr=False)
            raw_stderr = container.logs(stdout=False, stderr=True)
            stdout, trunc_out = _truncate_and_sanitize(
                raw_stdout, config.max_output_bytes, workspace.workspace_dir
            )
            stderr, trunc_err = _truncate_and_sanitize(
                raw_stderr, config.max_output_bytes, workspace.workspace_dir
            )

            return SandboxRunResult(
                container_id=container_id,
                exit_code=exit_code,
                stdout=stdout,
                stderr=stderr,
                output_truncated=trunc_out or trunc_err,
                timed_out=timed_out,
                cancelled=cancelled,
                duration_seconds=round(time.monotonic() - started, 4),
            )
        except (DockerUnavailableError, DockerImageMissingError):
            raise
        except DockerException as exc:
            raise DockerExecutionInfraError(f"Docker execution error: {exc}") from exc
        except Exception as exc:
            raise DockerExecutionInfraError(f"Unexpected sandbox execution error: {exc}") from exc
        finally:
            if container is not None and config.cleanup_containers:
                try:
                    container.remove(force=True)
                except Exception:
                    pass

    def stop_and_remove_container(self, container_id: str, config: SandboxConfig) -> None:
        """Best-effort container kill and cleanup during cancellation."""
        try:
            client = self.get_client(config)
            container = client.containers.get(container_id)
            try:
                container.kill()
            except Exception:
                pass
            container.remove(force=True)
        except Exception:
            pass
