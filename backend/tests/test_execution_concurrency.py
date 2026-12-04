"""Unit tests for bounded parallel concurrency, independent DB sessions/workspaces, and stop-on-first-failure."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Analysis, AnalysisReport, GeneratedTestCodeRecord, Repository
from app.db.session import Base
from app.sandbox.config import SandboxConfig
from app.sandbox.docker_runner import DockerSandboxRunner, SandboxRunResult
from app.schemas.execution_orchestration import (
    ExecutionConcurrencyConfig,
    ExecutionMode,
    ExecutionOrchestrationRequest,
    OrchestrationStatus,
    TestApprovalGrant,
)
from app.services.execution_orchestration_service import (
    create_orchestration,
    start_orchestration,
)


class _ConcurrencyTrackingRunner(DockerSandboxRunner):
    def __init__(self, *, fail_first: bool = False) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self.active = 0
        self.max_seen = 0
        self.workspaces_seen: list[Path] = []
        self._fail_first = fail_first
        self._count = 0

    def check_connectivity(self, config: SandboxConfig):
        return object()

    def verify_local_image(self, client, image_name: str) -> None:
        return None

    def run_workspace(self, *, workspace, config, timeout_seconds=None, cancel_event=None, on_container_created=None):
        with self._lock:
            self.active += 1
            self.max_seen = max(self.max_seen, self.active)
            self.workspaces_seen.append(workspace.workspace_dir)
            self._count += 1
            idx = self._count
        try:
            time.sleep(0.05)
            ec = 1 if (self._fail_first and idx == 1) else 0
            return SandboxRunResult(
                container_id=f"cid-{idx}",
                exit_code=ec,
                stdout="1 passed in 0.01s\n" if ec == 0 else "1 failed in 0.01s\n",
                stderr="",
                output_truncated=False,
                timed_out=False,
                cancelled=False,
                duration_seconds=0.05,
            )
        finally:
            with self._lock:
                self.active -= 1


@pytest.fixture()
def session_factory(tmp_path: Path) -> sessionmaker[Session]:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'conc.db'}",
        connect_args={"check_same_thread": False},
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    try:
        yield TestingSession
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _seed_4(db: Session) -> tuple[int, list[TestApprovalGrant]]:
    repo = Repository(name="conc-repo", source_type="zip")
    db.add(repo)
    db.flush()
    analysis = Analysis(repository_id=repo.id, status="completed")
    db.add(analysis)
    db.flush()
    sel = []
    grants = []
    for i in range(1, 5):
        db.add(
            GeneratedTestCodeRecord(
                analysis_id=analysis.id,
                code_identifier=f"c_{i}",
                test_case_id=f"tc_{i}",
                language="python",
                framework="pytest",
                file_name=f"test_{i}.py",
                source_code=f"def test_{i}():\n    assert True\n",
                generation_status="generated",
                generation_mode="deterministic_fallback",
                human_review_required=False,
            )
        )
        sel.append({"test_identifier": f"generated:tc_{i}", "test_name": f"T{i}", "test_source": "generated", "priority_score": 80.0 - i, "priority_category": "HIGH"})
        grants.append(TestApprovalGrant(test_identifier=f"generated:tc_{i}", code_identifier=f"c_{i}", explicit_approval=True, approved_by="qa"))
    plan = AnalysisReport(
        analysis_id=analysis.id,
        report_type="regression_plan",
        analysis_mode="deterministic_fallback",
        summary="Plan",
        report_json={"executive_summary": "Plan", "selection_mode": "TARGETED", "constraints": {}, "summary": {"selection_mode": "TARGETED"}, "selected_tests": sel, "excluded_tests": []},
    )
    db.add(plan)
    db.commit()
    return plan.id, grants


def test_parallel_max_concurrency_independent_workspaces_and_stop_on_first_failure(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    with session_factory() as db:
        plan_id, grants = _seed_4(db)
        orch = create_orchestration(
            db,
            plan_id,
            ExecutionOrchestrationRequest(
                execution_mode=ExecutionMode.PARALLEL,
                concurrency=ExecutionConcurrencyConfig(max_concurrency=2),
                test_approvals=grants,
            ),
        )
        runner = _ConcurrencyTrackingRunner()
        res = start_orchestration(
            db,
            orch.orchestration_id,
            session_factory=session_factory,
            runner=runner,
            config=SandboxConfig(enabled=True, workspace_root=tmp_path / "ws1"),
        )
        assert res.status == OrchestrationStatus.COMPLETED
        assert res.progress.passed_tests == 4
        assert runner.max_seen <= 2
        assert len(set(runner.workspaces_seen)) == 4

    # Stop on first failure in sequential mode
    with session_factory() as db:
        plan_id2, grants2 = _seed_4(db)
        # Use fresh generated code IDs? Already reused in new plan -> duplicate active check only applies to active! Since above completed, they can be re-queued.
        orch2 = create_orchestration(
            db,
            plan_id2,
            ExecutionOrchestrationRequest(
                execution_mode=ExecutionMode.SEQUENTIAL,
                stop_on_first_failure=True,
                test_approvals=grants2,
            ),
        )
        runner2 = _ConcurrencyTrackingRunner(fail_first=True)
        res2 = start_orchestration(
            db,
            orch2.orchestration_id,
            session_factory=session_factory,
            runner=runner2,
            config=SandboxConfig(enabled=True, workspace_root=tmp_path / "ws2"),
        )
        assert res2.status == OrchestrationStatus.PARTIALLY_COMPLETED
        assert res2.progress.failed_tests == 1
        assert len(runner2.workspaces_seen) == 1
