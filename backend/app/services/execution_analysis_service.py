"""Execution Results Analysis service: deterministic analysis, bounded LLM merge, and persistence."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.context import AnalysisContext
from app.db.models import AnalysisReport, GeneratedTestCodeRecord, TestExecution, TestResult
from app.schemas.execution_analysis import (
    ConfidenceLevel,
    ExecutionAnalysisInput,
    ExecutionAnalysisOutput,
    ExecutionRecommendation,
    ExecutionReport,
    ExecutionReportListResponse,
    FailureCategory,
    TestFailureAnalysis,
)
from app.services.execution_change_correlation_service import correlate_failure_with_changes
from app.services.execution_output_parser import parse_execution_output
from app.services.failure_classification_service import classify_failure
from app.services.root_cause_service import generate_root_cause_hypotheses


class ExecutionReportNotFoundError(Exception):
    """Raised when an ExecutionAnalysisReport / AnalysisReport is not found."""


class _LLMAnalysisOverlay(BaseModel):
    """Strict schema for optional LLM narrative & recommendation enrichment."""

    executive_summary: str = Field(..., min_length=1)
    additional_recommendations: list[str] = Field(default_factory=list)
    referenced_files: list[str] = Field(default_factory=list)
    referenced_failure_ids: list[str] = Field(default_factory=list)
    referenced_hypothesis_ids: list[str] = Field(default_factory=list)


def _reconstruct_execution_and_results(
    context: AnalysisContext,
    execution_id: int,
) -> tuple[TestExecution, list[TestResult], dict[str, GeneratedTestCodeRecord]]:
    """Build lightweight ORM instances from context.execution_metadata (read-only, never persisted)."""
    exec_list = list(context.execution_metadata.get("test_executions") or [])
    exec_dict = next((e for e in exec_list if int(e.get("id", -1)) == execution_id), None)
    if exec_dict is None:
        raise ValueError(f"Test execution {execution_id} was not found in AnalysisContext for analysis {context.analysis_id}.")

    def _dt(val: Any) -> datetime | None:
        if isinstance(val, datetime):
            return val
        if isinstance(val, str) and val:
            try:
                return datetime.fromisoformat(val)
            except ValueError:
                return None
        return None

    execution = TestExecution(
        id=int(exec_dict["id"]),
        analysis_id=int(exec_dict.get("analysis_id", context.analysis_id)),
        execution_status=str(exec_dict.get("execution_status") or "pending"),
        started_at=_dt(exec_dict.get("started_at")),
        completed_at=_dt(exec_dict.get("completed_at")),
        selected_code_ids_json=list(exec_dict.get("selected_code_ids_json") or []),
        timeout_seconds=int(exec_dict.get("timeout_seconds") or 60),
        execution_summary_json=exec_dict.get("execution_summary_json"),
        error_details=exec_dict.get("error_details"),
        exit_code=exec_dict.get("exit_code"),
        stdout=exec_dict.get("stdout"),
        stderr=exec_dict.get("stderr"),
        output_truncated=bool(exec_dict.get("output_truncated", False)),
        timed_out=bool(exec_dict.get("timed_out", False)),
    )

    results_by_exec = dict(context.execution_metadata.get("test_results_by_execution") or {})
    raw_results = list(results_by_exec.get(str(execution_id)) or results_by_exec.get(execution_id) or [])
    test_results = [
        TestResult(
            id=int(r.get("id", 0)),
            execution_id=execution_id,
            test_name=str(r.get("test_name") or ""),
            status=str(r.get("status") or ""),
            output=r.get("output"),
            error_message=r.get("error_message"),
            sanitized_traceback=r.get("sanitized_traceback"),
            code_identifier=r.get("code_identifier"),
            duration=r.get("duration"),
        )
        for r in raw_results
    ]

    artifacts_raw = list(context.execution_metadata.get("generated_test_codes") or [])
    artifacts_by_code_id: dict[str, GeneratedTestCodeRecord] = {}
    for a in artifacts_raw:
        cid = str(a.get("code_identifier") or "")
        if cid:
            artifacts_by_code_id[cid] = GeneratedTestCodeRecord(
                analysis_id=int(a.get("analysis_id", context.analysis_id)),
                code_identifier=cid,
                test_case_id=str(a.get("test_case_id") or ""),
                file_name=str(a.get("file_name") or "test_generated.py"),
                source_code=str(a.get("source_code") or ""),
                generation_status=str(a.get("generation_status") or "needs_review"),
                generation_mode=str(a.get("generation_mode") or "deterministic_fallback"),
                human_review_required=bool(a.get("human_review_required", True)),
                metadata_json=a.get("metadata_json"),
            )

    return execution, test_results, artifacts_by_code_id


def _build_recommendations(
    failure_analyses: list[TestFailureAnalysis],
    *,
    parsing_uncertain: bool,
) -> list[ExecutionRecommendation]:
    recs: list[ExecutionRecommendation] = []
    if not failure_analyses:
        recs.append(
            ExecutionRecommendation(
                recommendation_id="rec_1",
                category="human_review",
                priority="LOW",
                title="No test failures detected",
                description="All recorded tests passed or were skipped; perform standard human review before merging.",
                human_review_required=False,
            )
        )
        return recs

    env_failures = [
        fa for fa in failure_analyses
        if fa.failure_category in {FailureCategory.ENVIRONMENT_ERROR, FailureCategory.TIMEOUT}
    ]
    if env_failures:
        recs.append(
            ExecutionRecommendation(
                recommendation_id=f"rec_{len(recs) + 1}",
                category="environment_remediation",
                priority="HIGH",
                title="Remediate Docker sandbox environment or timeout limits",
                description="Verify Docker daemon readiness, local sandbox image availability, and execution timeout configuration.",
                related_failure_ids=[f.failure_id for f in env_failures],
                human_review_required=True,
            )
        )

    code_failures = [fa for fa in failure_analyses if not fa.is_infrastructure_failure]
    if code_failures:
        rel_files = sorted({fp for fa in code_failures for fp in fa.related_files})
        recs.append(
            ExecutionRecommendation(
                recommendation_id=f"rec_{len(recs) + 1}",
                category="debugging",
                priority="HIGH",
                title="Investigate failing test assertions and correlated changes",
                description="Review sanitized tracebacks and compare failing test expectations against recent diffs.",
                related_files=rel_files,
                related_failure_ids=[f.failure_id for f in code_failures],
                human_review_required=True,
            )
        )
        if rel_files:
            recs.append(
                ExecutionRecommendation(
                    recommendation_id=f"rec_{len(recs) + 1}",
                    category="regression_area",
                    priority="MEDIUM",
                    title="Inspect correlated changed components for regressions",
                    description=f"Prioritize manual inspection of {rel_files} and downstream dependents.",
                    related_files=rel_files,
                    related_failure_ids=[f.failure_id for f in code_failures],
                    human_review_required=True,
                )
            )

    if parsing_uncertain:
        recs.append(
            ExecutionRecommendation(
                recommendation_id=f"rec_{len(recs) + 1}",
                category="human_review",
                priority="MEDIUM",
                title="Review raw execution logs due to truncated or incomplete output",
                description="Automated output parsing encountered truncation or missing summary lines; inspect raw stdout/stderr.",
                human_review_required=True,
            )
        )

    return recs


def build_deterministic_execution_analysis(
    context: AnalysisContext,
    task_input: ExecutionAnalysisInput,
) -> ExecutionAnalysisOutput:
    """Deterministically analyze persisted execution results, classify failures, and correlate changes."""
    execution, test_results, artifacts_by_code_id = _reconstruct_execution_and_results(
        context, task_input.execution_id
    )
    parsed = parse_execution_output(execution, test_results)

    failure_analyses: list[TestFailureAnalysis] = []
    correlations = []
    all_evidence_refs: list[str] = []

    for idx, raw_fail in enumerate(parsed.raw_failures[: task_input.max_failures], start=1):
        fid = f"fail_{idx}"
        category, rationale = classify_failure(
            raw_fail,
            timed_out=bool(execution.timed_out),
            execution_status=execution.execution_status,
        )
        corr, ev_items, rel_files, rel_symbols = correlate_failure_with_changes(
            failure_id=fid,
            item=raw_fail,
            artifacts_by_code_id=artifacts_by_code_id,
            context=context,
        )
        correlations.append(corr)
        for ref in corr.evidence_references:
            if ref not in all_evidence_refs:
                all_evidence_refs.append(ref)

        failure_analyses.append(
            TestFailureAnalysis(
                failure_id=fid,
                test_identifier=raw_fail.test_identifier,
                code_artifact_id=raw_fail.code_artifact_id,
                is_infrastructure_failure=raw_fail.is_infrastructure_failure,
                failure_message=raw_fail.failure_message,
                sanitized_traceback=raw_fail.sanitized_traceback,
                failure_category=category,
                classification_rationale=rationale,
                related_files=rel_files,
                related_symbols=rel_symbols,
                evidence_references=corr.evidence_references,
                evidence_items=ev_items,
                confidence_score=corr.confidence_score if not raw_fail.is_infrastructure_failure else 65.0,
                confidence_level=corr.confidence_level if not raw_fail.is_infrastructure_failure else ConfidenceLevel.MEDIUM,
                root_cause_hypotheses=[],
                human_review_required=True,
            )
        )

    hypotheses = generate_root_cause_hypotheses(
        failure_analyses=failure_analyses,
        correlations=correlations,
        quality_summary=parsed.quality_summary,
        context=context,
    )
    hyp_by_fail: dict[str, list] = {}
    for h in hypotheses:
        for fid in h.related_failure_ids:
            hyp_by_fail.setdefault(fid, []).append(h)
    for fa in failure_analyses:
        fa.root_cause_hypotheses = hyp_by_fail.get(fa.failure_id, [])

    recommendations = _build_recommendations(
        failure_analyses,
        parsing_uncertain=parsed.quality_summary.parsing_uncertain,
    )

    qs = parsed.quality_summary
    if failure_analyses:
        overall_conf = round(
            sum(fa.confidence_score for fa in failure_analyses) / len(failure_analyses), 2
        )
    elif qs.total_tests > 0 and not qs.parsing_uncertain:
        overall_conf = 90.0
    else:
        overall_conf = 40.0

    conf_level = (
        ConfidenceLevel.HIGH
        if overall_conf >= 75.0
        else ConfidenceLevel.MEDIUM
        if overall_conf >= 50.0
        else ConfidenceLevel.LOW
        if overall_conf >= 25.0
        else ConfidenceLevel.INSUFFICIENT
    )

    summary_text = (
        f"Execution {execution.id} ({execution.execution_status}): "
        f"{qs.passed} passed, {qs.failed} failed, {qs.skipped} skipped, {qs.errors} errors; "
        f"identified {len(failure_analyses)} failure(s) and {len(hypotheses)} hypothesis(es)."
    )

    limitations = list(qs.uncertainty_notes)
    limitations.append(
        "Root cause hypotheses are inferred from execution output and change correlation; human review is required to confirm root causes."
    )

    return ExecutionAnalysisOutput(
        executive_summary=summary_text,
        analysis_mode="deterministic_fallback",
        quality_summary=qs,
        passed_tests=parsed.passed_tests if task_input.include_passed_tests else [],
        skipped_tests=parsed.skipped_tests,
        failure_analyses=failure_analyses,
        change_correlations=correlations,
        root_cause_hypotheses=hypotheses,
        recommendations=recommendations,
        evidence_references=all_evidence_refs,
        confidence_score=overall_conf,
        confidence_level=conf_level,
        human_review_required=bool(failure_analyses) or qs.parsing_uncertain,
        limitations=limitations,
    )


def build_execution_analysis_prompt(
    context: AnalysisContext,
    deterministic: ExecutionAnalysisOutput,
) -> str:
    """Build bounded prompt (max 10 failures, 10 changed components, 10 impact findings, 5 hypotheses)."""
    payload = {
        "analysis_id": context.analysis_id,
        "execution_summary": deterministic.quality_summary.model_dump(mode="json"),
        "failures": [
            {
                "failure_id": f.failure_id,
                "test_identifier": f.test_identifier,
                "failure_category": f.failure_category.value,
                "failure_message": f.failure_message[:300],
                "related_files": f.related_files,
            }
            for f in deterministic.failure_analyses[:10]
        ],
        "changed_files": [cf.get("file_path") for cf in context.changed_files[:10]],
        "impact_findings": [
            {"id": i.get("id"), "affected_file_path": i.get("affected_file_path")}
            for i in context.impact_findings[:10]
        ],
        "hypotheses": [
            {"hypothesis_id": h.hypothesis_id, "description": h.description}
            for h in deterministic.root_cause_hypotheses[:5]
        ],
    }
    return (
        "Summarize the test execution results and provide actionable recommendations strictly as JSON "
        "matching {\"executive_summary\": str, \"additional_recommendations\": [str], "
        "\"referenced_files\": [str], \"referenced_failure_ids\": [str], \"referenced_hypothesis_ids\": [str]}.\n"
        "Never fabricate files, failure IDs, or confirmed root causes.\n"
        f"Context:\n{json.dumps(payload)}"
    )


def merge_execution_analysis_llm_or_fallback(
    llm_content: str,
    fallback: ExecutionAnalysisOutput,
    context: AnalysisContext,
) -> tuple[ExecutionAnalysisOutput, list[str]]:
    """Validate LLM JSON overlay strictly; fall back to deterministic output on any unsupported claim."""
    warnings: list[str] = []
    try:
        data = json.loads(llm_content)
        overlay = _LLMAnalysisOverlay.model_validate(data)
    except (json.JSONDecodeError, ValidationError) as exc:
        warnings.append(f"LLM output invalid ({exc}); using deterministic execution analysis fallback.")
        return fallback, warnings

    known_files = {str(cf.get("file_path") or "") for cf in context.changed_files}
    known_files.update(fp for fa in fallback.failure_analyses for fp in fa.related_files)
    known_failure_ids = {fa.failure_id for fa in fallback.failure_analyses}
    known_hyp_ids = {h.hypothesis_id for h in fallback.root_cause_hypotheses}

    if any(fp not in known_files for fp in overlay.referenced_files):
        warnings.append("LLM referenced unknown files; reverted to deterministic execution analysis fallback.")
        return fallback, warnings
    if any(fid not in known_failure_ids for fid in overlay.referenced_failure_ids):
        warnings.append("LLM referenced unknown failure IDs; reverted to deterministic execution analysis fallback.")
        return fallback, warnings
    if any(hid not in known_hyp_ids for hid in overlay.referenced_hypothesis_ids):
        warnings.append("LLM referenced unknown hypothesis IDs; reverted to deterministic execution analysis fallback.")
        return fallback, warnings

    merged_recs = list(fallback.recommendations)
    for extra in overlay.additional_recommendations[:3]:
        if extra.strip():
            merged_recs.append(
                ExecutionRecommendation(
                    recommendation_id=f"rec_{len(merged_recs) + 1}",
                    category="human_review",
                    priority="MEDIUM",
                    title="AI-assisted investigation note",
                    description=extra.strip()[:500],
                    human_review_required=True,
                )
            )

    updated = fallback.model_copy(
        update={
            "executive_summary": overlay.executive_summary,
            "analysis_mode": "ai_assisted",
            "recommendations": merged_recs,
        }
    )
    return updated, warnings


def _row_to_report(row: AnalysisReport) -> ExecutionReport:
    output = ExecutionAnalysisOutput.model_validate(row.report_json)
    return ExecutionReport(
        report_id=row.id,
        analysis_id=row.analysis_id,
        execution_id=row.execution_id,
        agent_execution_id=row.agent_execution_id,
        analysis_mode=row.analysis_mode,
        human_review_required=bool(row.human_review_required),
        summary=row.summary,
        created_at=row.created_at,
        output=output,
    )


def get_latest_report_for_execution(db: Session, execution_id: int) -> ExecutionReport:
    """Return latest persisted ExecutionReport for execution_id."""
    if db.get(TestExecution, execution_id) is None:
        raise ExecutionReportNotFoundError(f"Test execution {execution_id} was not found.")
    row = db.execute(
        select(AnalysisReport)
        .where(
            AnalysisReport.execution_id == execution_id,
            AnalysisReport.report_type == "execution_analysis",
        )
        .order_by(AnalysisReport.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if row is None:
        raise ExecutionReportNotFoundError(
            f"No execution analysis report found for execution {execution_id}."
        )
    return _row_to_report(row)


def list_execution_reports_for_analysis(
    db: Session,
    analysis_id: int,
    *,
    limit: int = 50,
    offset: int = 0,
) -> ExecutionReportListResponse:
    """Return paginated execution reports for an analysis."""
    total = int(
        db.execute(
            select(func.count(AnalysisReport.id)).where(
                AnalysisReport.analysis_id == analysis_id,
                AnalysisReport.report_type == "execution_analysis",
            )
        ).scalar_one()
        or 0
    )
    rows = list(
        db.execute(
            select(AnalysisReport)
            .where(
                AnalysisReport.analysis_id == analysis_id,
                AnalysisReport.report_type == "execution_analysis",
            )
            .order_by(AnalysisReport.id.desc())
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return ExecutionReportListResponse(
        analysis_id=analysis_id,
        total=total,
        items=[_row_to_report(r) for r in rows],
    )


def get_execution_report_by_id(db: Session, report_id: int) -> ExecutionReport:
    """Return a single persisted execution report by report_id."""
    row = db.get(AnalysisReport, report_id)
    if row is None or row.report_type != "execution_analysis":
        raise ExecutionReportNotFoundError(f"Execution report {report_id} was not found.")
    return _row_to_report(row)
