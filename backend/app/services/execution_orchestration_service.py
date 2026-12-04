"""Execution Orchestration service coordinating batches, concurrency, retries, and cancellation."""

from __future__ import annotations

import hashlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import (
    Analysis,
    AnalysisReport,
    ExecutionBatchRecord,
    ExecutionOrchestration,
    GeneratedTestCodeRecord,
    TestExecution,
)
from app.sandbox.config import SandboxConfig, load_sandbox_config
from app.sandbox.health import SandboxHealthStatus, check_sandbox_readiness
from app.schemas.execution_orchestration import (
    BatchStatus,
    ExecutionBatch,
    ExecutionBatchResult,
    ExecutionCancellationResponse,
    ExecutionConcurrencyConfig,
    ExecutionMode,
    ExecutionOrchestrationListResponse,
    ExecutionOrchestrationRequest,
    ExecutionOrchestrationResponse,
    ExecutionOrchestrationSummary,
    ExecutionProgress,
    ExecutionRetryPolicy,
    OrchestratedTest,
    OrchestrationStatus,
    RetryPolicy,
    TestApprovalGrant,
)
from app.schemas.test_execution import TestExecutionRequest, TestExecutionStatus
from app.schemas.test_prioritization import RegressionPlan
from app.services.execution_approval_service import (
    DuplicateExecutionRequestError,
    ExecutionApprovalError,
    ExecutionOwnershipError,
    ExecutionValidationError,
)
from app.services.test_code_generation_service import validate_python_test_code
from app.services.test_execution_service import (
    cancel_execution,
    create_execution_request,
    start_execution,
)

_ORCH_LOCK = threading.Lock()
_ORCH_CANCEL_EVENTS: dict[int, threading.Event] = {}


class OrchestrationNotFoundError(Exception):
    """Raised when an ExecutionOrchestration is not found."""


class OrchestrationValidationError(Exception):
    """Raised when a regression plan or orchestration request fails validation."""


class OrchestrationSandboxUnavailableError(Exception):
    """Raised when Docker sandbox readiness is false at start time."""


