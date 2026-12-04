"""Orchestration, LLM overlay validation, and persistence retrieval for Test Prioritization."""

from __future__ import annotations

import json
from collections import Counter

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.context import AnalysisContext
from app.db.models import AnalysisReport
from app.schemas.test_prioritization import (
    EvidenceStrengthLevel,
    PriorityCategory,
    RegressionPlan,
    RegressionPlanListResponse,
    TestPriorityInput,
    TestPriorityResponse,
    TestPrioritySummary,
)
from app.services.regression_selection_service import select_regression_tests
from app.services.test_prioritization_service import prioritize_tests


class RegressionPlanNotFoundError(Exception):
    """Raised when a regression plan is not found."""


class _PrioritizationLLMOverlay(BaseModel):
    """Strict schema for optional LLM natural-language explanation."""

    executive_summary: str = Field(..., min_length=1)
    referenced_test_ids: list[str] = Field(default_factory=list)
    referenced_files: list[str] = Field(default_factory=list)


def build_deterministic_regression_plan(
    context: AnalysisContext,
    task_input: TestPriorityInput,
) -> RegressionPlan:
    """Build deterministic prioritized tests, regression selection, and summary."""
    prioritized = prioritize_tests(context)
    selection = select_regression_tests(
        prioritized,
        selection_mode=task_input.selection_mode,
        constraints=task_input.constraints,
    )

    selected = selection.selected_tests
    excluded = selection.excluded_tests

    cat_counts = dict(Counter(t.priority_category.value for t in prioritized))
    fw_counts = dict(Counter(t.test_framework for t in selected))
    src_counts = dict(Counter(t.test_source.value for t in selected))

    avg_conf = (
        round(sum(t.evidence_confidence for t in selected) / len(selected), 2)
        if selected
        else 0.0
    )

    assoc_files = sum(1 for t in selected if t.related_changed_files)
    assoc_syms = sum(1 for t in selected if t.related_changed_symbols)
    assoc_risk = sum(
        1 for t in selected if any(r in {"HIGH", "CRITICAL"} for r in t.related_risk_findings)
    )
    unknown_rel = sum(
        1 for t in selected if t.evidence_strength == EvidenceStrengthLevel.UNKNOWN
    )
    excl_reasons = sorted({e.exclusion_reason for e in excluded})

    summary = TestPrioritySummary(
        total_eligible_tests=len(prioritized),
        total_selected_tests=len(selected),
        total_excluded_tests=len(excluded),
        tests_by_priority_category=cat_counts,
        tests_by_framework=fw_counts,
        tests_by_source_type=src_counts,
        selection_mode=task_input.selection_mode,
        selection_confidence_summary=avg_conf,
        estimated_execution_duration_seconds=selection.estimated_total_duration_seconds,
        tests_associated_with_changed_files=assoc_files,
        tests_associated_with_changed_symbols=assoc_syms,
        tests_associated_with_high_risk=assoc_risk,
        tests_with_unknown_relevance=unknown_rel,
        exclusion_reasons=excl_reasons,
        human_review_required=any(t.human_review_required for t in selected) or not selected,
    )

    ev_refs: list[str] = []
    for t in selected:
        for r in t.evidence_references:
            if r not in ev_refs:
                ev_refs.append(r)

    limitations: list[str] = []
    if selection.estimated_total_duration_seconds is None and selected:
        limitations.append(
            "Historical execution duration was not available for selected tests; estimated_execution_duration_seconds is null."
        )
    if not prioritized:
        limitations.append(
            "No discovered, generated, or manual candidate tests were available for prioritization."
        )

    exec_summary = (
        f"Prioritized {len(prioritized)} eligible test(s) using {task_input.selection_mode.value}: "
        f"selected {len(selected)} test(s), excluded {len(excluded)} test(s)."
    )

    return RegressionPlan(
        executive_summary=exec_summary,
        prioritization_mode="deterministic_fallback",
        selection_mode=task_input.selection_mode,
        constraints=task_input.constraints,
        summary=summary,
        prioritized_tests=prioritized,
        selected_tests=selected,
        excluded_tests=excluded,
        evidence_references=ev_refs,
        human_review_required=summary.human_review_required,
        limitations=limitations,
    )


