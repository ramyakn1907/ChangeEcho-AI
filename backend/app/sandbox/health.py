"""Docker daemon and sandbox image readiness checks (never pulls images)."""

from __future__ import annotations

from pydantic import BaseModel, ValidationError

from app.sandbox.config import SandboxConfig, load_sandbox_config
from app.sandbox.docker_runner import (
    DockerImageMissingError,
    DockerSandboxRunner,
    DockerUnavailableError,
)


class SandboxHealthStatus(BaseModel):
    """Readiness report for the Docker sandbox execution subsystem."""

    ready: bool
    sandbox_enabled: bool
    config_valid: bool
    docker_available: bool
    image_available: bool
    image_name: str
    detail: str


def check_sandbox_readiness(
    *,
    runner: DockerSandboxRunner | None = None,
    config: SandboxConfig | None = None,
) -> SandboxHealthStatus:
    """Check sandbox configuration, Docker daemon connectivity, and local image presence."""
    if config is None:
        try:
            config = load_sandbox_config()
        except ValidationError as exc:
            return SandboxHealthStatus(
                ready=False,
                sandbox_enabled=False,
                config_valid=False,
                docker_available=False,
                image_available=False,
                image_name="",
                detail=f"Invalid sandbox configuration: {exc}",
            )

    sbx_runner = runner or DockerSandboxRunner()
    try:
        client = sbx_runner.check_connectivity(config)
    except DockerUnavailableError as exc:
        return SandboxHealthStatus(
            ready=False,
            sandbox_enabled=config.enabled,
            config_valid=True,
            docker_available=False,
            image_available=False,
            image_name=config.image_name,
            detail=str(exc),
        )

    try:
        sbx_runner.verify_local_image(client, config.image_name)
    except DockerImageMissingError as exc:
        return SandboxHealthStatus(
            ready=False,
            sandbox_enabled=config.enabled,
            config_valid=True,
            docker_available=True,
            image_available=False,
            image_name=config.image_name,
            detail=str(exc),
        )

    return SandboxHealthStatus(
        ready=config.enabled,
        sandbox_enabled=config.enabled,
        config_valid=True,
        docker_available=True,
        image_available=True,
        image_name=config.image_name,
        detail=(
            "Docker sandbox is ready."
            if config.enabled
            else "Docker daemon and image are available, but SANDBOX_ENABLED is false."
        ),
    )