class OrchestrationRetryError(Exception):
    """Raised when retry is disallowed by policy, limit, or failure eligibility."""


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _chunk(items: list[int], size: int) -> list[list[int]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def build_execution_batches(
    execution_ids: list[int],
    *,
    execution_mode: ExecutionMode,
    concurrency: ExecutionConcurrencyConfig,
) -> list[list[int]]:
    """Deterministically group execution IDs into batches according to mode and limits."""
    if not execution_ids:
        return []
    if execution_mode == ExecutionMode.SEQUENTIAL:
        return [[eid] for eid in execution_ids]
    if execution_mode == ExecutionMode.PARALLEL:
        return _chunk(execution_ids, concurrency.max_concurrency)
    return _chunk(execution_ids, concurrency.batch_size)


def validate_orchestration_request(
    db: Session,
    plan_id: int,
    request: ExecutionOrchestrationRequest,
) -> tuple[AnalysisReport, RegressionPlan, list[OrchestratedTest], dict[str, TestApprovalGrant]]:
    """Validate regression plan, ownership, explicit approvals, code hashes, and AST safety."""
    plan_row = db.get(AnalysisReport, plan_id)
    if plan_row is None or plan_row.report_type != "regression_plan":
        raise OrchestrationNotFoundError(f"Regression plan {plan_id} was not found.")

    analysis = db.get(Analysis, plan_row.analysis_id)
    if analysis is None:
        raise OrchestrationValidationError(
            f"Analysis {plan_row.analysis_id} for regression plan {plan_id} was not found."
        )

    plan = RegressionPlan.model_validate(plan_row.report_json)
    if not plan.selected_tests:
        raise OrchestrationValidationError(
            f"Regression plan {plan_id} has no selected tests to orchestrate."
        )

    approvals_by_test = {a.test_identifier: a for a in request.test_approvals}
    approvals_by_code = {a.code_identifier: a for a in request.test_approvals}
    orchestrated: list[OrchestratedTest] = []
    valid_grants: dict[str, TestApprovalGrant] = {}

    for sel in plan.selected_tests:
        grant = approvals_by_test.get(sel.test_identifier)
        if grant is None and sel.test_identifier.startswith("generated:"):
            tcid = sel.test_identifier.split(":", 1)[1]
            rec = db.execute(
                select(GeneratedTestCodeRecord)
                .where(
                    GeneratedTestCodeRecord.analysis_id == plan_row.analysis_id,
                    GeneratedTestCodeRecord.test_case_id == tcid,
                )
                .order_by(GeneratedTestCodeRecord.id.desc())
                .limit(1)
            ).scalar_one_or_none()
            if rec is not None:
                grant = approvals_by_code.get(rec.code_identifier)

        if grant is None:
            orchestrated.append(
                OrchestratedTest(
                    test_identifier=sel.test_identifier,
                    approved=False,
                    blocked=True,
                    block_reason="Missing explicit human approval grant for test.",
                    priority_score=sel.priority_score,
                )
            )
            continue

        if not grant.explicit_approval or not (grant.approved_by and grant.approved_by.strip()):
            orchestrated.append(
                OrchestratedTest(
                    test_identifier=sel.test_identifier,
                    code_identifier=grant.code_identifier,
                    approved=False,
                    blocked=True,
                    block_reason="Explicit approval flag and non-empty approved_by are required.",
                    priority_score=sel.priority_score,
                )
            )
            continue

        code_row = db.execute(
            select(GeneratedTestCodeRecord)
            .where(
                GeneratedTestCodeRecord.analysis_id == plan_row.analysis_id,
                GeneratedTestCodeRecord.code_identifier == grant.code_identifier,
            )
            .order_by(GeneratedTestCodeRecord.id.desc())
            .limit(1)
        ).scalar_one_or_none()

        if code_row is None:
            orchestrated.append(
                OrchestratedTest(
                    test_identifier=sel.test_identifier,
                    code_identifier=grant.code_identifier,
                    approved=False,
                    blocked=True,
                    block_reason=f"Generated code '{grant.code_identifier}' not found for analysis {plan_row.analysis_id}.",
                    priority_score=sel.priority_score,
                )
            )
            continue

        if grant.expected_code_sha256 is not None:
            actual_hash = hashlib.sha256((code_row.source_code or "").encode("utf-8")).hexdigest()
            if actual_hash != grant.expected_code_sha256:
                orchestrated.append(
                    OrchestratedTest(
                        test_identifier=sel.test_identifier,
                        code_identifier=grant.code_identifier,
                        approved=False,
                        blocked=True,
                        block_reason="Generated code changed after approval (SHA-256 mismatch).",
                        priority_score=sel.priority_score,
                    )
                )
                continue

        if code_row.human_review_required and not grant.review_acknowledged:
            orchestrated.append(
                OrchestratedTest(
                    test_identifier=sel.test_identifier,
                    code_identifier=grant.code_identifier,
                    approved=False,
                    blocked=True,
                    block_reason="Code requires human review acknowledgment (review_acknowledged=True).",
                    priority_score=sel.priority_score,
                )
            )
            continue

        validation, fn_names, _, _ = validate_python_test_code(code_row.source_code)
        if not validation.syntax_valid or not validation.static_safe or not fn_names:
            orchestrated.append(
                OrchestratedTest(
                    test_identifier=sel.test_identifier,
                    code_identifier=grant.code_identifier,
                    approved=False,
                    blocked=True,
                    block_reason="Generated code failed AST syntax or safety validation.",
                    priority_score=sel.priority_score,
                )
            )
            continue

        valid_grants[sel.test_identifier] = grant
        orchestrated.append(
            OrchestratedTest(
                test_identifier=sel.test_identifier,
                code_identifier=grant.code_identifier,
                approved=True,
                blocked=False,
                priority_score=sel.priority_score,
            )
        )

    return plan_row, plan, orchestrated, valid_grants


def create_orchestration(
    db: Session,
    plan_id: int,
    request: ExecutionOrchestrationRequest,
    *,
    runner: Any = None,
    config: SandboxConfig | None = None,
) -> ExecutionOrchestrationResponse:
    """Validate approvals, create TestExecution records, and build persistent execution batches."""
    plan_row, _plan, orchestrated, valid_grants = validate_orchestration_request(
        db, plan_id, request
    )

    approved_items: list[OrchestratedTest] = []
    blocked_items: list[OrchestratedTest] = [o for o in orchestrated if o.blocked]
    execution_ids: list[int] = []

    for item in orchestrated:
        if not item.approved or item.code_identifier is None:
            continue
        grant = valid_grants[item.test_identifier]
        try:
            exec_resp = create_execution_request(
                db,
                plan_row.analysis_id,
                TestExecutionRequest(
                    generated_code_ids=[grant.code_identifier],
                    explicit_approval=True,
                    approved_by=grant.approved_by,
                    review_acknowledged=grant.review_acknowledged,
                    timeout_seconds=request.concurrency.per_test_timeout_seconds,
                    max_test_count=50,
                ),
            )
            item.execution_id = exec_resp.execution_id
            execution_ids.append(exec_resp.execution_id)
            approved_items.append(item)
        except (
            ExecutionApprovalError,
            ExecutionOwnershipError,
            ExecutionValidationError,
            DuplicateExecutionRequestError,
        ) as exc:
            item.approved = False
            item.blocked = True
            item.block_reason = str(exc)
            blocked_items.append(item)

    batch_groups = build_execution_batches(
        execution_ids,
        execution_mode=request.execution_mode,
        concurrency=request.concurrency,
    )

    orch = ExecutionOrchestration(
        analysis_id=plan_row.analysis_id,
        regression_plan_id=plan_id,
        execution_mode=request.execution_mode.value,
        orchestration_status=OrchestrationStatus.PENDING.value
        if execution_ids
        else OrchestrationStatus.FAILED.value,
        concurrency_limit=request.concurrency.max_concurrency,
        batch_size=request.concurrency.batch_size,
        total_tests=len(orchestrated),
        approved_tests=len(approved_items),
        blocked_tests=len(blocked_items),
        retry_policy=request.retry_policy.policy.value,
        configuration_json={
            "concurrency": request.concurrency.model_dump(mode="json"),
            "retry_policy": request.retry_policy.model_dump(mode="json"),
            "stop_on_first_failure": request.stop_on_first_failure,
            "orchestrated_tests": [o.model_dump(mode="json") for o in approved_items],
        },
        blocked_tests_json=[b.model_dump(mode="json") for b in blocked_items],
        error_summary=None
        if execution_ids
        else "All selected tests were blocked by approval or safety validation.",
    )
    db.add(orch)
    db.flush()

    for seq, group in enumerate(batch_groups, start=1):
        db.add(
            ExecutionBatchRecord(
                orchestration_id=orch.id,
                sequence_number=seq,
                status=BatchStatus.PENDING.value,
                execution_ids_json=group,
            )
        )

    db.commit()
    db.refresh(orch)
    return _build_response(db, orch, runner=runner, config=config)


def _execute_single_test(
    execution_id: int,
    session_factory: sessionmaker[Session],
    runner: Any,
    cfg: SandboxConfig,
) -> tuple[int, str, int, int, int]:
    """Execute one TestExecution inside its own isolated SQLAlchemy Session."""
    worker_db = session_factory()
    try:
        resp = start_execution(worker_db, execution_id, runner=runner, config=cfg)
        passed = resp.summary.passed
        failed = resp.summary.failed + resp.summary.errors
        skipped = resp.summary.skipped
        return execution_id, resp.execution_status.value, passed, failed, skipped
    except Exception as exc:
        row = worker_db.get(TestExecution, execution_id)
        if row is not None and row.execution_status not in {
            TestExecutionStatus.COMPLETED.value,
            TestExecutionStatus.CANCELLED.value,
        }:
            row.execution_status = TestExecutionStatus.FAILED.value
            row.error_details = str(exc)
            row.completed_at = _now_utc()
            worker_db.commit()
        return execution_id, TestExecutionStatus.FAILED.value, 0, 1, 0
    finally:
        worker_db.close()


def execute_test_in_batch(
    execution_id: int,
    session_factory: sessionmaker[Session],
    *,
    runner: Any = None,
    config: SandboxConfig | None = None,
) -> tuple[int, str, int, int, int]:
    """Public helper to execute a single TestExecution in an isolated session."""
    cfg = config or load_sandbox_config()
    return _execute_single_test(execution_id, session_factory, runner, cfg)


def execute_next_batch(
    db: Session,
    orch: ExecutionOrchestration,
    batch: ExecutionBatchRecord,
    *,
    session_factory: sessionmaker[Session],
    concurrency_cfg: ExecutionConcurrencyConfig,
    runner: Any,
    cfg: SandboxConfig,
    cancel_event: threading.Event,
) -> ExecutionBatchResult:
    """Execute all TestExecutions in a batch respecting bounded concurrency."""
    batch.status = BatchStatus.RUNNING.value
    batch.started_at = _now_utc()
    db.commit()

    exec_ids = list(batch.execution_ids_json or [])
    mode = ExecutionMode(orch.execution_mode)
    if mode == ExecutionMode.SEQUENTIAL:
        max_workers = 1
    elif mode == ExecutionMode.PARALLEL:
        max_workers = min(concurrency_cfg.max_concurrency, max(1, len(exec_ids)))
    else:
        max_workers = (
            min(concurrency_cfg.max_concurrency, max(1, len(exec_ids)))
            if concurrency_cfg.concurrent_within_batch
            else 1
        )

    success_count = 0
    failure_count = 0
    skipped_count = 0
    cancelled_count = 0
    errors: list[str] = []

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(_execute_single_test, eid, session_factory, runner, cfg): eid
            for eid in exec_ids
            if not cancel_event.is_set()
        }
        for fut in as_completed(futures):
            eid, st, p, f, s = fut.result()
            if st == TestExecutionStatus.CANCELLED.value:
                cancelled_count += 1
            elif st in {TestExecutionStatus.FAILED.value, TestExecutionStatus.TIMED_OUT.value} or f > 0:
                failure_count += 1
                errors.append(f"Execution {eid} finished with status={st}, failed={f}.")
            else:
                success_count += 1
            skipped_count += s

    batch.completed_at = _now_utc()
    if cancel_event.is_set():
        batch.status = BatchStatus.CANCELLED.value
    elif failure_count > 0 and success_count == 0:
        batch.status = BatchStatus.FAILED.value
    else:
        batch.status = BatchStatus.COMPLETED.value

    batch_res = ExecutionBatchResult(
        success_count=success_count,
        failure_count=failure_count,
        skipped_count=skipped_count,
        cancelled_count=cancelled_count,
        error_summary="; ".join(errors) if errors else None,
    )
    batch.result_summary_json = batch_res.model_dump(mode="json")
    db.commit()
    return batch_res


