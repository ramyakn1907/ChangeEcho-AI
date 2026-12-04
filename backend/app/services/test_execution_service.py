"""Test Execution Engine orchestration service (preparation & lifecycle only, no code execution)."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

from fastapi import BackgroundTasks
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Analysis, TestExecution, TestResult
from app.schemas.test_code_generation import TestFramework, TestLanguage
from app.schemas.test_execution import (
    TestExecutionConfiguration,
    TestExecutionListResponse,
    TestExecutionLog,
    TestExecutionRequest,
    TestExecutionResponse,
    TestExecutionResult,
    TestExecutionResultsResponse,
    TestExecutionStatus,
    TestExecutionSummary,
)
from app.services.execution_approval_service import (
    ExecutionAnalysisNotFoundError,
    validate_and_approve_execution,
)


class ExecutionNotFoundError(Exception):
    """Raised when a TestExecution record does not exist."""


class InvalidExecutionTransitionError(Exception):
    """Raised when an invalid execution lifecycle state transition is requested."""


class SandboxDisabledError(Exception):
    """Raised when sandbox execution is requested while SANDBOX_ENABLED is false."""


class DuplicateActiveExecutionRunError(Exception):
    """Raised when the same execution_id is already actively running."""


_ACTIVE_RUN_LOCK = threading.Lock()
_ACTIVE_RUN_EVENTS: dict[int, threading.Event] = {}


ALLOWED_TRANSITIONS: dict[TestExecutionStatus, frozenset[TestExecutionStatus]] = {
    TestExecutionStatus.PENDING: frozenset(
        {
            TestExecutionStatus.APPROVED,
            TestExecutionStatus.REJECTED,
            TestExecutionStatus.CANCELLED,
        }
    ),
    TestExecutionStatus.APPROVED: frozenset({TestExecutionStatus.QUEUED}),
    TestExecutionStatus.QUEUED: frozenset(
        {
            TestExecutionStatus.PREPARING,
            TestExecutionStatus.CANCELLED,
            TestExecutionStatus.FAILED,
        }
    ),
    TestExecutionStatus.PREPARING: frozenset(
        {
            TestExecutionStatus.RUNNING,
            TestExecutionStatus.FAILED,
            TestExecutionStatus.TIMED_OUT,
        }
    ),
    TestExecutionStatus.RUNNING: frozenset(
        {
            TestExecutionStatus.COMPLETED,
            TestExecutionStatus.FAILED,
            TestExecutionStatus.CANCELLED,
            TestExecutionStatus.TIMED_OUT,
        }
    ),
    TestExecutionStatus.COMPLETED: frozenset(),
    TestExecutionStatus.FAILED: frozenset(),
    TestExecutionStatus.CANCELLED: frozenset(),
    TestExecutionStatus.REJECTED: frozenset(),
    TestExecutionStatus.TIMED_OUT: frozenset(),
}


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _append_log(
    execution: TestExecution,
    *,
    stage: str,
    message: str,
    level: str = "INFO",
) -> None:
    logs = list(execution.logs_json or [])
    logs.append(
        {
            "timestamp": _now_utc().isoformat(),
            "level": level,
            "stage": stage,
            "message": message,
        }
    )
    execution.logs_json = logs


def transition_execution_state(
    db: Session,
    execution: TestExecution,
    target_status: TestExecutionStatus,
    *,
    reason: str | None = None,
    error_details: str | None = None,
) -> TestExecution:
    """Validate and apply an execution lifecycle state transition with timestamps."""
    current = TestExecutionStatus(execution.execution_status)
    allowed = ALLOWED_TRANSITIONS.get(current, frozenset())
    if target_status not in allowed:
        raise InvalidExecutionTransitionError(
            f"Invalid execution state transition: {current.value} -> {target_status.value}."
        )

    now = _now_utc()
    execution.execution_status = target_status.value
    execution.current_stage = target_status.value

    if target_status == TestExecutionStatus.APPROVED:
        execution.approved_at = now
    elif target_status == TestExecutionStatus.QUEUED:
        execution.queued_at = now
    elif target_status == TestExecutionStatus.RUNNING:
        execution.started_at = now
    elif target_status in {
        TestExecutionStatus.COMPLETED,
        TestExecutionStatus.FAILED,
        TestExecutionStatus.CANCELLED,
        TestExecutionStatus.REJECTED,
        TestExecutionStatus.TIMED_OUT,
    }:
        execution.completed_at = now

    if error_details is not None:
        execution.error_details = error_details

    _append_log(
        execution,
        stage=target_status.value,
        level="ERROR" if target_status in {TestExecutionStatus.FAILED, TestExecutionStatus.TIMED_OUT} else "INFO",
        message=reason or f"Transitioned execution from {current.value} to {target_status.value}.",
    )
    db.flush()
    return execution


def _to_response(row: TestExecution) -> TestExecutionResponse:
    summary_data = row.execution_summary_json or {}
    exec_enabled = bool(summary_data.get("execution_enabled", False))
    summary = TestExecutionSummary.model_validate(
        {
            "total_selected": summary_data.get("total_selected", len(row.selected_code_ids_json or [])),
            "total_tests": summary_data.get("total_tests", 0),
            "passed": summary_data.get("passed", 0),
            "failed": summary_data.get("failed", 0),
            "skipped": summary_data.get("skipped", 0),
            "errors": summary_data.get("errors", 0),
            "execution_enabled": exec_enabled,
            "sandbox_mode": summary_data.get("sandbox_mode", "preparation_only"),
            "note": summary_data.get(
                "note",
                "Execution preparation only: actual test code execution is disabled until a Docker sandbox runner is enabled.",
            ),
        }
    )
    return TestExecutionResponse(
        execution_id=row.id,
        analysis_id=row.analysis_id,
        selected_code_ids=list(row.selected_code_ids_json or []),
        configuration=TestExecutionConfiguration(
            language=TestLanguage(row.language),
            framework=TestFramework(row.framework),
            timeout_seconds=row.timeout_seconds,
            max_test_count=row.max_test_count,
        ),
        explicit_approval=bool(row.explicit_approval),
        approved_by=row.approved_by,
        approval_notes=row.approval_notes,
        execution_status=TestExecutionStatus(row.execution_status),
        created_at=row.created_at,
        approved_at=row.approved_at,
        queued_at=row.queued_at,
        started_at=row.started_at,
        completed_at=row.completed_at,
        summary=summary,
        error_details=row.error_details,
        container_id=row.container_id,
        exit_code=row.exit_code,
        stdout=row.stdout,
        stderr=row.stderr,
        output_truncated=bool(row.output_truncated),
        timed_out=bool(row.timed_out),
        metadata=dict(row.execution_metadata_json or {}),
        execution_enabled=exec_enabled,
    )


def create_execution_request(
    db: Session,
    analysis_id: int,
    request: TestExecutionRequest,
) -> TestExecutionResponse:
    """Validate approval/safety, persist execution request, and queue without executing code."""
    plan = validate_and_approve_execution(db, analysis_id, request)

    summary = TestExecutionSummary(
        total_selected=len(plan.selected_code_ids),
        total_tests=plan.total_test_functions,
        execution_enabled=False,
        sandbox_mode="preparation_only",
    )

    row = TestExecution(
        analysis_id=analysis_id,
        execution_status=TestExecutionStatus.PENDING.value,
        current_stage=TestExecutionStatus.PENDING.value,
        progress_percentage=0.0,
        selected_code_ids_json=plan.selected_code_ids,
        language=request.language.value,
        framework=request.framework.value,
        explicit_approval=True,
        approved_by=request.approved_by.strip() if request.approved_by else None,
        approval_notes=request.approval_notes,
        timeout_seconds=request.timeout_seconds,
        max_test_count=request.max_test_count,
        execution_summary_json=summary.model_dump(mode="json"),
        execution_metadata_json=dict(request.metadata),
        logs_json=[],
    )
    _append_log(
        row,
        stage=TestExecutionStatus.PENDING.value,
        message=f"Created execution request for {len(plan.selected_code_ids)} artifact(s).",
    )
    db.add(row)
    db.flush()

    transition_execution_state(
        db,
        row,
        TestExecutionStatus.APPROVED,
        reason=f"Approved explicitly by '{row.approved_by}'.",
    )
    transition_execution_state(
        db,
        row,
        TestExecutionStatus.QUEUED,
        reason="Queued for future isolated sandbox runner (no code executed in foundation stage).",
    )
    db.commit()
    db.refresh(row)
    return _to_response(row)


def list_executions_for_analysis(
    db: Session,
    analysis_id: int,
    *,
    status_filter: TestExecutionStatus | None = None,
    limit: int = 50,
    offset: int = 0,
) -> TestExecutionListResponse:
    """Return paginated execution history for an analysis."""
    if db.get(Analysis, analysis_id) is None:
        raise ExecutionAnalysisNotFoundError(f"Analysis with id {analysis_id} was not found.")

    base_stmt = select(TestExecution).where(TestExecution.analysis_id == analysis_id)
    count_stmt = select(func.count(TestExecution.id)).where(TestExecution.analysis_id == analysis_id)

    if status_filter is not None:
        base_stmt = base_stmt.where(TestExecution.execution_status == status_filter.value)
        count_stmt = count_stmt.where(TestExecution.execution_status == status_filter.value)

    total = int(db.execute(count_stmt).scalar_one() or 0)
    rows = list(
        db.execute(base_stmt.order_by(TestExecution.id.desc()).offset(offset).limit(limit))
        .scalars()
        .all()
    )
    return TestExecutionListResponse(
        analysis_id=analysis_id,
        total=total,
        items=[_to_response(r) for r in rows],
    )


def get_execution_by_id(db: Session, execution_id: int) -> TestExecutionResponse:
    """Return a single TestExecution record by ID."""
    row = db.get(TestExecution, execution_id)
    if row is None:
        raise ExecutionNotFoundError(f"Test execution with id {execution_id} was not found.")
    return _to_response(row)


def cancel_execution(
    db: Session,
    execution_id: int,
    *,
    reason: str | None = None,
    runner: Any = None,
    config: Any = None,
) -> TestExecutionResponse:
    """Cancel an eligible pending, queued, or running execution request."""
    row = db.get(TestExecution, execution_id)
    if row is None:
        raise ExecutionNotFoundError(f"Test execution with id {execution_id} was not found.")

    current = TestExecutionStatus(row.execution_status)
    if current not in {
        TestExecutionStatus.PENDING,
        TestExecutionStatus.QUEUED,
        TestExecutionStatus.RUNNING,
    }:
        raise InvalidExecutionTransitionError(
            f"Cannot cancel execution in '{current.value}' state; only pending, queued, or running executions can be cancelled."
        )

    if current == TestExecutionStatus.RUNNING:
        with _ACTIVE_RUN_LOCK:
            ev = _ACTIVE_RUN_EVENTS.get(execution_id)
            if ev is not None:
                ev.set()
        if row.container_id:
            from app.sandbox.config import load_sandbox_config
            from app.sandbox.docker_runner import DockerSandboxRunner

            cfg = config or load_sandbox_config()
            sbx_runner = runner or DockerSandboxRunner()
            sbx_runner.stop_and_remove_container(row.container_id, cfg)

    transition_execution_state(
        db,
        row,
        TestExecutionStatus.CANCELLED,
        reason=reason or "Cancelled by user request.",
    )
    db.commit()
    db.refresh(row)
    return _to_response(row)


def _run_sandbox_worker(
    execution_id: int,
    session_factory: sessionmaker[Session],
    runner: Any,
    config: Any,
    cancel_event: threading.Event,
) -> None:
    from app.sandbox.execution_engine import SandboxExecutionEngine

    db = session_factory()
    try:
        engine = SandboxExecutionEngine(runner=runner)
        engine.execute(db, execution_id, config=config, cancel_event=cancel_event)
    finally:
        db.close()
        with _ACTIVE_RUN_LOCK:
            _ACTIVE_RUN_EVENTS.pop(execution_id, None)


def start_execution(
    db: Session,
    execution_id: int,
    *,
    background_tasks: BackgroundTasks | None = None,
    session_factory: sessionmaker[Session] | None = None,
    runner: Any = None,
    config: Any = None,
) -> TestExecutionResponse:
    """Start sandbox execution for an approved and queued TestExecution request."""
    from app.sandbox.config import load_sandbox_config
    from app.sandbox.execution_engine import SandboxExecutionEngine

    cfg = config or load_sandbox_config()
    if not cfg.enabled:
        raise SandboxDisabledError(
            "Docker sandbox execution is disabled (SANDBOX_ENABLED=false)."
        )

    row = db.get(TestExecution, execution_id)
    if row is None:
        raise ExecutionNotFoundError(f"Test execution with id {execution_id} was not found.")

    if not row.explicit_approval:
        raise InvalidExecutionTransitionError("Execution request lacks explicit human approval.")
    if TestExecutionStatus(row.execution_status) != TestExecutionStatus.QUEUED:
        raise InvalidExecutionTransitionError(
            f"Execution must be in 'queued' state to start, got '{row.execution_status}'."
        )

    with _ACTIVE_RUN_LOCK:
        if execution_id in _ACTIVE_RUN_EVENTS:
            raise DuplicateActiveExecutionRunError(
                f"Execution {execution_id} is already running in the sandbox."
            )
        cancel_event = threading.Event()
        _ACTIVE_RUN_EVENTS[execution_id] = cancel_event

    if background_tasks is not None:
        from app.db.session import SessionLocal

        factory = session_factory or SessionLocal
        background_tasks.add_task(
            _run_sandbox_worker,
            execution_id,
            factory,
            runner,
            cfg,
            cancel_event,
        )
        return _to_response(row)

    try:
        engine = SandboxExecutionEngine(runner=runner)
        updated = engine.execute(db, execution_id, config=cfg, cancel_event=cancel_event)
        return _to_response(updated)
    finally:
        with _ACTIVE_RUN_LOCK:
            _ACTIVE_RUN_EVENTS.pop(execution_id, None)


def record_execution_error(
    db: Session,
    execution_id: int,
    *,
    error_details: str,
    target_status: TestExecutionStatus = TestExecutionStatus.FAILED,
) -> TestExecutionResponse:
    """Record execution error details and transition to FAILED or TIMED_OUT."""
    row = db.get(TestExecution, execution_id)
    if row is None:
        raise ExecutionNotFoundError(f"Test execution with id {execution_id} was not found.")
    transition_execution_state(
        db,
        row,
        target_status,
        reason=error_details,
        error_details=error_details,
    )
    db.commit()
    db.refresh(row)
    return _to_response(row)


def record_execution_summary(
    db: Session,
    execution_id: int,
    summary: TestExecutionSummary,
) -> TestExecutionResponse:
    """Persist updated summary statistics for a TestExecution record."""
    row = db.get(TestExecution, execution_id)
    if row is None:
        raise ExecutionNotFoundError(f"Test execution with id {execution_id} was not found.")
    row.execution_summary_json = summary.model_dump(mode="json")
    db.commit()
    db.refresh(row)
    return _to_response(row)


def get_execution_results(db: Session, execution_id: int) -> TestExecutionResultsResponse:
    """Return persisted TestResult rows and lifecycle logs for an execution."""
    row = db.get(TestExecution, execution_id)
    if row is None:
        raise ExecutionNotFoundError(f"Test execution with id {execution_id} was not found.")

    result_rows = list(
        db.execute(
            select(TestResult)
            .where(TestResult.execution_id == execution_id)
            .order_by(TestResult.id.asc())
        )
        .scalars()
        .all()
    )
    resp = _to_response(row)
    logs = [TestExecutionLog.model_validate(entry) for entry in (row.logs_json or [])]
    results = [
        TestExecutionResult(
            id=r.id,
            test_name=r.test_name,
            status=r.status,
            output=r.output,
            error_message=r.error_message,
            sanitized_traceback=r.sanitized_traceback,
            code_identifier=r.code_identifier,
            duration=r.duration,
        )
        for r in result_rows
    ]
    return TestExecutionResultsResponse(
        execution_id=row.id,
        analysis_id=row.analysis_id,
        execution_status=resp.execution_status,
        summary=resp.summary,
        results=results,
        logs=logs,
        error_details=row.error_details,
        exit_code=row.exit_code,
        stdout=row.stdout,
        stderr=row.stderr,
        output_truncated=bool(row.output_truncated),
        timed_out=bool(row.timed_out),
    )
