"""Unit tests for execution change correlation service."""

from __future__ import annotations

from app.agents.context import AnalysisContext
from app.db.models import GeneratedTestCodeRecord
from app.schemas.execution_analysis import ConfidenceLevel, EvidenceKind
from app.services.execution_change_correlation_service import correlate_failure_with_changes
from app.services.execution_output_parser import ParsedFailureItem


def test_direct_dependency_and_insufficient_correlation() -> None:
    ctx = AnalysisContext(
        analysis_id=1,
        repository_id=1,
        changed_files=[{"id": 1, "file_path": "app/billing.py", "change_type": "modified"}],
        changed_symbols=[
            {
                "id": 2,
                "file_path": "app/billing.py",
                "symbol_name": "calculate_total",
                "symbol_change_type": "modified",
                "signature_changed": True,
            }
        ],
        impact_findings=[
            {
                "id": 10,
                "affected_file_path": "app/api.py",
                "affected_component": "api",
                "evidence_reference": "impact:10",
                "impact_path": {"nodes": ["app/billing.py", "app/api.py"]},
                "explanation": "api imports billing",
            }
        ],
        risk_findings=[{"finding_id": 10, "risk_level": "HIGH"}],
    )
    art = GeneratedTestCodeRecord(
        analysis_id=1,
        code_identifier="code_1",
        test_case_id="tc_1",
        file_name="test_billing.py",
        source_code="from billing import calculate_total\ndef test_calc():\n    assert calculate_total(10) == 10\n",
        generation_status="generated",
        generation_mode="deterministic_fallback",
        human_review_required=False,
    )

    corr, _, files, syms = correlate_failure_with_changes(
        failure_id="fail_1",
        item=ParsedFailureItem(
            test_identifier="test_calc",
            code_artifact_id="code_1",
            failure_message="AssertionError in calculate_total",
        ),
        artifacts_by_code_id={"code_1": art},
        context=ctx,
    )
    assert "app/billing.py" in files
    assert "calculate_total" in syms
    assert 10 in corr.impact_finding_ids
    assert corr.confidence_level == ConfidenceLevel.HIGH
    assert corr.evidence_kind == EvidenceKind.DIRECT_CODE_EVIDENCE

    # Missing evidence / unrelated failure
    corr_none, _, _, _ = correlate_failure_with_changes(
        failure_id="fail_2",
        item=ParsedFailureItem(test_identifier="test_unrelated", failure_message="mystery error"),
        artifacts_by_code_id={},
        context=ctx,
    )
    assert corr_none.confidence_level == ConfidenceLevel.INSUFFICIENT
    assert corr_none.evidence_kind == EvidenceKind.INSUFFICIENT_EVIDENCE