def update_orchestration_progress(
    db: Session,
    orch: ExecutionOrchestration,
) -> ExecutionProgress:
    """Compute and persist orchestration progress strictly from persisted TestExecution rows."""
    cfg_json = orch.configuration_json or {}
    orch_tests = list(cfg_json.get("orchestrated_tests") or [])
    exec_ids = [int(t["execution_id"]) for t in orch_tests if t.get("execution_id") is not None]

    # Include any retry executions recorded in batches
    batches = list(
        db.execute(
            select(ExecutionBatchRecord)
            .where(ExecutionBatchRecord.orchestration_id == orch.id)
            .order_by(ExecutionBatchRecord.sequence_number.asc())
        )
        .scalars()
        .all()
    )
    all_exec_ids = list(dict.fromkeys(exec_ids + [eid for b in batches for eid in (b.execution_ids_json or [])]))

    rows = (
        list(
            db.execute(select(TestExecution).where(TestExecution.id.in_(all_exec_ids)))
            .scalars()
            .all()
        )
        if all_exec_ids
        else []
    )

    pending = 0
    running = 0
    completed = 0
    passed = 0
    failed = 0
    skipped = 0
    cancelled = 0

    for r in rows:
        st = TestExecutionStatus(r.execution_status)
        if st in {TestExecutionStatus.PENDING, TestExecutionStatus.APPROVED, TestExecutionStatus.QUEUED}:
            pending += 1
        elif st in {TestExecutionStatus.PREPARING, TestExecutionStatus.RUNNING}:
            running += 1
        elif st == TestExecutionStatus.CANCELLED:
            cancelled += 1
            completed += 1
        elif st in {TestExecutionStatus.FAILED, TestExecutionStatus.TIMED_OUT}:
            failed += 1
            completed += 1
        elif st == TestExecutionStatus.COMPLETED:
            completed += 1
            summ = r.execution_summary_json or {}
            f_cnt = int(summ.get("failed", 0) or 0) + int(summ.get("errors", 0) or 0)
            p_cnt = int(summ.get("passed", 0) or 0)
            s_cnt = int(summ.get("skipped", 0) or 0)
            if f_cnt > 0:
                failed += 1
            else:
                passed += 1
            skipped += s_cnt

    denom = len(all_exec_ids)
    pct = round((completed / denom) * 100.0, 2) if denom > 0 else 0.0

    current_batch = next((b.sequence_number for b in batches if b.status == BatchStatus.RUNNING.value), None)
    orch.completed_tests = completed
    orch.passed_tests = passed
    orch.failed_tests = failed
    orch.skipped_tests = skipped
    orch.cancelled_tests = cancelled
    orch.progress_percentage = pct
    db.flush()

    elapsed: float | None = None
    if orch.started_at is not None:
        start_ts = (
            orch.started_at
            if orch.started_at.tzinfo is not None
            else orch.started_at.replace(tzinfo=timezone.utc)
        )
        raw_end = orch.completed_at or _now_utc()
        end_ts = (
            raw_end
            if raw_end.tzinfo is not None
            else raw_end.replace(tzinfo=timezone.utc)
        )
        elapsed = round(max(0.0, (end_ts - start_ts).total_seconds()), 4)

    return ExecutionProgress(
        orchestration_id=orch.id,
        status=OrchestrationStatus(orch.orchestration_status),
        total_tests=orch.total_tests,
        approved_tests=orch.approved_tests,
        blocked_tests=orch.blocked_tests,
        pending_tests=pending,
        running_tests=running,
        completed_tests=completed,
        passed_tests=passed,
        failed_tests=failed,
        skipped_tests=skipped,
        cancelled_tests=cancelled,
        current_batch=current_batch,
        progress_percentage=pct,
        started_at=orch.started_at,
        completed_at=orch.completed_at,
        elapsed_duration_seconds=elapsed,
    )


