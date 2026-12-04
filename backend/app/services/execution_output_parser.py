"""Conservative pytest stdout/stderr and persisted TestResult parser."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from app.db.models import TestExecution, TestResult
from app.schemas.execution_analysis import (
    ExecutionQualitySummary,
    TestPassAnalysis,
    TestSkipAnalysis,
)

_SUMMARY_COUNTS_RE = re.compile(
    r"(?:(?P<passed>\d+)\s+passed)?[, ]*(?:(?P<failed>\d+)\s+failed)?[, ]*(?:(?P<errors>\d+)\s+error[s]?)?[, ]*(?:(?P<skipped>\d+)\s+skipped)?",
    re.IGNORECASE,
)
_FAILED_LINE_RE = re.compile(
    r"^(?P<kind>FAILED|ERROR)\s+(?P<nodeid>\S+?)(?:\s+-\s+(?P<msg>.+))?$",
    re.MULTILINE,
)
_SECTION_HEADER_RE = re.compile(
    r"^_{3,}\s+(?P<header>.+?)\s+_{3,}$",
    re.MULTILINE,
)


@dataclass
class ParsedFailureItem:
    """Single parsed test or infrastructure failure extracted conservatively."""

    test_identifier: str
    code_artifact_id: Optional[str] = None
    failure_message: str = ""
    sanitized_traceback: Optional[str] = None
    is_infrastructure_failure: bool = False
    phase: str = "call"  # call | setup | teardown | collection | infra


@dataclass
class ParsedExecutionOutput:
    """Complete conservative parse of a TestExecution and its TestResult rows."""

    quality_summary: ExecutionQualitySummary
    passed_tests: list[TestPassAnalysis] = field(default_factory=list)
    skipped_tests: list[TestSkipAnalysis] = field(default_factory=list)
    raw_failures: list[ParsedFailureItem] = field(default_factory=list)


def _extract_traceback_blocks(stdout: str) -> dict[str, str]:
    """Map pytest section headers (e.g., 'test_foo' or 'ERROR at setup of test_foo') to excerpts."""
    blocks: dict[str, str] = {}
    matches = list(_SECTION_HEADER_RE.finditer(stdout))
    for idx, match in enumerate(matches):
        header = match.group("header").strip()
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(stdout)
        body = stdout[start:end].strip()
        if body:
            blocks[header] = body[:3000]
    return blocks


def _detect_phase(kind: str, header_or_msg: str) -> str:
    lower = header_or_msg.lower()
    if "collecting" in lower or "collection" in lower:
        return "collection"
    if "at setup of" in lower or "fixture" in lower:
        return "setup"
    if "at teardown of" in lower:
        return "teardown"
    if kind == "ERROR":
        return "setup"
    return "call"


def parse_execution_output(
    execution: TestExecution,
    test_results: list[TestResult],
) -> ParsedExecutionOutput:
    """Parse persisted execution metadata, stdout/stderr, and TestResult rows conservatively."""
    stdout = execution.stdout or ""
    stderr = execution.stderr or ""
    combined = f"{stdout}\n{stderr}".strip()
    summary_json = execution.execution_summary_json or {}

    uncertainty_notes: list[str] = []
    parsing_uncertain = False

    if execution.output_truncated:
        parsing_uncertain = True
        uncertainty_notes.append(
            "Execution stdout/stderr was truncated; failure details or summary counts may be incomplete."
        )

    duration_seconds: float | None = None
    if execution.started_at is not None and execution.completed_at is not None:
        delta = (execution.completed_at - execution.started_at).total_seconds()
        if delta >= 0:
            duration_seconds = round(delta, 4)

    passed_count = int(summary_json.get("passed", 0) or 0)
    failed_count = int(summary_json.get("failed", 0) or 0)
    skipped_count = int(summary_json.get("skipped", 0) or 0)
    error_count = int(summary_json.get("errors", 0) or 0)
    total_tests = int(summary_json.get("total_tests", 0) or 0)

    # Parse pytest summary line if present in stdout/stderr
    found_summary_line = False
    for line in reversed(combined.splitlines()):
        lower = line.lower()
        if any(tok in lower for tok in ("passed", "failed", "error", "skipped")):
            m = _SUMMARY_COUNTS_RE.search(line)
            if m and any(m.group(k) for k in ("passed", "failed", "errors", "skipped")):
                found_summary_line = True
                passed_count = max(passed_count, int(m.group("passed") or 0))
                failed_count = max(failed_count, int(m.group("failed") or 0))
                error_count = max(error_count, int(m.group("errors") or 0))
                skipped_count = max(skipped_count, int(m.group("skipped") or 0))
                break

    total_tests = max(total_tests, passed_count + failed_count + error_count + skipped_count)

    passed_tests: list[TestPassAnalysis] = []
    skipped_tests: list[TestSkipAnalysis] = []
    raw_failures: list[ParsedFailureItem] = []

    tb_blocks = _extract_traceback_blocks(stdout)

    # 1. Start from persisted TestResult rows (confirmed execution facts)
    seen_failed_ids: set[str] = set()
    for tr in test_results:
        status_lower = (tr.status or "").lower()
        if status_lower == "passed":
            passed_tests.append(
                TestPassAnalysis(
                    test_identifier=tr.test_name,
                    code_artifact_id=tr.code_identifier,
                )
            )
        elif status_lower == "skipped":
            skipped_tests.append(
                TestSkipAnalysis(
                    test_identifier=tr.test_name,
                    code_artifact_id=tr.code_identifier,
                    reason=tr.output,
                )
            )
        elif status_lower in {"failed", "error"}:
            seen_failed_ids.add(tr.test_name)
            msg = tr.error_message or tr.output or "Test execution failed."
            phase = _detect_phase(status_lower.upper(), msg)
            raw_failures.append(
                ParsedFailureItem(
                    test_identifier=tr.test_name,
                    code_artifact_id=tr.code_identifier,
                    failure_message=msg,
                    sanitized_traceback=tr.sanitized_traceback,
                    is_infrastructure_failure=False,
                    phase=phase,
                )
            )

    # 2. Supplement with structured FAILED/ERROR lines from pytest output if not already recorded
    for m in _FAILED_LINE_RE.finditer(combined):
        kind = m.group("kind")
        nodeid = m.group("nodeid").strip()
        short_name = nodeid.split("::")[-1]
        if nodeid in seen_failed_ids or short_name in seen_failed_ids:
            continue
        seen_failed_ids.add(nodeid)
        msg = (m.group("msg") or f"{kind} in {nodeid}").strip()
        tb = None
        for hdr, body in tb_blocks.items():
            if short_name in hdr or nodeid in hdr:
                tb = body
                break
        phase = _detect_phase(kind, f"{msg}\n{tb or ''}")
        raw_failures.append(
            ParsedFailureItem(
                test_identifier=nodeid,
                code_artifact_id=None,
                failure_message=msg,
                sanitized_traceback=tb,
                is_infrastructure_failure=False,
                phase=phase,
            )
        )

    # 3. Handle timeout or infrastructure failure recorded on TestExecution
    if execution.timed_out or execution.execution_status == "timed_out":
        if not raw_failures:
            raw_failures.append(
                ParsedFailureItem(
                    test_identifier="sandbox_execution",
                    failure_message=execution.error_details
                    or f"Sandbox execution timed out after {execution.timeout_seconds}s.",
                    sanitized_traceback=stderr[:2000] if stderr else None,
                    is_infrastructure_failure=True,
                    phase="infra",
                )
            )
    elif execution.execution_status == "failed" or execution.error_details:
        if not raw_failures:
            raw_failures.append(
                ParsedFailureItem(
                    test_identifier="sandbox_infrastructure",
                    failure_message=execution.error_details or stderr[:500] or "Sandbox execution failed.",
                    sanitized_traceback=stderr[:2000] if stderr else None,
                    is_infrastructure_failure=True,
                    phase="infra",
                )
            )
    elif (
        (execution.exit_code is not None and execution.exit_code != 0)
        and not raw_failures
    ):
        parsing_uncertain = True
        uncertainty_notes.append(
            "Pytest exited with a non-zero exit code, but individual test identifiers could not be parsed from output."
        )
        raw_failures.append(
            ParsedFailureItem(
                test_identifier="unparsed_pytest_failure",
                failure_message=stderr[:500] or stdout[:500] or f"pytest exited with code {execution.exit_code}",
                sanitized_traceback=combined[:2000] if combined else None,
                is_infrastructure_failure=False,
                phase="call",
            )
        )

    if combined and not found_summary_line and not test_results and execution.execution_status == "completed":
        parsing_uncertain = True
        uncertainty_notes.append(
            "Pytest output did not contain a standard summary line; counts may be incomplete."
        )

    quality_summary = ExecutionQualitySummary(
        execution_id=execution.id,
        execution_status=execution.execution_status,
        total_tests=total_tests,
        passed=passed_count,
        failed=failed_count,
        skipped=skipped_count,
        errors=error_count,
        duration_seconds=duration_seconds,
        exit_code=execution.exit_code,
        timed_out=bool(execution.timed_out),
        output_truncated=bool(execution.output_truncated),
        parsing_uncertain=parsing_uncertain,
        uncertainty_notes=uncertainty_notes,
    )

    return ParsedExecutionOutput(
        quality_summary=quality_summary,
        passed_tests=passed_tests,
        skipped_tests=skipped_tests,
        raw_failures=raw_failures,
    )
