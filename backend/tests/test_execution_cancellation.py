"""Unit tests for idempotent orchestration cancellation and preservation of completed executions."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Analysis, AnalysisReport, GeneratedTestCodeRecord, Repository, TestExecution
from app.db.session import Base
from app.sandbox.config import SandboxConfig
from app.schemas.execution_orchestration import (
    BatchStatus,
    ExecutionMode,
    ExecutionOrchestrationRequest,
    OrchestrationStatus,
    TestApprovalGrant,
)
from app.services.execution_orchestration_service import (
    cancel_orchestration,
    create_orchestration,
    get_orchestration_by_id,
)


@pytest.fixture()
def session_factory(tmp_path: Path) -> sessionmaker[Session]:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'cancel.db'}",
        connect_args={"check_same_thread": False},
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    try:
        yield TestingSession
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_idempotent_cancellation_preserves_completed_executions(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    with session_factory() as db:
        repo = Repository(name="can-repo", source_type="zip")
        db.add(repo)
        db.flush()
        analysis = Analysis(repository_id=repo.id, status="completed")
        db.add(analysis)
        db.flush()
        for i in (1, 2):
            db.add(
                GeneratedTestCodeRecord(
                    analysis_id=analysis.id,
                    code_identifier=f"c{i}",
                    test_case_id=f"tc{i}",
                    language="python",
                    framework="pytest",
                    file_name=f"test_{i}.py",
                    source_code=f"def test_{i}():\n    assert True\n",
                    generation_status="generated",
                    generation_mode="deterministic_fallback",
                    human_review_required=False,
                )
            )
        plan = AnalysisReport(
            analysis_id=analysis.id,
            report_type="regression_plan",
            analysis_mode="deterministic_fallback",
            summary="Plan",
            report_json={
                "executive_summary": "Plan",
                "selection_mode": "TARGETED",
                "constraints": {},
                "summary": {"selection_mode": "TARGETED"},
                "selected_tests": [
                    {"test_identifier": "generated:tc1", "test_name": "T1", "test_source": "generated", "priority_score": 80.0, "priority_category": "HIGH"},
                    {"test_identifier": "generated:tc2", "test_name": "T2", "test_source": "generated", "priority_score": 70.0, "priority_category": "HIGH"},
                ],
                "excluded_tests": [],
            },
        )
        db.add(plan)
        db.commit()

        orch = create_orchestration(
            db,
            plan.id,
            ExecutionOrchestrationRequest(
                execution_mode=ExecutionMode.SEQUENTIAL,
                test_approvals=[
                    TestApprovalGrant(test_identifier="generated:tc1", code_identifier="c1", explicit_approval=True, approved_by="qa"),
                    TestApprovalGrant(test_identifier="generated:tc2", code_identifier="c2", explicit_approval=True, approved_by="qa"),
                ],
            ),
        )

        # Simulate first execution already completed, second still queued
        first_eid = orch.batches[0].execution_ids[0]
        second_eid = orch.batches[1].execution_ids[0]
        first_row = db.get(TestExecution, first_eid)
        assert first_row is not None
        first_row.execution_status = "completed"
        db.commit()

        c1 = cancel_orchestration(db, orch.orchestration_id, reason="Stop run", config=SandboxConfig(workspace_root=tmp_path))
        assert c1.status == OrchestrationStatus.CANCELLED
        assert c1.cancelled_executions == 1
        assert c1.preserved_completed_executions == 1

        # Idempotent second cancellation
        c2 = cancel_orchestration(db, orch.orchestration_id, reason="Stop run", config=SandboxConfig(workspace_root=tmp_path))
        assert c2.status == OrchestrationStatus.CANCELLED
        assert c2.cancelled_executions == 0
        assert c2.preserved_completed_executions == 1

        assert db.get(TestExecution, first_eid).execution_status == "completed"
        assert db.get(TestExecution, second_eid).execution_status == "cancelled"
        final_orch = get_orchestration_by_id(db, orch.orchestration_id)
        assert all(b.status == BatchStatus.CANCELLED for b in final_orch.batches)