def start_orchestration(
    db: Session,
    orchestration_id: int,
    *,
    session_factory: sessionmaker[Session] | None = None,
    runner: Any = None,
    config: SandboxConfig | None = None,
) -> ExecutionOrchestrationResponse:
    """Start orchestration batches after verifying Docker sandbox readiness."""
    orch = db.get(ExecutionOrchestration, orchestration_id)
    if orch is None:
        raise OrchestrationNotFoundError(f"Orchestration {orchestration_id} was not found.")

    cfg = config or load_sandbox_config()
    readiness = check_sandbox_readiness(runner=runner, config=cfg)
    if not readiness.ready:
        raise OrchestrationSandboxUnavailableError(
            f"Docker sandbox is not ready: {readiness.detail}"
        )

    if orch.approved_tests == 0:
        raise OrchestrationValidationError(
            f"Orchestration {orchestration_id} has 0 approved tests to run."
        )

    cfg_json = orch.configuration_json or {}
    conc_cfg = ExecutionConcurrencyConfig.model_validate(cfg_json.get("concurrency") or {})
    stop_on_first = bool(cfg_json.get("stop_on_first_failure", False))

    if session_factory is None:
        session_factory = sessionmaker(autocommit=False, autoflush=False, bind=db.get_bind())

    cancel_event = threading.Event()
    with _ORCH_LOCK:
        _ORCH_CANCEL_EVENTS[orchestration_id] = cancel_event

    orch.orchestration_status = OrchestrationStatus.RUNNING.value
    orch.started_at = orch.started_at or _now_utc()
    db.commit()

    started_mono = time.monotonic()
    stopped_early = False

    try:
        batches = list(
            db.execute(
                select(ExecutionBatchRecord)
                .where(ExecutionBatchRecord.orchestration_id == orchestration_id)
                .order_by(ExecutionBatchRecord.sequence_number.asc())
            )
            .scalars()
            .all()
        )
        for batch in batches:
            if batch.status != BatchStatus.PENDING.value:
                continue
            if cancel_event.is_set() or stopped_early:
                batch.status = BatchStatus.SKIPPED.value
                db.commit()
                continue
            if (time.monotonic() - started_mono) >= conc_cfg.max_total_execution_seconds:
                stopped_early = True
                batch.status = BatchStatus.SKIPPED.value
                orch.error_summary = (
                    f"Exceeded max_total_execution_seconds={conc_cfg.max_total_execution_seconds}."
                )
                db.commit()
                continue

            res = execute_next_batch(
                db,
                orch,
                batch,
                session_factory=session_factory,
                concurrency_cfg=conc_cfg,
                runner=runner,
                cfg=cfg,
                cancel_event=cancel_event,
            )
            update_orchestration_progress(db, orch)
            db.commit()

            if stop_on_first and res.failure_count > 0:
                stopped_early = True

        progress = update_orchestration_progress(db, orch)
        orch.completed_at = _now_utc()
        if cancel_event.is_set():
            orch.orchestration_status = OrchestrationStatus.CANCELLED.value
        elif orch.blocked_tests > 0 or stopped_early or (progress.failed_tests > 0 and progress.passed_tests > 0):
            orch.orchestration_status = OrchestrationStatus.PARTIALLY_COMPLETED.value
        elif progress.failed_tests > 0 and progress.passed_tests == 0:
            orch.orchestration_status = OrchestrationStatus.FAILED.value
        else:
            orch.orchestration_status = OrchestrationStatus.COMPLETED.value
        db.commit()
        db.refresh(orch)
        return _build_response(db, orch, runner=runner, config=cfg)
    finally:
        with _ORCH_LOCK:
            _ORCH_CANCEL_EVENTS.pop(orchestration_id, None)


