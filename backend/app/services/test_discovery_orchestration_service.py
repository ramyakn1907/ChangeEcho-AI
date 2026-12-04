"""Orchestration, LLM overlay validation, and persistence retrieval for Test Discovery."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.context import AnalysisContext
from app.db.models import AnalysisReport
from app.schemas.test_discovery import (
    CoverageGapCategory,
    DiscoveredTest,
    TestCoverageGap,
    TestCoverageMapping,
    TestDiscoveryInput,
    TestDiscoveryOutput,
    TestDiscoveryResponse,
)
from app.services.coverage_gap_service import detect_coverage_gaps, integrate_execution_history
from app.services.test_discovery_service import discover_repository_tests
from app.services.test_source_mapping_service import map_tests_to_sources


class TestDiscoveryNotFoundError(Exception):
    """Raised when no persisted test discovery report exists for an analysis."""


class _TestDiscoveryLLMOverlay(BaseModel):
    """Strict schema for optional LLM explanation/recommendation enrichment."""

    executive_summary: str = Field(..., min_length=1)
    recommendations: list[str] = Field(default_factory=list)
    referenced_test_ids: list[str] = Field(default_factory=list)
    referenced_source_files: list[str] = Field(default_factory=list)


def _resolve_workspace_path(context: AnalysisContext, task_input: TestDiscoveryInput) -> str | None:
    if task_input.workspace_path and task_input.workspace_path.strip():
        return task_input.workspace_path.strip()

    ws = context.execution_metadata.get("repository_workspace_path")
    if isinstance(ws, str) and ws.strip():
        return ws.strip()

    ing_meta = context.repository_metadata.get("ingestion_metadata") or {}
    for key in ("workspace_path", "extracted_path", "clone_path", "local_path"):
        val = ing_meta.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def build_deterministic_test_discovery(
    context: AnalysisContext,
    task_input: TestDiscoveryInput,
) -> TestDiscoveryOutput:
    """Run deterministic repository test discovery, mapping, execution history, and gap detection."""
    ws_path = _resolve_workspace_path(context, task_input)
    limitations: list[str] = []

    discovered_tests: list[DiscoveredTest] = []
    if ws_path:
        scan = discover_repository_tests(
            ws_path,
            max_discovered_tests=task_input.max_discovered_tests,
        )
        discovered_tests = scan.discovered_tests
        limitations.extend(scan.warnings)
    else:
        limitations.append(
            "Repository workspace path was not available; no repository filesystem scan was performed."
        )

    mapped_tests, mappings = map_tests_to_sources(discovered_tests, context)
    history_tests = integrate_execution_history(mapped_tests, context)

    measured_cov = context.execution_metadata.get("measured_coverage")
    if not isinstance(measured_cov, dict):
        measured_cov = None

    gaps, summary = detect_coverage_gaps(
        discovered_tests=history_tests,
        mappings=mappings,
        context=context,
        measured_coverage=measured_cov,
        coverage_threshold=task_input.measured_coverage_threshold,
    )

    recommendations: list[str] = []
    for g in gaps:
        if g.category in {
            CoverageGapCategory.HIGH_RISK_UNTESTED,
            CoverageGapCategory.NO_TEST_FOUND,
            CoverageGapCategory.SYMBOL_NOT_COVERED,
        }:
            recommendations.append(
                f"[{g.priority}] Add {g.recommended_test_type.lower()} tests for {g.component_file}"
                + (f"::{g.component_symbol}" if g.component_symbol else "")
                + f" ({g.category.value})."
            )
        elif g.category == CoverageGapCategory.EXECUTION_NOT_VERIFIED:
            recommendations.append(
                f"[{g.priority}] Execute and verify existing tests for {g.component_file} in the sandbox."
            )

    if not recommendations:
        recommendations.append(
            "All changed files have mapped tests; review execution verification and coverage reports."
        )

    ev_refs: list[str] = []
    for t in history_tests:
        for r in t.evidence_references:
            if r not in ev_refs:
                ev_refs.append(r)
    for g in gaps:
        for r in g.evidence_references:
            if r not in ev_refs:
                ev_refs.append(r)

    if context.changed_files:
        covered_ratio = len(summary.changed_components_with_tests) / len(context.changed_files)
        confidence = round(40.0 + 45.0 * covered_ratio, 2)
    else:
        confidence = 60.0 if history_tests else 30.0

    if measured_cov is None:
        limitations.append(
            "No measured coverage report was ingested; coverage is reported as UNKNOWN, never 0%."
        )
    limitations.append(
        "A discovered test does not prove it passes or provides full coverage; no discovered test does not prove no external test exists."
    )

    exec_summary = (
        f"Discovered {summary.total_discovered_tests} test(s) across "
        f"{len(summary.tests_by_framework)} framework(s); "
        f"{len(summary.changed_components_with_tests)} changed file(s) have mapped tests, "
        f"{len(summary.changed_components_without_tests)} have no discovered tests, "
        f"and {len(summary.high_risk_components_without_tests)} high-risk component(s) lack tests."
    )

    return TestDiscoveryOutput(
        executive_summary=exec_summary,
        discovery_mode="deterministic_fallback",
        summary=summary,
        discovered_tests=history_tests,
        mappings=mappings,
        coverage_gaps=gaps,
        recommendations=recommendations[:15],
        evidence_references=ev_refs,
        confidence_score=confidence,
        human_review_required=bool(gaps),
        limitations=limitations,
    )


def build_test_discovery_prompt(
    context: AnalysisContext,
    deterministic: TestDiscoveryOutput,
) -> str:
    """Build bounded prompt for LLM explanation/recommendation enrichment only."""
    payload = {
        "analysis_id": context.analysis_id,
        "summary": deterministic.summary.model_dump(mode="json"),
        "discovered_test_ids": [t.test_identifier for t in deterministic.discovered_tests[:15]],
        "changed_files": [cf.get("file_path") for cf in context.changed_files[:15]],
        "coverage_gaps": [
            {
                "gap_id": g.gap_id,
                "category": g.category.value,
                "priority": g.priority,
                "component_file": g.component_file,
            }
            for g in deterministic.coverage_gaps[:10]
        ],
    }
    return (
        "Provide a concise summary and actionable test recommendations strictly as JSON matching "
        '{"executive_summary": str, "recommendations": [str], '
        '"referenced_test_ids": [str], "referenced_source_files": [str]}.\n'
        "Never invent discovered tests, mappings, or measured coverage percentages.\n"
        f"Context:\n{json.dumps(payload)}"
    )


def merge_test_discovery_llm_or_fallback(
    llm_content: str,
    fallback: TestDiscoveryOutput,
    context: AnalysisContext,
) -> tuple[TestDiscoveryOutput, list[str]]:
    """Validate LLM references strictly against deterministic discovery results."""
    warnings: list[str] = []
    try:
        overlay = _TestDiscoveryLLMOverlay.model_validate(json.loads(llm_content))
    except (json.JSONDecodeError, ValidationError) as exc:
        warnings.append(f"LLM output invalid ({exc}); using deterministic test discovery fallback.")
        return fallback, warnings

    known_test_ids = {t.test_identifier for t in fallback.discovered_tests}
    known_files = {str(cf.get("file_path") or "") for cf in context.changed_files}
    known_files.update(f for t in fallback.discovered_tests for f in t.related_source_files)

    if any(tid not in known_test_ids for tid in overlay.referenced_test_ids):
        warnings.append("LLM referenced unknown discovered test IDs; reverted to deterministic fallback.")
        return fallback, warnings
    if any(fp not in known_files for fp in overlay.referenced_source_files):
        warnings.append("LLM referenced unknown source files; reverted to deterministic fallback.")
        return fallback, warnings

    merged_recs = list(fallback.recommendations)
    for rec in overlay.recommendations[:5]:
        cleaned = rec.strip()
        if cleaned and cleaned not in merged_recs:
            merged_recs.append(cleaned)

    return (
        fallback.model_copy(
            update={
                "executive_summary": overlay.executive_summary,
                "discovery_mode": "ai_assisted",
                "recommendations": merged_recs,
            }
        ),
        warnings,
    )


def get_latest_test_discovery_report(db: Session, analysis_id: int) -> TestDiscoveryResponse:
    """Retrieve the latest persisted test discovery AnalysisReport for analysis_id."""
    row = db.execute(
        select(AnalysisReport)
        .where(
            AnalysisReport.analysis_id == analysis_id,
            AnalysisReport.report_type == "test_discovery",
        )
        .order_by(AnalysisReport.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if row is None:
        raise TestDiscoveryNotFoundError(
            f"No test discovery report found for analysis {analysis_id}."
        )
    output = TestDiscoveryOutput.model_validate(row.report_json)
    return TestDiscoveryResponse(
        report_id=row.id,
        analysis_id=row.analysis_id,
        repository_id=int((row.report_json or {}).get("repository_id", 0)),
        discovery_mode=row.analysis_mode,
        human_review_required=bool(row.human_review_required),
        summary=output.summary,
        created_at=row.created_at,
        output=output,
    )
