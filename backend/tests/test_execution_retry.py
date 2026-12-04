"""Unit tests for orchestration retry policies, limits, and non-retryable failures."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Analysis, AnalysisReport, GeneratedTestCodeRecord, Repository, TestExecution
from app.db.session import Base
from app.sandbox.config import SandboxConfig
from app.sandbox.docker_runner import DockerSandboxRunner, SandboxRunResult
from app.schemas.execution_orchestration import (
    ExecutionOrchestrationRequest,
    ExecutionRetryPolicy,
    RetryPolicy,
    TestApprovalGrant,
)
from app.services.execution_orchestration_service import (
    OrchestrationRetryError,
    create_orchestration,
    retry_failed_tests,
    start_orchestration,
)


class _RetryStubRunner(DockerSandboxRunner):
    def __init__(self, *, exit_code: int = 1, timed_out: bool = False) -> None:
        super().__init__()
        self._exit_code = exit_code
        self._timed_out = timed_out

    def check_connectivity(self, config: SandboxConfig):
        return object()

    def verify_local_image(self, client, image_name: str) -> None:
        return None

    def run_workspace(self, *, workspace, config, timeout_seconds=None, cancel_event=None, on_container_created=None):
        return SandboxRunResult(
            container_id="cid-ret",
            exit_code=None if self._timed_out else self._exit_code,
            stdout="" if self._timed_out else ("1 passed in 0.01s\n" if self._exit_code == 0 else "1 failed in 0.01s\n"),
            stderr="",
            output_truncated=False,
            timed_out=self._timed_out,
            cancelled=False,
            duration_seconds=0.01,
        )


@pytest.fixture()
def session_factory(tmp_path: Path) -> sessionmaker[Session]:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'retry.db'}",
        connect_args={"check_same_thread": False},
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    try:
        yield TestingSession
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _seed(db: Session) -> tuple[int, TestApprovalGrant]:
    repo = Repository(name="ret-repo", source_type="zip")
    db.add(repo)
    db.flush()
    analysis = Analysis(repository_id=repo.id, status="completed")
    db.add(analysis)
    db.flush()
    db.add(
        GeneratedTestCodeRecord(
            analysis_id=analysis.id,
            code_identifier="c1",
            test_case_id="tc1",
            language="python",
            framework="pytest",
            file_name="test_1.py",
            source_code="def test_1():\n    assert True\n",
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
                {
                    "test_identifier": "generated:tc1",
                    "test_name": "T1",
                    "test_source": "generated",
                    "priority_score": 80.0,
                    "priority_category": "HIGH",
                }
            ],
            "excluded_tests": [],
        },
    )
    db.add(plan)
    db.commit()
    return plan.id, TestApprovalGrant(test_identifier="generated:tc1", code_identifier="c1", explicit_approval=True, approved_by="qa")


def test_retry_policies_limits_and_parent_linking(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    cfg = SandboxConfig(enabled=True, workspace_root=tmp_path)

    with session_factory() as db:
        plan_id, grant = _seed(db)

        # NONE policy disallows retry
        o_none = create_orchestration(
            db,
            plan_id,
            ExecutionOrchestrationRequest(
                retry_policy=ExecutionRetryPolicy(policy=RetryPolicy.NONE, max_retries=0),
                test_approvals=[grant],
            ),
        )
        start_orchestration(db, o_none.orchestration_id, session_factory=session_factory, runner=_RetryStubRunner(exit_code=1), config=cfg)
        with pytest.raises(OrchestrationRetryError):
            retry_failed_tests(db, o_none.orchestration_id, session_factory=session_factory, runner=_RetryStubRunner(exit_code=0), config=cfg)

        # RETRY_TRANSIENT_ONLY skips non-transient assertion failure
        o_trans = create_orchestration(
            db,
            plan_id,
            ExecutionOrchestrationRequest(
                retry_policy=ExecutionRetryPolicy(policy=RetryPolicy.RETRY_TRANSIENT_ONLY, max_retries=1),
                test_approvals=[grant],
            ),
        )
        start_orchestration(db, o_trans.orchestration_id, session_factory=session_factory, runner=_RetryStubRunner(exit_code=1, timed_out=False), config=cfg)
        with pytest.raises(OrchestrationRetryError):
            retry_failed_tests(db, o_trans.orchestration_id, session_factory=session_factory, runner=_RetryStubRunner(exit_code=0), config=cfg)

        # RETRY_FAILED succeeds and links parent_execution_id; respects max_retries=1
        o_fail = create_orchestration(
            db,
            plan_id,
            ExecutionOrchestrationRequest(
                retry_policy=ExecutionRetryPolicy(policy=RetryPolicy.RETRY_FAILED, max_retries=1),
                test_approvals=[grant],
            ),
        )
        start_orchestration(db, o_fail.orchestration_id, session_factory=session_factory, runner=_RetryStubRunner(exit_code=1), config=cfg)
        orig_eid = o_fail.batches[0].execution_ids[0]

        retried = retry_failed_tests(db, o_fail.orchestration_id, session_factory=session_factory, runner=_RetryStubRunner(exit_code=0), config=cfg)
        assert len(retried.batches) == 2
        retry_eid = retried.batches[1].execution_ids[0]
        retry_row = db.get(TestExecution, retry_eid)
        assert retry_row is not None
        assert retry_row.parent_execution_id == orig_eid
        assert retry_row.retry_attempt == 1
        assert db.get(TestExecution, orig_eid) is not None

        # Second retry beyond max_retries=1 rejected
        with pytest.raises(OrchestrationRetryError):
            retry_failed_tests(db, o_fail.orchestration_id, session_factory=session_factory, runner=_RetryStubRunner(exit_code=0), config=cfg)
