"""Evidence-based root cause hypothesis service (never claims confirmed causality)."""

from __future__ import annotations

from app.agents.context import AnalysisContext
from app.schemas.execution_analysis import (
    ChangeCorrelation,
    ConfidenceLevel,
    EvidenceKind,
    ExecutionQualitySummary,
    FailureCategory,
    RootCauseHypothesis,
    TestFailureAnalysis,
)


def _level(score: float) -> ConfidenceLevel:
    if score >= 75.0:
        return ConfidenceLevel.HIGH
    if score >= 50.0:
        return ConfidenceLevel.MEDIUM
    if score >= 25.0:
        return ConfidenceLevel.LOW
    return ConfidenceLevel.INSUFFICIENT


def generate_root_cause_hypotheses(
    *,
    failure_analyses: list[TestFailureAnalysis],
    correlations: list[ChangeCorrelation],
    quality_summary: ExecutionQualitySummary,
    context: AnalysisContext,
) -> list[RootCauseHypothesis]:
    """Generate conservative, evidence-grounded root cause hypotheses."""
    if not failure_analyses:
        return []

    corr_by_test = {c.failure_test_identifier: c for c in correlations}
    hypotheses: list[RootCauseHypothesis] = []

    for idx, fa in enumerate(failure_analyses[:5], start=1):
        corr = corr_by_test.get(fa.test_identifier)
        missing: list[str] = []
        if quality_summary.output_truncated:
            missing.append("Full untruncated stdout/stderr logs were not available.")
        if not fa.sanitized_traceback:
            missing.append("Full traceback excerpt was not captured.")

        if fa.failure_category in {FailureCategory.ENVIRONMENT_ERROR, FailureCategory.TIMEOUT}:
            score = 60.0 if fa.is_infrastructure_failure else 45.0
            hypotheses.append(
                RootCauseHypothesis(
                    hypothesis_id=f"hyp_{idx}",
                    description=(
                        f"Hypothesis: '{fa.test_identifier}' failed due to sandbox runtime/environment constraints "
                        f"({fa.failure_category.value}) rather than a verified application regression."
                    ),
                    suspect_domain="environment_issue",
                    related_failure_ids=[fa.failure_id],
                    related_changed_files=[],
                    related_changed_symbols=[],
                    supporting_evidence=fa.evidence_references or ["execution:status"],
                    missing_or_contradicting_evidence=missing
                    or ["Container resource telemetry and full runtime logs needed to confirm root cause."],
                    evidence_kind=EvidenceKind.INFERRED_HYPOTHESIS,
                    confidence_score=score,
                    confidence_level=_level(score),
                    investigation_steps=[
                        "Check Docker sandbox readiness via GET /api/v1/health/sandbox.",
                        "Inspect timeout, memory, and CPU limits for this execution.",
                    ],
                    human_review_required=True,
                    confirmed_root_cause=False,
                )
            )
            continue

        if fa.failure_category in {
            FailureCategory.SYNTAX_ERROR,
            FailureCategory.FIXTURE_ERROR,
            FailureCategory.COLLECTION_ERROR,
            FailureCategory.IMPORT_ERROR,
            FailureCategory.DEPENDENCY_ERROR,
        }:
            score = 55.0 if fa.sanitized_traceback else 35.0
            if not corr or not corr.changed_files:
                missing.append("No changed application file was directly matched to this test setup/import error.")
            hypotheses.append(
                RootCauseHypothesis(
                    hypothesis_id=f"hyp_{idx}",
                    description=(
                        f"Hypothesis: '{fa.test_identifier}' encountered a test setup, import, or dependency issue "
                        f"({fa.failure_category.value}); the generated test or sandbox environment may lack required imports or fixtures."
                    ),
                    suspect_domain="test_defect",
                    related_failure_ids=[fa.failure_id],
                    related_changed_files=fa.related_files,
                    related_changed_symbols=fa.related_symbols,
                    supporting_evidence=fa.evidence_references,
                    missing_or_contradicting_evidence=missing
                    or ["Runtime dependency manifest and module import paths in sandbox container."],
                    evidence_kind=EvidenceKind.INFERRED_HYPOTHESIS,
                    confidence_score=score,
                    confidence_level=_level(score),
                    investigation_steps=[
                        "Review generated test imports and fixtures against target module signatures.",
                        "Verify required test dependencies exist in the sandbox image.",
                    ],
                    human_review_required=True,
                    confirmed_root_cause=False,
                )
            )
            continue

        # Assertion / setup / teardown / unknown failures
        if corr and corr.changed_files:
            sig_changed = any(
                cs.get("signature_changed") and cs.get("symbol_name") in fa.related_symbols
                for cs in context.changed_symbols
            )
            base_score = min(75.0, corr.confidence_score)
            if sig_changed:
                base_score = min(80.0, base_score + 5.0)
            missing.append("Correlation with recent changes does not by itself confirm a production defect vs. an outdated test expectation.")
            hypotheses.append(
                RootCauseHypothesis(
                    hypothesis_id=f"hyp_{idx}",
                    description=(
                        f"Hypothesis: '{fa.test_identifier}' ({fa.failure_category.value}) may be associated with "
                        f"changes in {fa.related_files}"
                        + (f" (symbols: {fa.related_symbols})" if fa.related_symbols else "")
                        + "."
                    ),
                    suspect_domain="application_regression",
                    related_failure_ids=[fa.failure_id],
                    related_changed_files=fa.related_files,
                    related_changed_symbols=fa.related_symbols,
                    supporting_evidence=fa.evidence_references,
                    missing_or_contradicting_evidence=missing,
                    evidence_kind=EvidenceKind.INFERRED_HYPOTHESIS,
                    confidence_score=base_score,
                    confidence_level=_level(base_score),
                    investigation_steps=[
                        f"Inspect diff and AST changes for {fa.related_files}.",
                        "Confirm whether the failing assertion reflects an unintended regression or an expected behavior change.",
                    ],
                    human_review_required=True,
                    confirmed_root_cause=False,
                )
            )
        else:
            hypotheses.append(
                RootCauseHypothesis(
                    hypothesis_id=f"hyp_{idx}",
                    description=(
                        f"Insufficient evidence to determine root cause for '{fa.test_identifier}' ({fa.failure_category.value})."
                    ),
                    suspect_domain="unknown",
                    related_failure_ids=[fa.failure_id],
                    related_changed_files=[],
                    related_changed_symbols=[],
                    supporting_evidence=fa.evidence_references,
                    missing_or_contradicting_evidence=missing
                    + ["No changed file, symbol, or impact finding matched this failure."],
                    evidence_kind=EvidenceKind.INSUFFICIENT_EVIDENCE,
                    confidence_score=15.0,
                    confidence_level=ConfidenceLevel.INSUFFICIENT,
                    investigation_steps=[
                        "Review full pytest output and compare against repository source files manually.",
                    ],
                    human_review_required=True,
                    confirmed_root_cause=False,
                )
            )

    return hypotheses