def cancel_orchestration(
    db: Session,
    orchestration_id: int,
    *,
    reason: str | None = None,
    runner: Any = None,
    config: SandboxConfig | None = None,
) -> ExecutionCancellationResponse:
    """Idempotently cancel pending/running executions and preserve completed results."""
    orch = db.get(ExecutionOrchestration, orchestration_id)
    if orch is None:
        raise OrchestrationNotFoundError(f"Orchestration {orchestration_id} was not found.")

    with _ORCH_LOCK:
        ev = _ORCH_CANCEL_EVENTS.get(orchestration_id)
        if ev is not None:
            ev.set()

    batches = list(
        db.execute(
            select(ExecutionBatchRecord).where(ExecutionBatchRecord.orchestration_id == orchestration_id)
        )
        .scalars()
        .all()
    )
    cancelled_count = 0
    preserved_completed = 0

    for batch in batches:
        if batch.status == BatchStatus.PENDING.value:
            batch.status = BatchStatus.CANCELLED.value
        for eid in batch.execution_ids_json or []:
            row = db.get(TestExecution, eid)
            if row is None:
                continue
            if row.execution_status in {
                TestExecutionStatus.PENDING.value,
                TestExecutionStatus.QUEUED.value,
                TestExecutionStatus.RUNNING.value,
            }:
                cancel_execution(
                    db,
                    eid,
                    reason=reason or f"Orchestration {orchestration_id} cancelled.",
                    runner=runner,
                    config=config,
                )
                cancelled_count += 1
            elif row.execution_status == TestExecutionStatus.COMPLETED.value:
                preserved_completed += 1

    orch.orchestration_status = OrchestrationStatus.CANCELLED.value
    orch.completed_at = orch.completed_at or _now_utc()
    update_orchestration_progress(db, orch)
    db.commit()

    return ExecutionCancellationResponse(
        orchestration_id=orchestration_id,
        status=OrchestrationStatus.CANCELLED,
        cancelled_executions=cancelled_count,
        preserved_completed_executions=preserved_completed,
        message=reason or "Orchestration cancelled; completed execution records preserved.",
    )


