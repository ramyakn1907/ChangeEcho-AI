"""Unit tests for Test Code Generation service: deterministic codegen, AST validation, and LLM fallback."""

from __future__ import annotations

from app.agents.context import AnalysisContext
from app.schemas.test_code_generation import (
    TestCodeGenerationInput,
    TestCodeStatus,
    TestFramework,
    TestLanguage,
)
from app.services.test_code_generation_service import (
    build_deterministic_test_code,
    merge_test_code_llm_or_fallback,
    validate_python_test_code,
)


def _sample_context(*, with_cases: bool = True, template_case: bool = False) -> AnalysisContext:
    test_cases = []
    if with_cases:
        test_cases = [
            {
                "test_case_id": "tc_happy_1",
                "title": "Happy path for process_order",
                "objective": "Verify process_order returns expected output.",
                "test_category": "API" if template_case else "POSITIVE",
                "priority": "HIGH",
                "related_files": ["app/orders.py"],
                "related_symbols": [] if template_case else ["process_order"],
                "test_steps": [{"step_number": 1, "action": "Call process_order"}],
                "expected_results": [{"description": "Order processed"}],
                "insufficient_evidence": template_case,
                "human_review_required": template_case,
                "generation_mode": "deterministic_fallback",
            },
            {
                "test_case_id": "tc_edge_2",
                "title": "Edge cases for process_order",
                "objective": "Verify boundary handling.",
                "test_category": "DATABASE" if template_case else "BOUNDARY",
                "priority": "MEDIUM",
                "related_files": ["app/orders.py"],
                "related_symbols": [] if template_case else ["process_order"],
                "test_steps": [{"step_number": 1, "action": "Call process_order with boundary input"}],
                "expected_results": [{"description": "Raises ValueError"}],
                "insufficient_evidence": template_case,
                "human_review_required": template_case,
                "generation_mode": "deterministic_fallback",
            },
        ]

    return AnalysisContext(
        analysis_id=42,
        repository_id=7,
        changed_files=[{"id": 1, "file_path": "app/orders.py", "change_type": "modified"}],
        changed_symbols=[
            {
                "id": 10,
                "file_path": "app/orders.py",
                "symbol_name": "process_order",
                "qualified_name": "process_order",
                "symbol_type": "function",
                "symbol_change_type": "modified",
                "signature_changed": True,
            }
        ],
        execution_metadata={
            "latest_test_case_generation_output": {
                "test_cases": test_cases,
            }
        },
    )


def test_deterministic_pytest_generation_and_ast_validation() -> None:
    ctx = _sample_context()
    out = build_deterministic_test_code(ctx, TestCodeGenerationInput(analysis_id=42))

    assert len(out.artifacts) == 2
    assert out.summary.total_artifacts == 2
    assert out.summary.valid_count == 2
    assert out.summary.rejected_unsafe_count == 0

    for art in out.artifacts:
        assert art.language == TestLanguage.PYTHON
        assert art.framework == TestFramework.PYTEST
        assert art.validation.syntax_valid is True
        assert art.validation.static_safe is True
        assert art.syntax_validation_status == "valid"
        assert art.static_validation_status == "safe"
        assert art.test_function_names
        assert art.file_name.startswith("test_")


def test_template_generation_when_implementation_details_missing() -> None:
    ctx = _sample_context(template_case=True)
    out = build_deterministic_test_code(ctx, TestCodeGenerationInput(analysis_id=42))

    assert len(out.artifacts) == 2
    assert out.summary.template_count == 2
    for art in out.artifacts:
        assert art.human_review_required is True
        assert art.status == TestCodeStatus.TEMPLATE_INCOMPLETE
        assert art.missing_implementation_details
        assert "@pytest.mark.skip" in art.source_code


def test_validate_python_test_code_detects_syntax_error() -> None:
    validation, funcs, _, _ = validate_python_test_code("def test_broken(:\n    pass\n")
    assert validation.syntax_valid is False
    assert validation.static_safe is False
    assert validation.status == TestCodeStatus.REJECTED_UNSAFE
    assert funcs == []
    assert any(f.validation_status == "syntax_error" for f in validation.findings)


def test_validate_python_test_code_rejects_dangerous_constructs() -> None:
    unsafe_samples = [
        "def test_eval():\n    eval('1+1')\n",
        "import subprocess\ndef test_sub():\n    subprocess.run(['ls'])\n",
        "import os\ndef test_os():\n    os.system('echo hi')\n",
        "import shutil\ndef test_rm():\n    shutil.rmtree('/tmp/x')\n",
        "import requests\ndef test_net():\n    requests.get('http://example.com')\n",
    ]
    for code in unsafe_samples:
        validation, _, _, _ = validate_python_test_code(code)
        assert validation.syntax_valid is True
        assert validation.static_safe is False
        assert validation.status == TestCodeStatus.REJECTED_UNSAFE


def test_validate_python_test_code_flags_missing_test_functions() -> None:
    validation, funcs, _, _ = validate_python_test_code("def helper():\n    return 1\n")
    assert validation.syntax_valid is True
    assert validation.static_safe is True
    assert funcs == []
    assert validation.status == TestCodeStatus.NEEDS_REVIEW


def test_llm_merge_accepts_valid_override_and_rejects_unsafe_or_hallucinated() -> None:
    ctx = _sample_context()
    fallback = build_deterministic_test_code(ctx, TestCodeGenerationInput(analysis_id=42))

    valid_json = (
        '{"executive_summary": "AI refined pytest suite.", '
        '"code_overrides": {"tc_happy_1": "import pytest\\n\\ndef test_happy_refined():\\n    assert 1 + 1 == 2\\n"}, '
        '"referenced_files": ["app/orders.py"], '
        '"referenced_test_case_ids": ["tc_happy_1"]}'
    )
    merged, warnings = merge_test_code_llm_or_fallback(valid_json, fallback, ctx)
    assert merged.generation_mode == "ai_assisted"
    assert warnings == []
    assert merged.artifacts[0].generation_mode == "ai_assisted"
    assert "test_happy_refined" in merged.artifacts[0].source_code

    unsafe_json = (
        '{"executive_summary": "Unsafe", '
        '"code_overrides": {"tc_happy_1": "import os\\ndef test_bad():\\n    os.system(\'id\')\\n"}, '
        '"referenced_files": ["app/orders.py"], '
        '"referenced_test_case_ids": ["tc_happy_1"]}'
    )
    merged_unsafe, unsafe_warnings = merge_test_code_llm_or_fallback(unsafe_json, fallback, ctx)
    assert merged_unsafe.artifacts[0].source_code == fallback.artifacts[0].source_code
    assert any("unsafe" in w.lower() or "rejected" in w.lower() for w in unsafe_warnings)

    hallucinated_json = (
        '{"executive_summary": "Hallucinated", '
        '"code_overrides": {}, '
        '"referenced_files": ["nonexistent/ghost.py"], '
        '"referenced_test_case_ids": ["tc_happy_1"]}'
    )
    merged_hallucinated, hal_warnings = merge_test_code_llm_or_fallback(hallucinated_json, fallback, ctx)
    assert merged_hallucinated.generation_mode == "deterministic_fallback"
    assert hal_warnings


def test_empty_test_cases_produces_zero_artifacts_without_fabrication() -> None:
    ctx = _sample_context(with_cases=False)
    out = build_deterministic_test_code(ctx, TestCodeGenerationInput(analysis_id=42))
    assert out.artifacts == []
    assert out.summary.total_artifacts == 0
    assert out.limitations
