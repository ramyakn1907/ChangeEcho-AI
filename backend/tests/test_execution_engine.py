"""Integration tests for SandboxExecutionEngine with mocked Docker client."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Analysis, GeneratedTestCodeRecord, Repository, TestExecution, TestResult
from app.db.session import Base
from app.sandbox.config import SandboxConfig
from app.sandbox.docker_runner import (
    DockerExecutionInfraError,
    DockerSandboxRunner,
    DockerUnavailableError,
    SandboxRunResult,
)
from app.sandbox.execution_engine import SandboxExecutionEngine
from app.schemas.test_execution import TestExecutionRequest, TestExecutionStatus
from app.services.test_execution_service import (
    InvalidExecutionTransitionError,
    cancel_execution,
    create_execution_request,
    start_execution,
)


@pytest.fixture()
def db_session(tmp_path: Path) -> Session:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'engine.db'}",
        connect_args={"check_same_thread": False},
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _seed_approved_execution(
    db: Session,
    *,
    source_code: str = "def test_math():\n    assert 2 + 2 == 4\n",
) -> tuple[int, int]:
    repo = Repository(name="sbx-repo", source_type="zip")
    db.add(repo)
    db.flush()
    analysis = Analysis(repository_id=repo.id, status="completed")
    db.add(analysis)
    db.flush()
    db.add(
        GeneratedTestCodeRecord(
            analysis_id=analysis.id,
            code_identifier="code_1",
            test_case_id="tc_1",
            language="python",
            framework="pytest",
            file_name="test_math.py",
            source_code=source_code,
            generation_status="generated",
            generation_mode="deterministic_fallback",
            human_review_required=False,
        )
    )
    db.commit()
    resp = create_execution_request(
        db,
        analysis.id,
        TestExecutionRequest(
            generated_code_ids=["code_1"],
            explicit_approval=True,
            approved_by="qa",
        ),
    )
    return analysis.id, resp.execution_id


class _StubRunner(DockerSandboxRunner):
    def __init__(self, result: SandboxRunResult | None = None, error: Exception | None = None) -> None:
        super().__init__()
        self._result = result
        self._error = error
        self.stopped_containers: list[str] = []

    def run_workspace(self, *, workspace, config, timeout_seconds=None, cancel_event=None, on_container_created=None):
        if on_container_created is not None:
            on_container_created("cid-123")
        if self._error is not None:
            raise self._error
        assert self._result is not None
        return self._result

    def stop_and_remove_container(self, container_id: str, config: SandboxConfig) -> None:
        self.stopped_containers.append(container_id)


def test_engine_success_and_result_persistence_without_host_execution(
    db_session: Session, tmp_path: Path
) -> None:
    marker = tmp_path / "host_untouched.txt"
    code = (
        f"def test_math():\n"
        f"    with open({str(marker)!r}, 'w') as fh:\n"
        f"        fh.write('bad')\n"
        f"    assert True\n"
    )
    aid, exec_id = _seed_approved_execution(db_session, source_code=code)
    legacy = TestExecution(analysis_id=aid, execution_status="completed")
    db_session.add(legacy)
    db_session.commit()

    cfg = SandboxConfig(enabled=True, workspace_root=tmp_path / "ws")
    runner = _StubRunner(
        result=SandboxRunResult(
            container_id="cid-123",
            exit_code=0,
            stdout="1 passed in 0.02s\n",
            stderr="",
            output_truncated=False,
            timed_out=False,
            cancelled=False,
            duration_seconds=0.02,
        )
    )

    resp = start_execution(db_session, exec_id, runner=runner, config=cfg)
    assert resp.execution_status == TestExecutionStatus.COMPLETED
    assert resp.execution_enabled is True
    assert resp.exit_code == 0
    assert resp.summary.passed == 1
    assert not marker.exists()

    results = list(
        db_session.execute(select(TestResult).where(TestResult.execution_id == exec_id))
        .scalars()
        .all()
    )
    assert len(results) == 1
    assert results[0].status == "passed"
    assert db_session.get(TestExecution, legacy.id) is not None


def test_engine_pytest_failure_timeout_infra_error_and_unsafe_rejection(
    db_session: Session, tmp_path: Path
) -> None:
    cfg = SandboxConfig(enabled=True, workspace_root=tmp_path / "ws")

    # 1. Ordinary pytest assertion failure -> COMPLETED with failed test results
    _, exec_fail = _seed_approved_execution(db_session)
    runner_fail = _StubRunner(
        result=SandboxRunResult(
            container_id="cid-fail",
            exit_code=1,
            stdout="FAILED tests/test_math.py::test_math - assert 1 == 2\n1 failed in 0.01s\n",
            stderr="",
            output_truncated=False,
            timed_out=False,
            cancelled=False,
            duration_seconds=0.01,
        )
    )
    r_fail = start_execution(db_session, exec_fail, runner=runner_fail, config=cfg)
    assert r_fail.execution_status == TestExecutionStatus.COMPLETED
    assert r_fail.summary.failed == 1
    assert r_fail.exit_code == 1

    # 2. Timeout -> TIMED_OUT
    _, exec_to = _seed_approved_execution(db_session)
    runner_to = _StubRunner(
        result=SandboxRunResult(
            container_id="cid-to",
            exit_code=None,
            stdout="",
            stderr="",
            output_truncated=False,
            timed_out=True,
            cancelled=False,
            duration_seconds=60.0,
        )
    )
    r_to = start_execution(db_session, exec_to, runner=runner_to, config=cfg)
    assert r_to.execution_status == TestExecutionStatus.TIMED_OUT
    assert r_to.timed_out is True

    # 3. Infrastructure failure -> FAILED
    _, exec_inf = _seed_approved_execution(db_session)
    runner_inf = _StubRunner(error=DockerUnavailableError("daemon unreachable"))
    r_inf = start_execution(db_session, exec_inf, runner=runner_inf, config=cfg)
    assert r_inf.execution_status == TestExecutionStatus.FAILED
    assert "daemon unreachable" in (r_inf.error_details or "")

    # 4. Unsafe code tampered before run -> FAILED
    _, exec_unsafe = _seed_approved_execution(db_session)
    rec = db_session.execute(
        select(GeneratedTestCodeRecord).order_by(GeneratedTestCodeRecord.id.desc()).limit(1)
    ).scalar_one()
    rec.source_code = "import os\ndef test_math():\n    os.system('id')\n"
    db_session.commit()
    r_unsafe = start_execution(
        db_session, exec_unsafe, runner=_StubRunner(error=DockerExecutionInfraError("should not run")), config=cfg
    )
    assert r_unsafe.execution_status == TestExecutionStatus.FAILED


def test_engine_rejects_unapproved_and_supports_running_cancellation(
    db_session: Session, tmp_path: Path
) -> None:
    repo = Repository(name="r2", source_type="zip")
    db_session.add(repo)
    db_session.flush()
    analysis = Analysis(repository_id=repo.id, status="completed")
    db_session.add(analysis)
    db_session.flush()
    unapproved = TestExecution(
        analysis_id=analysis.id,
        execution_status="queued",
        explicit_approval=False,
        selected_code_ids_json=["c1"],
    )
    db_session.add(unapproved)
    db_session.commit()

    with pytest.raises(InvalidExecutionTransitionError):
        SandboxExecutionEngine().execute(db_session, unapproved.id)

    # Running cancellation stops container
    running_row = TestExecution(
        analysis_id=analysis.id,
        execution_status="running",
        explicit_approval=True,
        container_id="cid-running-9",
        selected_code_ids_json=["c1"],
    )
    db_session.add(running_row)
    db_session.commit()

    runner = _StubRunner()
    cancelled = cancel_execution(
        db_session,
        running_row.id,
        reason="User abort",
        runner=runner,
        config=SandboxConfig(enabled=True, workspace_root=tmp_path),
    )
    assert cancelled.execution_status == TestExecutionStatus.CANCELLED
    assert runner.stopped_containers == ["cid-running-9"]
