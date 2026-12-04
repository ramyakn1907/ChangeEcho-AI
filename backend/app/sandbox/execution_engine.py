"""Sandbox execution engine coordinating validation, workspace prep, Docker run, and persistence."""

from __future__ import annotations

import re
import threading
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import GeneratedTestCodeRecord, TestExecution, TestResult
from app.sandbox.config import SandboxConfig, load_sandbox_config
from app.sandbox.docker_runner import (
    DockerExecutionInfraError,
    DockerImageMissingError,
    DockerSandboxRunner,
    DockerUnavailableError,
    SandboxRunResult,
)
from app.sandbox.workspace_manager import (
    SandboxWorkspace,
    SandboxWorkspaceError,
    SandboxWorkspaceManager,
)
from app.schemas.test_execution import TestExecutionStatus, TestExecutionSummary
from app.services.test_code_generation_service import validate_python_test_code
from app.services.test_execution_service import (
    InvalidExecutionTransitionError,
    transition_execution_state,
)

_PYTEST_SUMMARY_RE = re.compile(
    r"(?:(?P<passed>\d+)\s+passed)?[, ]*(?:(?P<failed>\d+)\s+failed)?[, ]*(?:(?P<errors>\d+)\s+error[s]?)?[, ]*(?:(?P<skipped>\d+)\s+skipped)?",
    re.IGNORECASE,
)
_PYTEST_FAILED_LINE_RE = re.compile(r"^FAILED\s+\S+::(?P<test_name>[A-Za-z0-9_]+)(?:\s+-\s+(?P<msg>.+))?$", re.MULTILINE)


def parse_pytest_output_conservatively(
    *,
    stdout: str,
    stderr: str,
    exit_code: int,
    expected_test_names: list[str],
    code_id_map: dict[str, str],
) -> tuple[TestExecutionSummary, list[TestResult]]:
    """Conservatively parse pytest output without fabricating individual test outcomes."""
    combined = f"{stdout}\n{stderr}".strip()
    passed = 0
    failed = 0
    errors = 0
    skipped = 0

    for line in reversed(combined.splitlines()):
        if any(k in line.lower() for k in ("passed", "failed", "error", "skipped")):
            m = _PYTEST_SUMMARY_RE.search(line)
            if m and any(m.group(k) for k in ("passed", "failed", "errors", "skipped")):
                passed = int(m.group("passed") or 0)
                failed = int(m.group("failed") or 0)
                errors = int(m.group("errors") or 0)
                skipped = int(m.group("skipped") or 0)
                break

    failed_matches = {
        m.group("test_name"): (m.group("msg") or "Test assertion failed")
        for m in _PYTEST_FAILED_LINE_RE.finditer(combined)
    }

    results: list[TestResult] = []
    if exit_code == 0 and passed > 0 and failed == 0 and errors == 0:
        for tname in expected_test_names:
            results.append(
                TestResult(
                    test_name=tname,
                    status="passed",
                    output=stdout[:2000] if stdout else None,
                    code_identifier=code_id_map.get(tname),
                )
            )
    elif failed_matches:
        for tname in expected_test_names:
            if tname in failed_matches:
                results.append(
                    TestResult(
                        test_name=tname,
                        status="failed",
                        error_message=failed_matches[tname][:1000],
                        sanitized_traceback=stdout[:4000] if stdout else None,
                        code_identifier=code_id_map.get(tname),
                    )
                )
            elif passed > 0:
                results.append(
                    TestResult(
                        test_name=tname,
                        status="passed",
                        code_identifier=code_id_map.get(tname),
                    )
                )
    else:
        # Conservative fallback: do not claim individual pass/fail when output is ambiguous
        suite_status = "passed" if exit_code == 0 else "failed"
        results.append(
            TestResult(
                test_name="pytest_suite",
                status=suite_status,
                output=stdout[:4000] if stdout else None,
                error_message=None if exit_code == 0 else (stderr[:1000] or f"pytest exited with code {exit_code}"),
                sanitized_traceback=stdout[:4000] if exit_code != 0 and stdout else None,
            )
        )

    total_tests = passed + failed + errors + skipped
    if total_tests == 0:
        total_tests = len(expected_test_names)
        if exit_code == 0:
            passed = total_tests
        else:
            failed = max(1, failed)

    summary = TestExecutionSummary(
        total_selected=len(set(code_id_map.values())) or len(results),
        total_tests=total_tests,
        passed=passed,
        failed=failed,
        skipped=skipped,
        errors=errors,
        execution_enabled=True,
        sandbox_mode="docker",
        note="Executed inside isolated Docker sandbox container.",
    )
    return summary, results


