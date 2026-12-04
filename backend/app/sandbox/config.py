"""Validated Docker sandbox configuration loaded strictly from application settings."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.config import Settings, get_settings

_IMAGE_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:/@-]{0,250}$")
_MEMORY_RE = re.compile(r"^(\d+)([kmgKMG])$")
_DISALLOWED_USERS = frozenset({"0", "0:0", "root", "root:root"})


def _memory_to_bytes(mem: str) -> int:
    match = _MEMORY_RE.match(mem.strip())
    if not match:
        raise ValueError(f"Invalid memory limit format '{mem}'. Expected e.g. '256m' or '1g'.")
    amount = int(match.group(1))
    unit = match.group(2).lower()
    multiplier = {"k": 1024, "m": 1024**2, "g": 1024**3}[unit]
    return amount * multiplier


class SandboxConfig(BaseModel):
    """Security-bounded Docker sandbox runtime configuration."""

    enabled: bool = False
    image_name: str = Field(default="changeecho-sandbox:latest", min_length=1, max_length=255)
    timeout_seconds: int = Field(default=60, ge=5, le=300)
    max_timeout_seconds: int = Field(default=300, ge=5, le=600)
    memory_limit: str = Field(default="512m")
    cpu_limit: float = Field(default=1.0, gt=0.0, le=4.0)
    pid_limit: int = Field(default=64, ge=8, le=256)
    max_file_size_bytes: int = Field(default=65_536, ge=1024, le=1_048_576)
    max_workspace_size_bytes: int = Field(default=524_288, ge=4096, le=4_194_304)
    max_output_bytes: int = Field(default=65_536, ge=1024, le=1_048_576)
    workspace_root: Optional[Path] = None
    cleanup_containers: bool = True
    docker_base_url: Optional[str] = None
    user: str = Field(default="65534:65534", min_length=1, max_length=64)
    tmpfs_size: str = Field(default="64m")

    @field_validator("image_name")
    @classmethod
    def _validate_image_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not _IMAGE_NAME_RE.match(cleaned) or ".." in cleaned:
            raise ValueError(f"Invalid sandbox Docker image name '{value}'.")
        return cleaned

    @field_validator("memory_limit")
    @classmethod
    def _validate_memory_limit(cls, value: str) -> str:
        size_bytes = _memory_to_bytes(value)
        if size_bytes < 32 * 1024 * 1024 or size_bytes > 2 * 1024**3:
            raise ValueError("memory_limit must be between 32m and 2g.")
        return value.strip().lower()

    @field_validator("tmpfs_size")
    @classmethod
    def _validate_tmpfs_size(cls, value: str) -> str:
        size_bytes = _memory_to_bytes(value)
        if size_bytes < 4 * 1024 * 1024 or size_bytes > 256 * 1024**2:
            raise ValueError("tmpfs_size must be between 4m and 256m.")
        return value.strip().lower()

    @field_validator("user")
    @classmethod
    def _validate_user(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned.lower() in _DISALLOWED_USERS:
            raise ValueError("Sandbox container must run as a non-root user.")
        return cleaned

    @model_validator(mode="after")
    def _validate_cross_fields(self) -> "SandboxConfig":
        if self.timeout_seconds > self.max_timeout_seconds:
            raise ValueError("timeout_seconds cannot exceed max_timeout_seconds.")
        if self.max_file_size_bytes > self.max_workspace_size_bytes:
            raise ValueError("max_file_size_bytes cannot exceed max_workspace_size_bytes.")
        return self


def load_sandbox_config(settings: Settings | None = None) -> SandboxConfig:
    """Construct SandboxConfig strictly from application Settings (never from API input)."""
    cfg = settings or get_settings()
    ws_root = Path(cfg.SANDBOX_WORKSPACE_ROOT).resolve() if cfg.SANDBOX_WORKSPACE_ROOT.strip() else None
    docker_url = cfg.DOCKER_BASE_URL.strip() or None
    return SandboxConfig(
        enabled=cfg.SANDBOX_ENABLED,
        image_name=cfg.SANDBOX_IMAGE,
        timeout_seconds=cfg.SANDBOX_TIMEOUT_SECONDS,
        max_timeout_seconds=cfg.SANDBOX_MAX_TIMEOUT_SECONDS,
        memory_limit=cfg.SANDBOX_MEMORY_LIMIT,
        cpu_limit=cfg.SANDBOX_CPU_LIMIT,
        pid_limit=cfg.SANDBOX_PID_LIMIT,
        max_file_size_bytes=cfg.SANDBOX_MAX_ARTIFACT_BYTES,
        max_workspace_size_bytes=cfg.SANDBOX_MAX_WORKSPACE_BYTES,
        max_output_bytes=cfg.SANDBOX_MAX_OUTPUT_BYTES,
        workspace_root=ws_root,
        cleanup_containers=cfg.SANDBOX_CLEANUP_CONTAINERS,
        docker_base_url=docker_url,
        user=cfg.SANDBOX_USER,
        tmpfs_size=cfg.SANDBOX_TMPFS_SIZE,
    )