def retry_failed_tests(
    db: Session,
    orchestration_id: int,
    *,
    session_factory: sessionmaker[Session] | None = None,
    runner: Any = None,
    config: SandboxConfig | None = None,
) -> ExecutionOrchestrationResponse:
    """Create and run controlled retries for eligible failed executions without overwriting history."""
    orch = db.get(ExecutionOrchestration, orchestration_id)
    if orch is None:
        raise OrchestrationNotFoundError(f"Orchestration {orchestration_id} was not found.")

    cfg_json = orch.configuration_json or {}
    retry_cfg = ExecutionRetryPolicy.model_validate(cfg_json.get("retry_policy") or {})
    if retry_cfg.policy == RetryPolicy.NONE or retry_cfg.max_retries <= 0:
        raise OrchestrationRetryError("Retry policy is NONE or max_retries=0.")

    batches = list(
        db.execute(
            select(ExecutionBatchRecord)
            .where(ExecutionBatchRecord.orchestration_id == orchestration_id)
            .order_by(ExecutionBatchRecord.sequence_number.asc())
        )
        .scalars()
        .all()
    )
    all_eids = [eid for b in batches for eid in (b.execution_ids_json or [])]
    rows = list(
        db.execute(select(TestExecution).where(TestExecution.id.in_(all_eids))).scalars().all()
    )
    already_retried_ids = {r.parent_execution_id for r in rows if r.parent_execution_id is not None}

    new_retry_ids: list[int] = []
    for row in rows:
        if row.id in already_retried_ids:
            continue
        if row.execution_status == TestExecutionStatus.CANCELLED.value:
            continue
        if row.retry_attempt >= retry_cfg.max_retries:
            continue

        summ = row.execution_summary_json or {}
        is_failed = (
            row.execution_status in {TestExecutionStatus.FAILED.value, TestExecutionStatus.TIMED_OUT.value}
            or int(summ.get("failed", 0) or 0) > 0
            or int(summ.get("errors", 0) or 0) > 0
        )
        if not is_failed:
            continue

        err_lower = (row.error_details or "").lower()
        if any(tok in err_lower for tok in ("approval", "safety", "rejected_unsafe", "invalid")):
            continue

        if retry_cfg.policy == RetryPolicy.RETRY_TRANSIENT_ONLY:
            is_transient = bool(row.timed_out) or any(
                tok in err_lower for tok in ("timed out", "docker", "daemon", "transient")
            )
            if not is_transient:
                continue

        retry_exec = create_execution_request(
            db,
            row.analysis_id,
            TestExecutionRequest(
                generated_code_ids=list(row.selected_code_ids_json or []),
                explicit_approval=True,
                approved_by=row.approved_by,
                review_acknowledged=True,
                timeout_seconds=row.timeout_seconds,
                max_test_count=row.max_test_count,
            ),
        )
        retry_row = db.get(TestExecution, retry_exec.execution_id)
        assert retry_row is not None
        retry_row.parent_execution_id = row.id
        retry_row.retry_attempt = row.retry_attempt + 1
        retry_row.retry_reason = f"Retry ({retry_cfg.policy.value}) after status={row.execution_status}"
        db.commit()
        new_retry_ids.append(retry_row.id)

    if not new_retry_ids:
        raise OrchestrationRetryError("No eligible failed executions qualified for retry.")

    next_seq = (batches[-1].sequence_number + 1) if batches else 1
    retry_batch = ExecutionBatchRecord(
        orchestration_id=orch.id,
        sequence_number=next_seq,
        status=BatchStatus.PENDING.value,
        execution_ids_json=new_retry_ids,
    )
    db.add(retry_batch)
    db.commit()

    cfg = config or load_sandbox_config()
    readiness = check_sandbox_readiness(runner=runner, config=cfg)
    if readiness.ready:
        if session_factory is None:
            session_factory = sessionmaker(autocommit=False, autoflush=False, bind=db.get_bind())
        conc_cfg = ExecutionConcurrencyConfig.model_validate(cfg_json.get("concurrency") or {})
        execute_next_batch(
            db,
            orch,
            retry_batch,
            session_factory=session_factory,
            concurrency_cfg=conc_cfg,
            runner=runner,
            cfg=cfg,
            cancel_event=threading.Event(),
        )
        update_orchestration_progress(db, orch)
        db.commit()

    db.refresh(orch)
    return _build_response(db, orch, runner=runner, config=cfg)


