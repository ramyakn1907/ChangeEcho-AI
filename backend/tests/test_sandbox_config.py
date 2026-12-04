"""Unit tests for Docker sandbox configuration validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.sandbox.config import SandboxConfig, load_sandbox_config


def test_valid_sandbox_config_and_load_from_settings() -> None:
    cfg = SandboxConfig(
        enabled=True,
        image_name="changeecho-sandbox:1.0",
        timeout_seconds=30,
        max_timeout_seconds=120,
        memory_limit="256m",
        cpu_limit=1.0,
        pid_limit=32,
        user="1000:1000",
    )
    assert cfg.enabled is True
    assert cfg.memory_limit == "256m"

    settings = Settings(SANDBOX_ENABLED=False, SANDBOX_IMAGE="changeecho-sandbox:latest")
    loaded = load_sandbox_config(settings)
    assert loaded.enabled is False
    assert loaded.image_name == "changeecho-sandbox:latest"


def test_invalid_sandbox_limits_and_root_user_rejected() -> None:
    with pytest.raises(ValidationError):
        SandboxConfig(memory_limit="4g")

    with pytest.raises(ValidationError):
        SandboxConfig(memory_limit="invalid")

    with pytest.raises(ValidationError):
        SandboxConfig(cpu_limit=0.0)

    with pytest.raises(ValidationError):
        SandboxConfig(pid_limit=2)

    with pytest.raises(ValidationError):
        SandboxConfig(timeout_seconds=200, max_timeout_seconds=60)

    with pytest.raises(ValidationError):
        SandboxConfig(user="root")

    with pytest.raises(ValidationError):
        SandboxConfig(user="0:0")

    with pytest.raises(ValidationError):
        SandboxConfig(image_name="bad image; rm -rf /")