def build_test_prioritization_prompt(
    context: AnalysisContext,
    deterministic: RegressionPlan,
) -> str:
    """Build bounded prompt for LLM summary explanation only (never alters scores/selection)."""
    payload = {
        "analysis_id": context.analysis_id,
        "selection_mode": deterministic.selection_mode.value,
        "summary": deterministic.summary.model_dump(mode="json"),
        "top_selected": [
            {
                "test_identifier": t.test_identifier,
                "priority_score": t.priority_score,
                "priority_category": t.priority_category.value,
            }
            for t in deterministic.selected_tests[:10]
        ],
        "changed_files": [cf.get("file_path") for cf in context.changed_files[:10]],
    }
    return (
        "Summarize this regression test selection plan strictly as JSON matching "
        '{"executive_summary": str, "referenced_test_ids": [str], "referenced_files": [str]}.\n'
        "Do not invent tests, scores, or files.\n"
        f"Context:\n{json.dumps(payload)}"
    )


def merge_test_prioritization_llm_or_fallback(
    llm_content: str,
    fallback: RegressionPlan,
    context: AnalysisContext,
) -> tuple[RegressionPlan, list[str]]:
    """Validate LLM references strictly against deterministic plan without altering scores."""
    warnings: list[str] = []
    try:
        overlay = _PrioritizationLLMOverlay.model_validate(json.loads(llm_content))
    except (json.JSONDecodeError, ValidationError) as exc:
        warnings.append(f"LLM output invalid ({exc}); using deterministic prioritization fallback.")
        return fallback, warnings

    known_test_ids = {t.test_identifier for t in fallback.prioritized_tests}
    known_files = {str(cf.get("file_path") or "") for cf in context.changed_files}

    if any(tid not in known_test_ids for tid in overlay.referenced_test_ids):
        warnings.append("LLM referenced unknown test IDs; reverted to deterministic fallback.")
        return fallback, warnings
    if any(fp not in known_files for fp in overlay.referenced_files):
        warnings.append("LLM referenced unknown files; reverted to deterministic fallback.")
        return fallback, warnings

    return (
        fallback.model_copy(
            update={
                "executive_summary": overlay.executive_summary,
                "prioritization_mode": "ai_assisted",
            }
        ),
        warnings,
    )


def _row_to_response(row: AnalysisReport) -> TestPriorityResponse:
    plan = RegressionPlan.model_validate(row.report_json)
    return TestPriorityResponse(
        plan_id=row.id,
        analysis_id=row.analysis_id,
        selection_mode=plan.selection_mode,
        prioritization_mode=row.analysis_mode,
        human_review_required=bool(row.human_review_required),
        summary=plan.summary,
        created_at=row.created_at,
        plan=plan,
    )


def get_latest_regression_plan(db: Session, analysis_id: int) -> TestPriorityResponse:
    row = db.execute(
        select(AnalysisReport)
        .where(
            AnalysisReport.analysis_id == analysis_id,
            AnalysisReport.report_type == "regression_plan",
        )
        .order_by(AnalysisReport.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if row is None:
        raise RegressionPlanNotFoundError(
            f"No regression plan found for analysis {analysis_id}."
        )
    return _row_to_response(row)


def list_regression_plans(
    db: Session,
    analysis_id: int,
    *,
    limit: int = 50,
    offset: int = 0,
) -> RegressionPlanListResponse:
    total = int(
        db.execute(
            select(func.count(AnalysisReport.id)).where(
                AnalysisReport.analysis_id == analysis_id,
                AnalysisReport.report_type == "regression_plan",
            )
        ).scalar_one()
        or 0
    )
    rows = list(
        db.execute(
            select(AnalysisReport)
            .where(
                AnalysisReport.analysis_id == analysis_id,
                AnalysisReport.report_type == "regression_plan",
            )
            .order_by(AnalysisReport.id.desc())
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return RegressionPlanListResponse(
        analysis_id=analysis_id,
        total=total,
        items=[_row_to_response(r) for r in rows],
    )


def get_regression_plan_by_id(db: Session, plan_id: int) -> TestPriorityResponse:
    row = db.get(AnalysisReport, plan_id)
    if row is None or row.report_type != "regression_plan":
        raise RegressionPlanNotFoundError(f"Regression plan {plan_id} was not found.")
    return _row_to_response(row)