def _build_response(
    db: Session,
    orch: ExecutionOrchestration,
    *,
    runner: Any = None,
    config: SandboxConfig | None = None,
) -> ExecutionOrchestrationResponse:
    cfg_json = orch.configuration_json or {}
    conc = ExecutionConcurrencyConfig.model_validate(cfg_json.get("concurrency") or {})
    retry = ExecutionRetryPolicy.model_validate(cfg_json.get("retry_policy") or {})
    stop_on_first = bool(cfg_json.get("stop_on_first_failure", False))
    orch_tests = [OrchestratedTest.model_validate(t) for t in (cfg_json.get("orchestrated_tests") or [])]
    blocked = [OrchestratedTest.model_validate(b) for b in (orch.blocked_tests_json or [])]

    batch_rows = list(
        db.execute(
            select(ExecutionBatchRecord)
            .where(ExecutionBatchRecord.orchestration_id == orch.id)
            .order_by(ExecutionBatchRecord.sequence_number.asc())
        )
        .scalars()
        .all()
    )
    batches = []
    for b in batch_rows:
        rsum = b.result_summary_json or {}
        batches.append(
            ExecutionBatch(
                batch_id=b.id,
                orchestration_id=b.orchestration_id,
                sequence_number=b.sequence_number,
                execution_ids=list(b.execution_ids_json or []),
                status=BatchStatus(b.status),
                started_at=b.started_at,
                completed_at=b.completed_at,
                success_count=int(rsum.get("success_count", 0) or 0),
                failure_count=int(rsum.get("failure_count", 0) or 0),
                skipped_count=int(rsum.get("skipped_count", 0) or 0),
                error_summary=rsum.get("error_summary"),
            )
        )

    progress = update_orchestration_progress(db, orch)
    readiness: SandboxHealthStatus = check_sandbox_readiness(runner=runner, config=config)
    return ExecutionOrchestrationResponse(
        orchestration_id=orch.id,
        analysis_id=orch.analysis_id,
        regression_plan_id=orch.regression_plan_id,
        execution_mode=ExecutionMode(orch.execution_mode),
        status=OrchestrationStatus(orch.orchestration_status),
        concurrency=conc,
        retry_policy=retry,
        stop_on_first_failure=stop_on_first,
        progress=progress,
        orchestrated_tests=orch_tests,
        blocked_tests=blocked,
        batches=batches,
        sandbox_ready=readiness.ready,
        sandbox_detail=readiness.detail,
        error_summary=orch.error_summary,
        created_at=orch.created_at,
    )


