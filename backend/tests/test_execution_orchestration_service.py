"""Unit tests for ExecutionOrchestrationService validation, approval, and progress."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import (
    Analysis,
    AnalysisReport,
    GeneratedTestCodeRecord,
    Repository,
    TestExecution,
)
from app.db.session import Base
from app.sandbox.config import SandboxConfig
from app.sandbox.docker_runner import DockerSandboxRunner, SandboxRunResult
from app.schemas.execution_orchestration import (
    ExecutionMode,
    ExecutionOrchestrationRequest,
    OrchestrationStatus,
    TestApprovalGrant,
)
from app.services.execution_orchestration_service import (
    OrchestrationNotFoundError,
    OrchestrationSandboxUnavailableError,
    aggregate_execution_results,
    create_orchestration,
    start_orchestration,
)


class _ReadyStubRunner(DockerSandboxRunner):
    def __init__(self, *, exit_code: int = 0) -> None:
        super().__init__()
        self._exit_code = exit_code

    def check_connectivity(self, config: SandboxConfig):
        return object()

    def verify_local_image(self, client, image_name: str) -> None:
        return None

    def run_workspace(self, *, workspace, config, timeout_seconds=None, cancel_event=None, on_container_created=None):
        return SandboxRunResult(
            container_id="cid-orch",
            exit_code=self._exit_code,
            stdout="1 passed in 0.01s\n" if self._exit_code == 0 else "1 failed in 0.01s\n",
            stderr="",
            output_truncated=False,
            timed_out=False,
            cancelled=False,
            duration_seconds=0.01,
        )


@pytest.fixture()
def session_factory(tmp_path: Path) -> sessionmaker[Session]:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'orch.db'}",
        connect_args={"check_same_thread": False},
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    try:
        yield TestingSession
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _seed_plan(
    db: Session,
    *,
    num_codes: int = 2,
    review_required: bool = False,
) -> tuple[int, int, list[str]]:
    repo = Repository(name="orch-repo", source_type="zip")
    db.add(repo)
    db.flush()
    analysis = Analysis(repository_id=repo.id, status="completed")
    db.add(analysis)
    db.flush()

    selected = []
    hashes = []
    for i in range(1, num_codes + 1):
        src = f"def test_case_{i}():\n    assert {i} == {i}\n"
        hashes.append(hashlib.sha256(src.encode("utf-8")).hexdigest())
        db.add(
            GeneratedTestCodeRecord(
                analysis_id=analysis.id,
                code_identifier=f"code_{i}",
                test_case_id=f"tc_{i}",
                language="python",
                framework="pytest",
                file_name=f"test_case_{i}.py",
                source_code=src,
                generation_status="needs_review" if review_required else "generated",
                generation_mode="deterministic_fallback",
                human_review_required=review_required,
            )
        )
        selected.append(
            {
                "test_identifier": f"generated:tc_{i}",
                "test_name": f"Test {i}",
                "test_source": "generated",
                "priority_score": 80.0 - i,
                "priority_category": "HIGH",
            }
        )

    plan = AnalysisReport(
        analysis_id=analysis.id,
        report_type="regression_plan",
        analysis_mode="deterministic_fallback",
        summary="Regression plan",
        report_json={
            "executive_summary": "Plan",
            "selection_mode": "TARGETED",
            "constraints": {},
            "summary": {"selection_mode": "TARGETED"},
            "selected_tests": selected,
            "excluded_tests": [],
        },
    )
    db.add(plan)
    db.commit()
    return analysis.id, plan.id, hashes


def test_approval_hash_review_and_sandbox_unavailable(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    with session_factory() as db:
        _, plan_id, hashes = _seed_plan(db, num_codes=2, review_required=True)

        with pytest.raises(OrchestrationNotFoundError):
            create_orchestration(db, 999999, ExecutionOrchestrationRequest())

        # Code 1: missing review_acknowledged; Code 2: wrong SHA-256 hash -> both blocked
        resp = create_orchestration(
            db,
            plan_id,
            ExecutionOrchestrationRequest(
                test_approvals=[
                    TestApprovalGrant(
                        test_identifier="generated:tc_1",
                        code_identifier="code_1",
                        explicit_approval=True,
                        approved_by="qa",
                        review_acknowledged=False,
                    ),
                    TestApprovalGrant(
                        test_identifier="generated:tc_2",
                        code_identifier="code_2",
                        explicit_approval=True,
                        approved_by="qa",
                        review_acknowledged=True,
                        expected_code_sha256="0" * 64,
                    ),
                ]
            ),
        )
        assert resp.status == OrchestrationStatus.FAILED
        assert resp.progress.blocked_tests == 2
        assert resp.progress.approved_tests == 0

        # Partial approval: tc_1 approved, tc_2 unapproved -> partially completed after start
        resp2 = create_orchestration(
            db,
            plan_id,
            ExecutionOrchestrationRequest(
                execution_mode=ExecutionMode.SEQUENTIAL,
                test_approvals=[
                    TestApprovalGrant(
                        test_identifier="generated:tc_1",
                        code_identifier="code_1",
                        explicit_approval=True,
                        approved_by="qa",
                        review_acknowledged=True,
                        expected_code_sha256=hashes[0],
                    )
                ],
            ),
        )
        assert resp2.progress.approved_tests == 1
        assert resp2.progress.blocked_tests == 1

        # Sandbox disabled -> OrchestrationSandboxUnavailableError
        with pytest.raises(OrchestrationSandboxUnavailableError):
            start_orchestration(
                db,
                resp2.orchestration_id,
                session_factory=session_factory,
                runner=_ReadyStubRunner(),
                config=SandboxConfig(enabled=False, workspace_root=tmp_path),
            )

        # Sandbox ready -> PARTIALLY_COMPLETED (since tc_2 was blocked)
        started = start_orchestration(
            db,
            resp2.orchestration_id,
            session_factory=session_factory,
            runner=_ReadyStubRunner(exit_code=0),
            config=SandboxConfig(enabled=True, workspace_root=tmp_path),
        )
        assert started.status == OrchestrationStatus.PARTIALLY_COMPLETED
        assert started.progress.passed_tests == 1
        assert started.progress.progress_percentage == 100.0
        agg = aggregate_execution_results(
            db,
            resp2.orchestration_id,
            runner=_ReadyStubRunner(),
            config=SandboxConfig(enabled=True, workspace_root=tmp_path),
        )
        assert agg.sandbox_ready is True
