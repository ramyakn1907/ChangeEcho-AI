"""Health check endpoint."""

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import get_settings
from app.db.session import check_database_connection
from app.sandbox.health import SandboxHealthStatus, check_sandbox_readiness

router = APIRouter()


class HealthResponse(BaseModel):
    """Health check response schema."""

    status: str
    service: str
    environment: str
    database: str
    llm_provider: str


@router.get("/health", response_model=HealthResponse, summary="Service health check")
def health_check() -> HealthResponse:
    """Return service health, database connectivity, and active configuration metadata."""
    settings = get_settings()
    db_ok = check_database_connection()

    return HealthResponse(
        status="ok" if db_ok else "degraded",
        service=settings.APP_NAME,
        environment=settings.APP_ENV,
        database="connected" if db_ok else "disconnected",
        llm_provider=settings.LLM_PROVIDER,
    )


@router.get(
    "/health/sandbox",
    response_model=SandboxHealthStatus,
    summary="Docker sandbox readiness check",
)
def sandbox_health_check() -> SandboxHealthStatus:
    """Report Docker daemon availability, local sandbox image status, and configuration validity."""
    return check_sandbox_readiness()
