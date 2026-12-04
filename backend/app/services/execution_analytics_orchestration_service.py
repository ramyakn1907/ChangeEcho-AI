"""Orchestration, LLM overlay validation, and persistence retrieval for Execution Analytics."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.context import AnalysisContext
from app.db.models import AnalysisReport
from app.schemas.execution_analytics import (
    AnalyticsPeriod,
    AnalyticsReportPersistedResponse,
    ExecutionAnalyticsRecommendation,
    ExecutionAnalyticsRequest,
    ExecutionAnalyticsResponse,
    FlakinessClassification,
    HistoricalExecutionRecord,
    RegressionPattern,
)
from app.services.execution_analytics_service import (
    calculate_execution_duration_metrics,
    calculate_execution_summary,
    calculate_failure_frequency,
    calculate_failure_trends,
    calculate_test_reliability,
    compare_execution_periods,
    get_historical_executions,
)
from app.services.flaky_test_detection_service import detect_flaky_tests
from app.services.regression_pattern_service import detect_regression_patterns


class ExecutionAnalyticsReportNotFoundError(Exception):
    """Raised when an execution analytics report is not found."""


class _AnalyticsLLMOverlay(BaseModel):
    """Strict schema for optional LLM narrative and recommendations."""

    executive_summary: str = Field(..., min_length=1)
    additional_recommendations: list[str] = Field(default_factory=list)
    referenced_test_ids: list[str] = Field(default_factory=list)
    referenced_pattern_ids: list[str] = Field(default_factory=list)


def _records_from_context(context: AnalysisContext) -> list[HistoricalExecutionRecord]:
    raw_execs = list(context.execution_metadata.get("test_executions") or [])
    results_by_exec = dict(context.execution_metadata.get("test_results_by_execution") or {})
    records: list[HistoricalExecutionRecord] = []

    def _dt(val: Any) -> datetime:
        if isinstance(val, datetime):
            return val
        if isinstance(val, str) and val:
            try:
                return datetime.fromisoformat(val)
            except ValueError:
                pass
        return datetime.now()

    for ex in raw_execs:
        eid = int(ex["id"])
        tr_list = list(results_by_exec.get(str(eid)) or results_by_exec.get(eid) or [])
        records.append(
            HistoricalExecutionRecord(
                execution_id=eid,
                analysis_id=int(ex.get("analysis_id", context.analysis_id)),
                repository_id=context.repository_id,
                execution_status=str(ex.get("execution_status") or "pending"),
                timed_out=bool(ex.get("timed_out", False)),
                error_details=ex.get("error_details"),
                created_at=_dt(ex.get("started_at") or ex.get("completed_at")),
                test_results=tr_list,
            )
        )
    return records


def build_analytics_from_records(
    records: list[HistoricalExecutionRecord],
    *,
    request: ExecutionAnalyticsRequest,
    repository_id: int | None = None,
    analysis_id: int | None = None,
    regression_patterns: list[RegressionPattern] | None = None,
) -> ExecutionAnalyticsResponse:
    """Compute complete deterministic analytics from HistoricalExecutionRecord list."""
    summary = calculate_execution_summary(records, period=request.period)
    reliability = calculate_test_reliability(
        records, min_observations=request.min_reliability_observations
    )
    rel_dist = dict(Counter(m.reliability_category.value for m in reliability))
    freq = calculate_failure_frequency(records)
    trend = calculate_failure_trends(records)
    flaky = detect_flaky_tests(records, min_sample_size=request.min_flaky_observations)
    patterns = regression_patterns if regression_patterns is not None else []
    durations = calculate_execution_duration_metrics(records)

    comparison = None
    if len(records) >= 4:
        mid = len(records) // 2
        comparison = compare_execution_periods(
            records[:mid],
            records[mid:],
            baseline_label="earlier_half",
            current_label="recent_half",
        )

    recommendations: list[ExecutionAnalyticsRecommendation] = []
    potential_flaky = [f for f in flaky if f.classification == FlakinessClassification.POTENTIAL_FLAKY]
    if potential_flaky:
        recommendations.append(
            ExecutionAnalyticsRecommendation(
                recommendation_id=f"arec_{len(recommendations) + 1}",
                category="flaky_investigation",
                priority="HIGH",
                title=f"Investigate {len(potential_flaky)} potential flaky test(s)",
                description=(
                    f"Tests {[f.test_identifier for f in potential_flaky[:5]]} showed intermittent pass/fail transitions."
                ),
                evidence_references=[f"flaky:{f.test_identifier}" for f in potential_flaky[:5]],
            )
        )
    if patterns:
        recommendations.append(
            ExecutionAnalyticsRecommendation(
                recommendation_id=f"arec_{len(recommendations) + 1}",
                category="regression_pattern",
                priority="HIGH",
                title=f"Review {len(patterns)} recurring historical failure pattern(s)",
                description="Inspect correlated source components and recent changes for recurring failures.",
                evidence_references=[p.pattern_id for p in patterns[:5]],
            )
        )
    if not recommendations:
        recommendations.append(
            ExecutionAnalyticsRecommendation(
                recommendation_id="arec_1",
                category="monitoring",
                priority="LOW",
                title="Continue collecting historical execution runs",
                description="Insufficient anomalous patterns or sample size for targeted remediation.",
                human_review_required=False,
            )
        )

    ev_refs: list[str] = [f"execution:{r.execution_id}" for r in records[:20]]
    limitations: list[str] = []
    if not records:
        limitations.append("No historical execution records found for the requested scope and filters.")
    if durations.sample_size == 0 and records:
        limitations.append("No execution duration values were recorded; duration metrics are unavailable.")
    limitations.append(
        "Statistical correlations and potential flakiness indicators require human verification and do not prove causation."
    )

    flaky_count = len(potential_flaky)
    exec_summary = (
        f"Analyzed {summary.total_executions} execution(s) across {summary.unique_tests_count} unique test(s): "
        f"pass_rate={summary.pass_rate if summary.pass_rate is not None else 'N/A'}%, "
        f"trend={trend.trend.value}, potential_flaky={flaky_count}, regression_patterns={len(patterns)}."
    )

    return ExecutionAnalyticsResponse(
        executive_summary=exec_summary,
        analytics_mode="deterministic_fallback",
        repository_id=repository_id,
        analysis_id=analysis_id,
        summary=summary,
        reliability_metrics=reliability,
        reliability_distribution=rel_dist,
        failure_frequency=freq,
        failure_trend=trend,
        flaky_test_candidates=flaky,
        regression_patterns=patterns,
        duration_metrics=durations,
        historical_comparison=comparison,
        recommendations=recommendations,
        evidence_references=ev_refs,
        human_review_required=bool(potential_flaky or patterns or summary.failed_executions > 0),
        limitations=limitations,
    )


def build_deterministic_execution_analytics(
    context: AnalysisContext,
    request: ExecutionAnalyticsRequest,
    *,
    db: Session | None = None,
) -> ExecutionAnalyticsResponse:
    """Build deterministic analytics using DB (when available) or AnalysisContext."""
    if db is not None:
        records = get_historical_executions(
            db,
            repository_id=context.repository_id,
            period=request.period,
            start_date=request.start_date,
            end_date=request.end_date,
            test_identifier=request.test_identifier,
            framework=request.framework,
            execution_status=request.execution_status,
            execution_mode=request.execution_mode,
        )
        patterns = detect_regression_patterns(db, records)
    else:
        records = _records_from_context(context)
        patterns = []

    return build_analytics_from_records(
        records,
        request=request,
        repository_id=context.repository_id,
        analysis_id=context.analysis_id,
        regression_patterns=patterns,
    )


def build_execution_analytics_prompt(
    deterministic: ExecutionAnalyticsResponse,
) -> str:
    payload = {
        "summary": deterministic.summary.model_dump(mode="json"),
        "trend": deterministic.failure_trend.trend.value,
        "potential_flaky_tests": [
            f.test_identifier
            for f in deterministic.flaky_test_candidates
            if f.classification == FlakinessClassification.POTENTIAL_FLAKY
        ][:10],
        "pattern_ids": [p.pattern_id for p in deterministic.regression_patterns[:10]],
    }
    return (
        "Summarize these execution analytics strictly as JSON matching "
        '{"executive_summary": str, "additional_recommendations": [str], '
        '"referenced_test_ids": [str], "referenced_pattern_ids": [str]}.\n'
        "Never alter numeric metrics or invent tests/patterns.\n"
        f"Context:\n{json.dumps(payload)}"
    )


def merge_execution_analytics_llm_or_fallback(
    llm_content: str,
    fallback: ExecutionAnalyticsResponse,
) -> tuple[ExecutionAnalyticsResponse, list[str]]:
    warnings: list[str] = []
    try:
        overlay = _AnalyticsLLMOverlay.model_validate(json.loads(llm_content))
    except (json.JSONDecodeError, ValidationError) as exc:
        warnings.append(f"LLM output invalid ({exc}); using deterministic analytics fallback.")
        return fallback, warnings

    known_tests = {m.test_identifier for m in fallback.reliability_metrics}
    known_patterns = {p.pattern_id for p in fallback.regression_patterns}
    if any(t not in known_tests for t in overlay.referenced_test_ids):
        warnings.append("LLM referenced unknown test IDs; reverted to deterministic fallback.")
        return fallback, warnings
    if any(p not in known_patterns for p in overlay.referenced_pattern_ids):
        warnings.append("LLM referenced unknown pattern IDs; reverted to deterministic fallback.")
        return fallback, warnings

    recs = list(fallback.recommendations)
    for extra in overlay.additional_recommendations[:3]:
        if extra.strip():
            recs.append(
                ExecutionAnalyticsRecommendation(
                    recommendation_id=f"arec_{len(recs) + 1}",
                    category="ai_note",
                    priority="MEDIUM",
                    title="AI analytics recommendation",
                    description=extra.strip()[:500],
                    human_review_required=True,
                )
            )
    return (
        fallback.model_copy(
            update={
                "executive_summary": overlay.executive_summary,
                "analytics_mode": "ai_assisted",
                "recommendations": recs,
            }
        ),
        warnings,
    )


def _row_to_persisted(row: AnalysisReport) -> AnalyticsReportPersistedResponse:
    analytics = ExecutionAnalyticsResponse.model_validate(row.report_json)
    return AnalyticsReportPersistedResponse(
        report_id=row.id,
        repository_id=analytics.repository_id,
        analysis_id=row.analysis_id,
        analytics_mode=row.analysis_mode,
        human_review_required=bool(row.human_review_required),
        created_at=row.created_at,
        analytics=analytics,
    )


def get_latest_analytics_for_analysis(
    db: Session, analysis_id: int
) -> AnalyticsReportPersistedResponse:
    row = db.execute(
        select(AnalysisReport)
        .where(
            AnalysisReport.analysis_id == analysis_id,
            AnalysisReport.report_type == "execution_analytics",
        )
        .order_by(AnalysisReport.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if row is None:
        raise ExecutionAnalyticsReportNotFoundError(
            f"No execution analytics report found for analysis {analysis_id}."
        )
    return _row_to_persisted(row)


def get_analytics_report_by_id(db: Session, report_id: int) -> AnalyticsReportPersistedResponse:
    row = db.get(AnalysisReport, report_id)
    if row is None or row.report_type != "execution_analytics":
        raise ExecutionAnalyticsReportNotFoundError(
            f"Execution analytics report {report_id} was not found."
        )
    return _row_to_persisted(row)


def compute_repository_analytics(
    db: Session,
    repository_id: int,
    request: ExecutionAnalyticsRequest | None = None,
) -> ExecutionAnalyticsResponse:
    req = request or ExecutionAnalyticsRequest(period=AnalyticsPeriod.ALL_TIME)
    records = get_historical_executions(
        db,
        repository_id=repository_id,
        period=req.period,
        start_date=req.start_date,
        end_date=req.end_date,
        test_identifier=req.test_identifier,
        framework=req.framework,
        execution_status=req.execution_status,
        execution_mode=req.execution_mode,
    )
    patterns = detect_regression_patterns(db, records)
    return build_analytics_from_records(
        records,
        request=req,
        repository_id=repository_id,
        analysis_id=None,
        regression_patterns=patterns,
    )
