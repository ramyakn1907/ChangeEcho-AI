"""Unit tests for root cause hypothesis generation and non-confirmed causality."""

from __future__ import annotations

from app.agents.context import AnalysisContext
from app.schemas.execution_analysis import (
    ChangeCorrelation,
    ConfidenceLevel,
    EvidenceKind,
    ExecutionQualitySummary,
    FailureCategory,
    TestFailureAnalysis,
)
from app.services.root_cause_service import generate_root_cause_hypotheses


def test_root_cause_hypotheses_distinguish_domains_and_never_confirm_causality() -> None:
    ctx = AnalysisContext(
        analysis_id=1,
        repository_id=1,
        changed_symbols=[{"symbol_name": "charge", "signature_changed": True}],
    )
    qs = ExecutionQualitySummary(execution_id=1, execution_status="completed", output_truncated=False)

    failures = [
        TestFailureAnalysis(
            failure_id="fail_1",
            test_identifier="test_charge",
            failure_message="AssertionError",
            failure_category=FailureCategory.ASSERTION_FAILURE,
            classification_rationale="Assertion failed",
            related_files=["pay.py"],
            related_symbols=["charge"],
            evidence_references=["changed_file:pay.py"],
            confidence_score=70.0,
            confidence_level=ConfidenceLevel.MEDIUM,
        ),
        TestFailureAnalysis(
            failure_id="fail_2",
            test_identifier="sandbox_infrastructure",
            is_infrastructure_failure=True,
            failure_message="Docker daemon error",
            failure_category=FailureCategory.ENVIRONMENT_ERROR,
            classification_rationale="Infra failure",
            confidence_score=65.0,
            confidence_level=ConfidenceLevel.MEDIUM,
        ),
        TestFailureAnalysis(
            failure_id="fail_3",
            test_identifier="test_mystery",
            failure_message="Unknown error",
            failure_category=FailureCategory.UNKNOWN,
            classification_rationale="Unknown",
            confidence_score=10.0,
            confidence_level=ConfidenceLevel.INSUFFICIENT,
        ),
    ]
    corrs = [
        ChangeCorrelation(
            correlation_id="corr_1",
            failure_test_identifier="test_charge",
            changed_files=["pay.py"],
            changed_symbols=["charge"],
            association_type="direct_reference",
            evidence_kind=EvidenceKind.DIRECT_CODE_EVIDENCE,
            confidence_score=70.0,
            confidence_level=ConfidenceLevel.MEDIUM,
            rationale="Direct match",
        )
    ]

    hyps = generate_root_cause_hypotheses(
        failure_analyses=failures,
        correlations=corrs,
        quality_summary=qs,
        context=ctx,
    )
    assert len(hyps) == 3
    assert all(h.confirmed_root_cause is False for h in hyps)
    assert all(h.human_review_required is True for h in hyps)
    assert hyps[0].suspect_domain == "application_regression"
    assert hyps[1].suspect_domain == "environment_issue"
    assert hyps[2].suspect_domain == "unknown"
    assert hyps[2].confidence_level == ConfidenceLevel.INSUFFICIENT