def get_orchestration_by_id(
    db: Session,
    orchestration_id: int,
    *,
    runner: Any = None,
    config: SandboxConfig | None = None,
) -> ExecutionOrchestrationResponse:
    orch = db.get(ExecutionOrchestration, orchestration_id)
    if orch is None:
        raise OrchestrationNotFoundError(f"Orchestration {orchestration_id} was not found.")
    return _build_response(db, orch, runner=runner, config=config)


def get_orchestration_status(db: Session, orchestration_id: int) -> ExecutionProgress:
    orch = db.get(ExecutionOrchestration, orchestration_id)
    if orch is None:
        raise OrchestrationNotFoundError(f"Orchestration {orchestration_id} was not found.")
    return update_orchestration_progress(db, orch)


def aggregate_execution_results(
    db: Session,
    orchestration_id: int,
    *,
    runner: Any = None,
    config: SandboxConfig | None = None,
) -> ExecutionOrchestrationSummary:
    resp = get_orchestration_by_id(db, orchestration_id, runner=runner, config=config)
    fail_summaries = [b.error_summary for b in resp.batches if b.error_summary]
    return ExecutionOrchestrationSummary(
        orchestration_id=resp.orchestration_id,
        execution_mode=resp.execution_mode,
        status=resp.status,
        progress=resp.progress,
        retry_policy=resp.retry_policy.policy,
        retries_triggered=max(0, len(resp.batches) - 1) if resp.retry_policy.policy != RetryPolicy.NONE else 0,
        sandbox_ready=resp.sandbox_ready,
        sandbox_detail=resp.sandbox_detail,
        failure_summaries=fail_summaries,
    )


def list_orchestrations_for_analysis(
    db: Session,
    analysis_id: int,
    *,
    limit: int = 50,
    offset: int = 0,
) -> ExecutionOrchestrationListResponse:
    total = int(
        db.execute(
            select(func.count(ExecutionOrchestration.id)).where(
                ExecutionOrchestration.analysis_id == analysis_id
            )
        ).scalar_one()
        or 0
    )
    rows = list(
        db.execute(
            select(ExecutionOrchestration)
            .where(ExecutionOrchestration.analysis_id == analysis_id)
            .order_by(ExecutionOrchestration.id.desc())
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return ExecutionOrchestrationListResponse(
        analysis_id=analysis_id,
        total=total,
        items=[_build_response(db, r) for r in rows],
    )