class SandboxExecutionEngine:
    """Coordinates isolated Docker sandbox execution for approved & queued TestExecution rows."""

    def __init__(
        self,
        *,
        runner: DockerSandboxRunner | None = None,
        workspace_manager: SandboxWorkspaceManager | None = None,
    ) -> None:
        self.runner = runner or DockerSandboxRunner()
        self.workspace_manager = workspace_manager or SandboxWorkspaceManager()

    def execute(
        self,
        db: Session,
        execution_id: int,
        *,
        config: SandboxConfig | None = None,
        cancel_event: threading.Event | None = None,
    ) -> TestExecution:
        cfg = config or load_sandbox_config()
        row = db.get(TestExecution, execution_id)
        if row is None:
            raise ValueError(f"Test execution {execution_id} was not found.")

        if not row.explicit_approval:
            raise InvalidExecutionTransitionError(
                "Execution request lacks explicit human approval."
            )
        if TestExecutionStatus(row.execution_status) != TestExecutionStatus.QUEUED:
            raise InvalidExecutionTransitionError(
                f"Execution {execution_id} must be in 'queued' state to start, got '{row.execution_status}'."
            )

        selected_ids = list(row.selected_code_ids_json or [])
        artifacts = list(
            db.execute(
                select(GeneratedTestCodeRecord).where(
                    GeneratedTestCodeRecord.analysis_id == row.analysis_id,
                    GeneratedTestCodeRecord.code_identifier.in_(selected_ids),
                )
            )
            .scalars()
            .all()
        )
        if len(artifacts) != len(selected_ids):
            transition_execution_state(
                db,
                row,
                TestExecutionStatus.FAILED,
                reason="One or more selected generated test code artifacts could not be loaded.",
                error_details="Missing or mismatched generated test code artifact.",
            )
            db.commit()
            db.refresh(row)
            return row

        expected_test_names: list[str] = []
        code_id_map: dict[str, str] = {}
        for art in artifacts:
            validation, fn_names, _, _ = validate_python_test_code(art.source_code)
            if not validation.syntax_valid or not validation.static_safe or not fn_names:
                transition_execution_state(
                    db,
                    row,
                    TestExecutionStatus.FAILED,
                    reason=f"Artifact '{art.code_identifier}' failed pre-execution AST safety revalidation.",
                    error_details="Pre-execution safety revalidation failed.",
                )
                db.commit()
                db.refresh(row)
                return row
            for fn in fn_names:
                expected_test_names.append(fn)
                code_id_map[fn] = art.code_identifier

        transition_execution_state(
            db,
            row,
            TestExecutionStatus.PREPARING,
            reason="Preparing isolated temporary workspace for Docker sandbox.",
        )
        db.commit()

        workspace: SandboxWorkspace | None = None
        try:
            workspace = self.workspace_manager.create_workspace(
                execution_id=row.id,
                analysis_id=row.analysis_id,
                artifacts=artifacts,
                config=cfg,
            )

            transition_execution_state(
                db,
                row,
                TestExecutionStatus.RUNNING,
                reason=f"Starting isolated Docker container ({cfg.image_name}).",
            )
            db.commit()

            def _record_container_id(cid: str) -> None:
                row.container_id = cid
                db.commit()

            run_result: SandboxRunResult = self.runner.run_workspace(
                workspace=workspace,
                config=cfg,
                timeout_seconds=row.timeout_seconds,
                cancel_event=cancel_event,
                on_container_created=_record_container_id,
            )

            row.container_id = run_result.container_id
            row.exit_code = run_result.exit_code
            row.stdout = run_result.stdout
            row.stderr = run_result.stderr
            row.output_truncated = run_result.output_truncated
            row.timed_out = run_result.timed_out

            if run_result.cancelled:
                transition_execution_state(
                    db,
                    row,
                    TestExecutionStatus.CANCELLED,
                    reason="Execution cancelled during Docker sandbox run.",
                )
                db.commit()
                db.refresh(row)
                return row

            if run_result.timed_out:
                transition_execution_state(
                    db,
                    row,
                    TestExecutionStatus.TIMED_OUT,
                    reason=f"Sandbox execution exceeded timeout of {row.timeout_seconds}s.",
                    error_details=f"Execution timed out after {row.timeout_seconds}s.",
                )
                db.commit()
                db.refresh(row)
                return row

            exit_code = int(run_result.exit_code if run_result.exit_code is not None else 1)
            summary, result_rows = parse_pytest_output_conservatively(
                stdout=run_result.stdout,
                stderr=run_result.stderr,
                exit_code=exit_code,
                expected_test_names=expected_test_names,
                code_id_map=code_id_map,
            )

            db.execute(delete(TestResult).where(TestResult.execution_id == row.id))
            for rr in result_rows:
                rr.execution_id = row.id
                db.add(rr)
            row.execution_summary_json = summary.model_dump(mode="json")
            db.flush()

            # Exit code 0 or pytest test failure (exit code != 0) completes with persisted test results
            transition_execution_state(
                db,
                row,
                TestExecutionStatus.COMPLETED,
                reason=f"Docker sandbox execution finished with exit code {exit_code}.",
            )
            db.commit()
            db.refresh(row)
            return row

        except (
            SandboxWorkspaceError,
            DockerUnavailableError,
            DockerImageMissingError,
            DockerExecutionInfraError,
        ) as exc:
            transition_execution_state(
                db,
                row,
                TestExecutionStatus.FAILED,
                reason=f"Sandbox infrastructure failure: {exc}",
                error_details=str(exc),
            )
            db.commit()
            db.refresh(row)
            return row
        finally:
            if workspace is not None:
                self.workspace_manager.cleanup_workspace(workspace.workspace_dir)
