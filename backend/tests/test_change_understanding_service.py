"""Unit tests for Change Understanding deterministic service and LLM fallback."""

import json

import pytest
from pydantic import ValidationError

from app.agents.context import AnalysisContext
from app.schemas.change_understanding import (
    AnalysisDepth,
    ChangeClassification,
    ChangeUnderstandingInput,
)
from app.services.change_understanding_service import (
    build_deterministic_change_understanding,
    merge_llm_response_or_fallback,
)


def _sample_context() -> AnalysisContext:
    return AnalysisContext(
        analysis_id=10,
        repository_id=2,
        changed_files=[
            {
                "id": 100,
                "file_path": "app/billing.py",
                "change_type": "modified",
                "language": "python",
                "added_lines": 5,
                "deleted_lines": 2,
                "diff_excerpt": "@@ -1 +1 @@\n-def total(x):\n+def total(x, tax=0.1):\n",
            },
            {
                "id": 101,
                "file_path": "app/helpers.py",
                "change_type": "added",
                "language": "python",
                "added_lines": 4,
                "deleted_lines": 0,
                "diff_excerpt": "+def new_helper(): pass\n",
            },
        ],
        changed_symbols=[
            {
                "id": 200,
                "file_path": "app/billing.py",
                "symbol_name": "total",
                "qualified_name": "total",
                "symbol_type": "function",
                "symbol_change_type": "modified",
                "signature_changed": True,
                "old_signature": "def total(x)",
                "new_signature": "def total(x, tax=0.1)",
                "start_line": 1,
                "end_line": 3,
            },
            {
                "id": 201,
                "file_path": "app/billing.py",
                "symbol_name": "obsolete",
                "qualified_name": "obsolete",
                "symbol_type": "function",
                "symbol_change_type": "deleted",
                "signature_changed": True,
                "old_start_line": 10,
                "old_end_line": 12,
            },
            {
                "id": 202,
                "file_path": "app/billing.py",
                "symbol_name": "json",
                "qualified_name": "import:json",
                "symbol_type": "import",
                "symbol_change_type": "added",
                "start_line": 1,
                "end_line": 1,
            },
            {
                "id": 203,
                "file_path": "app/helpers.py",
                "symbol_name": "new_helper",
                "qualified_name": "new_helper",
                "symbol_type": "function",
                "symbol_change_type": "added",
                "start_line": 1,
                "end_line": 2,
            },
        ],
        impact_findings=[
            {
                "id": 300,
                "affected_component": "order.create",
                "affected_file_path": "app/order.py",
                "impact_level": "high",
                "evidence_reference": "app/billing.py:total",
                "explanation": "Calls modified billing.total.",
            }
        ],
        evidence_records=[
            {"id": 400, "source_type": "dependency_path", "source_reference": "app/billing.py:total"}
        ],
    )


def test_input_validation_depth_and_path_traversal() -> None:
    with pytest.raises(ValidationError):
        ChangeUnderstandingInput(analysis_id=1, analysis_depth="invalid_depth")  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        ChangeUnderstandingInput(analysis_id=1, file_filters=["../etc/passwd"])


def test_file_symbol_structural_behavioral_and_evidence_grounding() -> None:
    ctx = _sample_context()
    inp = ChangeUnderstandingInput(analysis_id=10, analysis_depth=AnalysisDepth.STANDARD)
    out = build_deterministic_change_understanding(ctx, inp)

    assert out.analysis_mode == "deterministic_fallback"
    assert out.classification == ChangeClassification.MIXED
    assert len(out.file_explanations) == 2
    assert len(out.symbol_explanations) == 4
    assert out.confidence_assessment == 85.0

    categories = {sc.category for sc in out.structural_changes}
    assert {"added_symbol", "removed_symbol", "signature_change", "import_change"}.issubset(
        categories
    )
    assert len(out.behavioral_implications) >= 3
    ref_ids = {r.reference_id for r in out.evidence_references}
    assert "changed_file:100" in ref_ids
    assert "changed_symbol:200" in ref_ids
    assert "evidence_record:400" in ref_ids


def test_file_and_symbol_filtering_and_empty_changeset() -> None:
    ctx = _sample_context()
    filtered = build_deterministic_change_understanding(
        ctx,
        ChangeUnderstandingInput(
            analysis_id=10,
            file_filters=["app/billing.py"],
            symbol_filters=["total"],
        ),
    )
    assert len(filtered.file_explanations) == 1
    assert len(filtered.symbol_explanations) == 1
    assert filtered.symbol_explanations[0].symbol_name == "total"

    empty_out = build_deterministic_change_understanding(
        AnalysisContext(analysis_id=11, repository_id=2),
        ChangeUnderstandingInput(analysis_id=11),
    )
    assert empty_out.classification == ChangeClassification.UNKNOWN
    assert empty_out.confidence_assessment == 10.0
    assert empty_out.conclusions[0].verification_status == "insufficient_evidence"


def test_llm_merge_valid_malformed_and_mock() -> None:
    ctx = _sample_context()
    fallback = build_deterministic_change_understanding(
        ctx, ChangeUnderstandingInput(analysis_id=10)
    )

    # Mock provider string triggers fallback
    out_mock, w_mock = merge_llm_response_or_fallback("[mock:gpt-4o-mini] ok", fallback)
    assert out_mock.analysis_mode == "deterministic_fallback"
    assert w_mock

    # Malformed JSON triggers fallback
    out_bad, w_bad = merge_llm_response_or_fallback("{not-valid-json", fallback)
    assert out_bad.analysis_mode == "deterministic_fallback"
    assert w_bad

    # Valid structured JSON merges into ai_assisted
    valid_json = json.dumps(
        {
            "executive_summary": "AI summary: billing.total added optional tax parameter.",
            "classification": "API_CHANGE",
            "behavioral_implications": ["Callers omitting tax will default to 10%."],
            "risks_and_uncertainties": ["Verify invoice rounding behavior."],
        }
    )
    out_ai, w_ai = merge_llm_response_or_fallback(valid_json, fallback)
    assert out_ai.analysis_mode == "ai_assisted"
    assert out_ai.classification == ChangeClassification.API_CHANGE
    assert w_ai == []
