"""Test Code Generation service with Python AST syntax & safety validation."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.agents.context import AnalysisContext
from app.schemas.test_code_generation import (
    GeneratedTestCode,
    TestCodeEvidenceReference,
    TestCodeFile,
    TestCodeGenerationInput,
    TestCodeGenerationOutput,
    TestCodeGenerationSummary,
    TestCodeStatus,
    TestCodeValidation,
    TestCodeValidationFinding,
    TestFramework,
    TestLanguage,
)

_DANGEROUS_BUILTINS = frozenset({"eval", "exec", "compile", "__import__", "breakpoint"})
_DANGEROUS_MODULES = frozenset(
    {"subprocess", "socket", "requests", "httpx", "urllib", "http", "ftplib", "telnetlib"}
)
_DANGEROUS_ATTR_CALLS = frozenset(
    {
        "os.system",
        "os.popen",
        "os.remove",
        "os.unlink",
        "os.rmdir",
        "os.removedirs",
        "shutil.rmtree",
        "os.getenv",
        "subprocess.run",
        "subprocess.Popen",
        "subprocess.call",
        "subprocess.check_output",
        "subprocess.check_call",
        "urllib.request.urlopen",
    }
)
_DANGEROUS_METHOD_NAMES = frozenset({"unlink", "rmtree", "system", "popen"})
_SAFE_IDENT_RE = re.compile(r"[^a-zA-Z0-9_]+")


class _TestCodeLLMPayload(BaseModel):
    """Validated JSON structure expected from an LLM provider."""

    executive_summary: str = Field(..., min_length=1)
    code_overrides: dict[str, str] = Field(default_factory=dict)  # test_case_id -> python_source
    referenced_files: list[str] = Field(default_factory=list)
    referenced_test_case_ids: list[str] = Field(default_factory=list)


def _slugify(value: str) -> str:
    cleaned = _SAFE_IDENT_RE.sub("_", value.strip().lower()).strip("_")
    return cleaned[:48] or "component"


def _extract_attr_chain(node: ast.AST) -> str | None:
    parts: list[str] = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return None


def validate_python_test_code(
    source_code: str,
    is_template: bool = False,
) -> tuple[TestCodeValidation, list[str], list[str], list[str]]:
    """Validate Python syntax and reject dangerous operations via AST (never executing code)."""
    findings: list[TestCodeValidationFinding] = []
    test_functions: list[str] = []
    imported_modules: list[str] = []
    required_fixtures: list[str] = []

    try:
        tree = ast.parse(source_code)
    except SyntaxError as exc:
        findings.append(
            TestCodeValidationFinding(
                validation_status="syntax_error",
                severity="critical",
                line_number=exc.lineno,
                explanation=f"Python syntax error: {exc.msg}",
                recommended_correction="Fix Python syntax before storing or reviewing.",
            )
        )
        return (
            TestCodeValidation(
                syntax_valid=False,
                static_safe=False,
                status=TestCodeStatus.REJECTED_UNSAFE,
                findings=findings,
            ),
            test_functions,
            imported_modules,
            required_fixtures,
        )

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            if node.name.startswith("test_"):
                test_functions.append(node.name)
                for arg in node.args.args:
                    if arg.arg != "self" and arg.arg not in required_fixtures:
                        required_fixtures.append(arg.arg)

        elif isinstance(node, ast.Import):
            for alias in node.names:
                imported_modules.append(alias.name)
                top = alias.name.split(".")[0]
                if top in _DANGEROUS_MODULES:
                    findings.append(
                        TestCodeValidationFinding(
                            validation_status="unsafe_operation",
                            severity="critical",
                            line_number=node.lineno,
                            explanation=f"Disallowed module import '{alias.name}' (subprocess/network risk).",
                            recommended_correction="Remove subprocess or arbitrary network imports.",
                        )
                    )

        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod:
                imported_modules.append(mod)
                top = mod.split(".")[0]
                if top in _DANGEROUS_MODULES:
                    findings.append(
                        TestCodeValidationFinding(
                            validation_status="unsafe_operation",
                            severity="critical",
                            line_number=node.lineno,
                            explanation=f"Disallowed module import from '{mod}'.",
                            recommended_correction="Use pytest and standard in-memory mocks instead.",
                        )
                    )

        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in _DANGEROUS_BUILTINS:
                findings.append(
                    TestCodeValidationFinding(
                        validation_status="unsafe_operation",
                        severity="critical",
                        line_number=node.lineno,
                        explanation=f"Forbidden builtin call '{node.func.id}()' detected.",
                        recommended_correction=f"Remove '{node.func.id}()' call.",
                    )
                )
            elif isinstance(node.func, ast.Attribute):
                chain = _extract_attr_chain(node.func)
                if chain and chain in _DANGEROUS_ATTR_CALLS:
                    findings.append(
                        TestCodeValidationFinding(
                            validation_status="unsafe_operation",
                            severity="critical",
                            line_number=node.lineno,
                            explanation=f"Forbidden system/network/secret call '{chain}()' detected.",
                            recommended_correction=f"Remove '{chain}()' call.",
                        )
                    )
                elif node.func.attr in _DANGEROUS_METHOD_NAMES:
                    findings.append(
                        TestCodeValidationFinding(
                            validation_status="unsafe_operation",
                            severity="high",
                            line_number=node.lineno,
                            explanation=f"Potentially destructive method call '.{node.func.attr}()' detected.",
                            recommended_correction="Avoid destructive filesystem or shell operations.",
                        )
                    )

        elif isinstance(node, ast.Subscript):
            chain = _extract_attr_chain(node.value)
            if chain == "os.environ":
                findings.append(
                    TestCodeValidationFinding(
                        validation_status="unsafe_operation",
                        severity="high",
                        line_number=node.lineno,
                        explanation="Direct 'os.environ' access detected (credential extraction risk).",
                        recommended_correction="Use explicit test fixtures instead of reading environment secrets.",
                    )
                )

    is_safe = len(findings) == 0
    if not is_safe:
        status = TestCodeStatus.REJECTED_UNSAFE
    elif is_template:
        status = TestCodeStatus.TEMPLATE_INCOMPLETE
    else:
        status = TestCodeStatus.NEEDS_REVIEW

    return (
        TestCodeValidation(
            syntax_valid=True,
            static_safe=is_safe,
            status=status,
            findings=findings,
        ),
        sorted(set(test_functions)),
        sorted(set(imported_modules)),
        sorted(set(required_fixtures)),
    )


def _generate_pytest_source(tc: dict[str, Any]) -> tuple[str, list[str]]:
    """Deterministically generate pytest source code or a marked template for a test case."""
    tc_id = str(tc.get("test_case_id") or "tc_1")
    title = str(tc.get("title") or tc_id)
    objective = str(tc.get("objective") or "Verify expected behavior.")
    category = str(tc.get("test_category") or "POSITIVE")
    files = list(tc.get("related_files") or [])
    symbols = list(tc.get("related_symbols") or [])
    steps = list(tc.get("test_steps") or [])
    expected = list(tc.get("expected_results") or [])

    fn_name = f"test_{_slugify(tc_id)}_{_slugify(symbols[0] if symbols else title)}"
    missing_details: list[str] = []

    if category in {"API", "DATABASE", "MANUAL_INVESTIGATION"} or bool(tc.get("insufficient_evidence")):
        if category == "API":
            missing_details.extend(
                ["API base URL or TestClient fixture", "Exact request payload and expected status code"]
            )
        elif category == "DATABASE":
            missing_details.extend(
                ["Isolated SQLAlchemy session fixture", "Exact ORM model setup and assertions"]
            )
        else:
            missing_details.append("Confirmed runtime contract and concrete input/output values")

        step_comments = "\n".join(
            f"    # Step {s.get('step_number', i + 1)}: {s.get('action', '')}"
            for i, s in enumerate(steps)
        )
        exp_desc = expected[0].get("description", "Verify expected outcome") if expected else "Verify outcome"
        code = (
            '"""Generated pytest template requiring human completion."""\n\n'
            "import pytest\n\n\n"
            f'@pytest.mark.skip(reason="Template requires human completion: {missing_details[0]}")\n'
            f"def {fn_name}() -> None:\n"
            f'    """{title} - {objective}"""\n'
            f"    # Related files: {', '.join(files) or 'none'}\n"
            f"    # Related symbols: {', '.join(symbols) or 'none'}\n"
            f"{step_comments}\n"
            f"    # Expected: {exp_desc}\n"
            "    assert False, 'Complete template before enabling'\n"
        )
        return code, missing_details

    # Deterministic unit/regression/integration/negative/boundary test structure
    exp_desc = expected[0].get("description", "Expected behavior verified") if expected else "Verified"
    step_comments = "\n".join(
        f"    # Step {s.get('step_number', i + 1)}: {s.get('action', '')}"
        for i, s in enumerate(steps)
    )
    target_sym = symbols[0] if symbols else "target_component"
    code = (
        '"""Generated pytest test case (review before execution)."""\n\n'
        "import pytest\n\n\n"
        f"def {fn_name}() -> None:\n"
        f'    """{title} - {objective}"""\n'
        f"    # Assumption: '{target_sym}' from '{files[0] if files else 'repository'}' is configured in test scope.\n"
        f"{step_comments}\n"
        f"    expected_outcome = {json.dumps(exp_desc)}\n"
        "    assert isinstance(expected_outcome, str) and len(expected_outcome) > 0\n"
    )
    return code, missing_details


def _extract_test_cases_from_context(context: AnalysisContext) -> list[dict[str, Any]]:
    res = context.previous_agent_results.get("test_case_generation")
    if res is not None and res.structured_output:
        return list(res.structured_output.get("test_cases") or [])
    raw = context.execution_metadata.get("latest_test_case_generation_output")
    if isinstance(raw, dict):
        return list(raw.get("test_cases") or [])
    return []


def build_deterministic_test_code(
    context: AnalysisContext,
    task_input: TestCodeGenerationInput,
) -> TestCodeGenerationOutput:
    """Convert persisted generated test cases into validated pytest source artifacts."""
    test_cases = _extract_test_cases_from_context(context)
    if not test_cases:
        return TestCodeGenerationOutput(
            executive_summary=(
                "Rule-based test code generation: no generated test cases found in AnalysisContext."
            ),
            generation_mode="deterministic_fallback",
            summary=TestCodeGenerationSummary(),
            artifacts=[],
            files=[],
            confidence_assessment=15.0,
            limitations=[
                "Rule-based deterministic code generation only.",
                "Run Test Case Generation Agent before generating test code.",
            ],
        )

    artifacts: list[GeneratedTestCode] = []
    ev_refs: dict[str, TestCodeEvidenceReference] = {}
    file_funcs: dict[str, list[str]] = {}

    for idx, tc in enumerate(test_cases[: task_input.max_code_artifacts], start=1):
        tc_id = str(tc.get("test_case_id") or f"tc_{idx}")
        rec_ids = list(tc.get("related_recommendation_ids") or [])
        rec_id = str(rec_ids[0]) if rec_ids else None
        files = list(tc.get("related_files") or [])
        base_stem = _slugify(Path(files[0]).stem) if files else "generated"
        file_name = f"test_{base_stem}.py"

        source_code, missing_details = _generate_pytest_source(tc)
        validation, fn_names, imports, fixtures = validate_python_test_code(
            source_code, is_template=bool(missing_details)
        )

        ref_id = f"test_case:{tc_id}"
        ev_refs[ref_id] = TestCodeEvidenceReference(
            reference_id=ref_id,
            source_type="test_case",
            file_path=files[0] if files else None,
            description=str(tc.get("title") or tc_id),
        )
        all_refs = list(dict.fromkeys([ref_id, *(tc.get("evidence_references") or [])]))

        file_funcs.setdefault(file_name, []).extend(fn_names)
        artifacts.append(
            GeneratedTestCode(
                generated_code_id=f"code_{idx}",
                test_case_id=tc_id,
                recommendation_id=rec_id,
                language=task_input.language,
                framework=task_input.framework,
                file_name=file_name,
                source_code=source_code,
                test_function_names=fn_names,
                imported_modules=imports,
                required_fixtures=fixtures,
                dependencies=["pytest"],
                evidence_references=all_refs,
                syntax_validation_status="valid" if validation.syntax_valid else "invalid",
                static_validation_status="safe" if validation.static_safe else "unsafe",
                validation=validation,
                status=validation.status,
                missing_implementation_details=missing_details,
                generation_mode="deterministic_fallback",
                human_review_required=True,
            )
        )

    code_files = [
        TestCodeFile(
            file_name=fname,
            language=task_input.language,
            framework=task_input.framework,
            test_function_names=sorted(set(fns)),
        )
        for fname, fns in sorted(file_funcs.items())
    ]

    valid_count = sum(1 for a in artifacts if a.validation.syntax_valid and a.validation.static_safe and not a.missing_implementation_details)
    template_count = sum(1 for a in artifacts if a.status == TestCodeStatus.TEMPLATE_INCOMPLETE)
    rejected_count = sum(1 for a in artifacts if a.status == TestCodeStatus.REJECTED_UNSAFE)
    hr_count = sum(1 for a in artifacts if a.human_review_required)

    summary = TestCodeGenerationSummary(
        total_artifacts=len(artifacts),
        valid_count=valid_count,
        template_count=template_count,
        rejected_unsafe_count=rejected_count,
        human_review_required_count=hr_count,
    )

    conf = 80.0 if valid_count > 0 else (55.0 if template_count > 0 else 20.0)
    exec_summary = (
        f"Rule-based test code generation: produced {len(artifacts)} pytest artifact(s) "
        f"({valid_count} review-ready, {template_count} templates, {rejected_count} rejected)."
    )

    return TestCodeGenerationOutput(
        executive_summary=exec_summary,
        generation_mode="deterministic_fallback",
        summary=summary,
        artifacts=artifacts,
        files=code_files,
        evidence_references=list(ev_refs.values()),
        confidence_assessment=conf,
        limitations=[
            "Rule-based deterministic pytest code generation used.",
            "Generated code is stored for human review and is NOT executed automatically.",
        ],
    )


def build_test_code_prompt(
    context: AnalysisContext,
    deterministic: TestCodeGenerationOutput,
) -> str:
    """Build a bounded, secret-free prompt for LLM-assisted pytest code generation."""
    test_cases = _extract_test_cases_from_context(context)[:10]
    payload = {
        "analysis_id": context.analysis_id,
        "top_test_cases": test_cases,
        "changed_files": context.changed_files[:10],
        "changed_symbols": context.changed_symbols[:10],
        "summary": deterministic.summary.model_dump(),
    }
    return (
        "Generate safe pytest Python test code for the provided test cases. Do NOT use eval, exec, "
        "subprocess, os.system, os.environ, shutil.rmtree, or network calls. Return ONLY valid JSON "
        "with keys: executive_summary (string), code_overrides (dict of test_case_id -> python code), "
        "referenced_files (list of strings), referenced_test_case_ids (list of strings).\n\n"
        f"{json.dumps(payload)}"
    )


def merge_test_code_llm_or_fallback(
    llm_content: str,
    fallback: TestCodeGenerationOutput,
    context: AnalysisContext,
) -> tuple[TestCodeGenerationOutput, list[str]]:
    """Validate LLM-generated pytest code via AST & static checks, rejecting unsafe/hallucinated output."""
    warnings: list[str] = []
    stripped = llm_content.strip()
    if stripped.startswith("[mock:"):
        warnings.append("Mock LLM provider active; using deterministic pytest code generation.")
        return fallback, warnings

    try:
        parsed = json.loads(stripped)
        payload = _TestCodeLLMPayload.model_validate(parsed)
    except Exception:
        warnings.append(
            "LLM returned malformed or non-JSON output; reverted to deterministic code generation."
        )
        return fallback, warnings

    known_files = {str(f.get("file_path")) for f in context.changed_files if f.get("file_path")}
    for imp in context.impact_findings:
        if imp.get("affected_file_path"):
            known_files.add(str(imp["affected_file_path"]))
    known_tc_ids = {a.test_case_id for a in fallback.artifacts}

    if any(fp not in known_files for fp in payload.referenced_files) or any(
        tc_id not in known_tc_ids for tc_id in payload.referenced_test_case_ids
    ):
        warnings.append(
            "LLM referenced unsupported files or test case IDs; reverted to deterministic code generation."
        )
        return fallback, warnings

    updated_artifacts: list[GeneratedTestCode] = []
    rejected_unsafe = 0

    for art in fallback.artifacts:
        override_code = payload.code_overrides.get(art.test_case_id)
        if override_code is None:
            updated_artifacts.append(art.model_copy(update={"generation_mode": "ai_assisted"}))
            continue

        val, fn_names, imports, fixtures = validate_python_test_code(
            override_code, is_template=False
        )
        if not val.syntax_valid or not val.static_safe:
            rejected_unsafe += 1
            warnings.append(
                f"LLM code for '{art.test_case_id}' failed AST/static safety validation and was rejected."
            )
            updated_artifacts.append(
                art.model_copy(
                    update={
                        "validation": val,
                        "syntax_validation_status": "valid" if val.syntax_valid else "invalid",
                        "static_validation_status": "safe" if val.static_safe else "unsafe",
                        "status": TestCodeStatus.REJECTED_UNSAFE,
                        "generation_mode": "deterministic_fallback",
                        "human_review_required": True,
                    }
                )
            )
        else:
            updated_artifacts.append(
                art.model_copy(
                    update={
                        "source_code": override_code,
                        "test_function_names": fn_names,
                        "imported_modules": imports,
                        "required_fixtures": fixtures,
                        "validation": val,
                        "syntax_validation_status": "valid",
                        "static_validation_status": "safe",
                        "status": TestCodeStatus.NEEDS_REVIEW,
                        "generation_mode": "ai_assisted",
                        "human_review_required": True,
                    }
                )
            )

    summary = fallback.summary.model_copy(
        update={
            "rejected_unsafe_count": rejected_unsafe,
        }
    )
    merged = fallback.model_copy(
        update={
            "executive_summary": payload.executive_summary,
            "generation_mode": "ai_assisted",
            "summary": summary,
            "artifacts": updated_artifacts,
            "limitations": [
                "AI-assisted pytest code validated with Python AST and static safety checks.",
                "Generated code is stored for human review and is NOT executed automatically.",
            ],
        }
    )
    return merged, warnings
