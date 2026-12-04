"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1.agents import router as agents_router
from app.api.v1.analyses import router as analyses_router
from app.api.v1.execution_analysis import router as execution_analysis_router
from app.api.v1.execution_analytics import router as execution_analytics_router
from app.api.v1.execution_orchestration import router as execution_orchestration_router
from app.api.v1.graph import router as graph_router
from app.api.v1.health import router as health_router
from app.api.v1.impact import router as impact_router
from app.api.v1.ingestion import router as ingestion_router
from app.api.v1.orchestration import router as orchestration_router
from app.api.v1.repositories import router as repositories_router
from app.api.v1.risk import router as risk_router
from app.api.v1.test_discovery import router as test_discovery_router
from app.api.v1.test_execution import router as test_execution_router
from app.api.v1.test_prioritization import router as test_prioritization_router

api_router = APIRouter()
api_router.include_router(health_router, tags=["health"])
api_router.include_router(repositories_router, prefix="/repositories", tags=["repositories"])
api_router.include_router(ingestion_router, prefix="/repositories", tags=["ingestion"])
api_router.include_router(analyses_router, tags=["analyses"])
api_router.include_router(graph_router, tags=["graph"])
api_router.include_router(impact_router, tags=["impact"])
api_router.include_router(risk_router, tags=["risk"])
api_router.include_router(orchestration_router, tags=["orchestration"])
api_router.include_router(agents_router, tags=["agents"])
api_router.include_router(test_execution_router, tags=["test-execution"])
api_router.include_router(execution_analysis_router, tags=["execution-analysis"])
api_router.include_router(test_discovery_router, tags=["test-discovery"])
api_router.include_router(test_prioritization_router, tags=["test-prioritization"])
api_router.include_router(execution_orchestration_router, tags=["execution-orchestration"])
api_router.include_router(execution_analytics_router, tags=["execution-analytics"])
