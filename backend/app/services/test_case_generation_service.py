"""Test Case Generation service with quality validation, deduplication, and LLM fallback."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from app.agents.context import AnalysisContext
from app.schemas.test_case_generation import (
    GeneratedTestCase,
    TestCaseCategory,
    TestCaseEvidenceReference,
    TestCaseGenerationInput,
    TestCaseGenerationOutput,
    TestCaseGenerationSummary,
    TestCaseStatus,
    TestDataRequirement,
    TestExpectedResult,
    TestPrecondition,
    TestStep,
)
from app.schemas.test_strategy import TestPriority, TestType


class _TestCaseLLMPayload(BaseModel):
    """Validated JSON structure expected from an LLM provider."""

    executive_summary: str = Field(..., min_length=1)
    additional_notes: list[str] = Field(default_factory=list)
    referenced_files: list[str] = Field(default_factory=list)
    referenced_symbols: list[str] = Field(default_factory=list)
    referenced_recommendation_ids: list[str] = Field(default_factory=list)
    referenced_finding_ids: list[int] = Field(default_factory=list)
    referenced_risk_ids: list[str] = Field(default_factory=list)


def _extract_previous_outputs(context: AnalysisContext) -> dict[str, dict[str, Any]]:
    """Retrieve prior agent outputs from previous_agent_results or execution_metadata."""
    def _get(agent_name: str, meta_key: str) -> dict[str, Any]:
        res = context.previous_agent_results.get(agent_name)
        if res is not None and res.structured_output:
            return dict(res.structured_output)
        raw = context.execution_metadata.get(meta_key)
        return dict(raw) if isinstance(raw, dict) else {}

    return {
        "test_strategy": _get("test_strategy", "latest_test_strategy_output"),
        "risk_assessment": _get("risk_assessment", "latest_risk_assessment_output"),
        "change_understanding": _get("change_understanding", "latest_change_understanding_output"),
        "dependency_impact": _get("dependency_impact", "latest_dependency_impact_output"),
    }


def _known_entities(
    context: AnalysisContext,
    prev: dict[str, dict[str, Any]],
) -> dict[str, set[Any]]:
    known_files = {str(f.get("file_path")) for f in context.changed_files if f.get("file_path")}
    for imp in context.impact_findings:
        if imp.get("affected_file_path"):
            known_files.add(str(imp["affected_file_path"]))

    known_symbols = {
        str(s.get("qualified_name") or s.get("symbol_name"))
        for s in context.changed_symbols
        if s.get("symbol_name") or s.get("qualified_name")
    }
    for s in context.changed_symbols:
        if s.get("symbol_name"):
            known_symbols.add(str(s["symbol_name"]))
    for imp in context.impact_findings:
        if imp.get("affected_component"):
            known_symbols.add(str(imp["affected_component"]))

    ts_recs = (prev.get("test_strategy") or {}).get("recommendations") or []
    known_rec_ids = {str(r["recommendation_id"]) for r in ts_recs if r.get("recommendation_id")}
    for r in ts_recs:
        for fp in r.get("affected_files") or []:
            known_files.add(str(fp))
        for sym in r.get("affected_symbols") or []:
            known_symbols.add(str(sym))

    known_finding_ids = {int(i["id"]) for i in context.impact_findings if i.get("id") is not None}
    risk_items = (prev.get("risk_assessment") or {}).get("risk_items") or []
    known_risk_ids = {str(ri["risk_id"]) for ri in risk_items if ri.get("risk_id")}

    return {
        "files": known_files,
        "symbols": known_symbols,
        "rec_ids": known_rec_ids,
        "finding_ids": known_finding_ids,
        "risk_ids": known_risk_ids,
    }


def validate_test_cases(
    cases: list[GeneratedTestCase],
    known: dict[str, set[Any]],
) -> tuple[list[GeneratedTestCase], int]:
    """Validate test case quality and entity references; reject or downgrade invalid cases."""
    validated: list[GeneratedTestCase] = []
    rejected_or_downgraded = 0

    for tc in cases:
        has_unknown_file = any(fp not in known["files"] for fp in tc.related_files)
        has_unknown_sym = any(sym not in known["symbols"] for sym in tc.related_symbols)
        has_unknown_rec = any(rid not in known["rec_ids"] for rid in tc.related_recommendation_ids)
        has_unknown_finding = any(
            fid not in known["finding_ids"] for fid in tc.related_impact_finding_ids
        )
        has_unknown_risk = any(rk not in known["risk_ids"] for rk in tc.related_risk_item_ids)

        if (
            has_unknown_file
            or has_unknown_sym
            or has_unknown_rec
            or has_unknown_finding
            or has_unknown_risk
            or not tc.expected_results
            or not tc.test_steps
        ):
            rejected_or_downgraded += 1
            continue

        updated = tc
        if not tc.evidence_references and not tc.insufficient_evidence:
            updated = tc.model_copy(
                update={
                    "insufficient_evidence": True,
                    "human_review_required": True,
                    "status": TestCaseStatus.NEEDS_REVIEW,
                }
            )
            rejected_or_downgraded += 1
        elif tc.human_review_required and tc.status == TestCaseStatus.VALIDATED:
            updated = tc.model_copy(update={"status": TestCaseStatus.NEEDS_REVIEW})

        validated.append(updated)

    return validated, rejected_or_downgraded


def consolidate_duplicate_test_cases(cases: list[GeneratedTestCase]) -> list[GeneratedTestCase]:
    """Consolidate duplicate test cases while preserving all valid supporting references."""
    buckets: dict[tuple[Any, ...], GeneratedTestCase] = {}

    for tc in cases:
        dedup_key = (
            tuple(sorted(tc.related_files)),
            tuple(sorted(tc.related_symbols)),
            tc.test_category.value,
            tc.objective.strip().lower(),
        )
        if dedup_key not in buckets:
            buckets[dedup_key] = tc
        else:
            existing = buckets[dedup_key]
            merged_recs = list(
                dict.fromkeys([*existing.related_recommendation_ids, *tc.related_recommendation_ids])
            )
            merged_findings = list(
                dict.fromkeys([*existing.related_impact_finding_ids, *tc.related_impact_finding_ids])
            )
            merged_risks = list(
                dict.fromkeys([*existing.related_risk_item_ids, *tc.related_risk_item_ids])
            )
            merged_refs = list(
                dict.fromkeys([*existing.evidence_references, *tc.evidence_references])
            )
            buckets[dedup_key] = existing.model_copy(
                update={
                    "related_recommendation_ids": merged_recs,
                    "related_impact_finding_ids": merged_findings,
                    "related_risk_item_ids": merged_risks,
                    "evidence_references": merged_refs,
                    "human_review_required": existing.human_review_required or tc.human_review_required,
                }
            )

    return list(buckets.values())


def build_deterministic_test_cases(
    context: AnalysisContext,
    task_input: TestCaseGenerationInput,
) -> TestCaseGenerationOutput:
    """Deterministically generate structured, validated test cases from TestStrategyOutput."""
    prev = _extract_previous_outputs(context)
    known = _known_entities(context, prev)
    ts_output = prev.get("test_strategy") or {}
    recommendations: list[dict[str, Any]] = list(ts_output.get("recommendations") or [])

    ev_ref_map: dict[str, TestCaseEvidenceReference] = {}

    def _add_ref(ref_id: str, source_type: str, file_path: str | None, desc: str) -> str:
        if ref_id not in ev_ref_map:
            ev_ref_map[ref_id] = TestCaseEvidenceReference(
                reference_id=ref_id,
                source_type=source_type,
                file_path=file_path,
                description=desc,
            )
        return ref_id

    if not recommendations:
        fallback_case = GeneratedTestCase(
            test_case_id="tc_1",
            title="Manual investigation: missing test strategy recommendations",
            description="No Test Strategy recommendations were found in AnalysisContext.",
            objective="Verify changed repository components and establish required test coverage.",
            test_category=TestCaseCategory.MANUAL_INVESTIGATION,
            test_type=TestType.MANUAL_REVIEW,
            priority=TestPriority.MEDIUM,
            status=TestCaseStatus.NEEDS_REVIEW,
            preconditions=[TestPrecondition(description="Repository diff or analysis context is available.")],
            test_steps=[
                TestStep(
                    step_number=1,
                    action="Run Test Strategy Agent before generating detailed test cases.",
                    expected_observation="Prioritized test recommendations become available.",
                )
            ],
            expected_results=[
                TestExpectedResult(description="Test strategy recommendations are reviewed and confirmed.")
            ],
            insufficient_evidence=True,
            generation_mode="deterministic_fallback",
            human_review_required=True,
        )
        summary = TestCaseGenerationSummary(
            total_test_cases=1,
            cases_by_category={TestCaseCategory.MANUAL_INVESTIGATION.value: 1},
            cases_by_priority={TestPriority.MEDIUM.value: 1},
            human_review_required_count=1,
            insufficient_evidence_count=1,
        )
        return TestCaseGenerationOutput(
            executive_summary=(
                "Rule-based test case generation: no test strategy recommendations found; "
                "generated 1 manual investigation case."
            ),
            generation_mode="deterministic_fallback",
            summary=summary,
            test_cases=[fallback_case],
            confidence_assessment=20.0,
            limitations=[
                "Rule-based deterministic generation only.",
                "Test Strategy Agent output was not available in AnalysisContext.",
            ],
        )

    raw_cases: list[GeneratedTestCase] = []
    case_counter = 1

    def _next_id() -> str:
        nonlocal case_counter
        cid = f"tc_{case_counter}"
        case_counter += 1
        return cid

    symbols_by_name: dict[str, dict[str, Any]] = {
        str(s.get("qualified_name") or s.get("symbol_name")): s
        for s in context.changed_symbols
    }

    for rec in recommendations:
        rec_id = str(rec.get("recommendation_id") or "")
        ttype = TestType(rec.get("test_type", TestType.UNIT.value))
        prio = TestPriority(rec.get("priority", TestPriority.MEDIUM.value))
        files = [str(f) for f in (rec.get("affected_files") or []) if str(f) in known["files"]]
        symbols = [str(s) for s in (rec.get("affected_symbols") or []) if str(s) in known["symbols"]]
        finding_ids = [
            int(fid) for fid in (rec.get("related_impact_finding_ids") or []) if int(fid) in known["finding_ids"]
        ]
        risk_ids = [
            str(rk) for rk in (rec.get("related_risk_item_ids") or []) if str(rk) in known["risk_ids"]
        ]
        refs = list(rec.get("evidence_references") or [])
        if rec_id:
            refs.append(
                _add_ref(
                    f"test_recommendation:{rec_id}",
                    "test_recommendation",
                    files[0] if files else None,
                    str(rec.get("title") or rec_id),
                )
            )
        refs = list(dict.fromkeys(refs))

        target_label = symbols[0] if symbols else (files[0] if files else "changed component")
        human_review = bool(rec.get("human_review_required", False))

        if ttype == TestType.MANUAL_REVIEW:
            raw_cases.append(
                GeneratedTestCase(
                    test_case_id=_next_id(),
                    title=f"Manual investigation: {target_label}",
                    description=str(rec.get("description") or f"Investigate {target_label}."),
                    objective=f"Confirm runtime behavior and dependency binding for {target_label}.",
                    test_category=TestCaseCategory.MANUAL_INVESTIGATION,
                    test_type=TestType.MANUAL_REVIEW,
                    priority=prio,
                    status=TestCaseStatus.NEEDS_REVIEW,
                    preconditions=[TestPrecondition(description="Access to repository source and diff.")],
                    test_steps=[
                        TestStep(step_number=1, action=f"Inspect {target_label} implementation and callers."),
                        TestStep(step_number=2, action="Document verified contract and add automated assertions."),
                    ],
                    expected_results=[
                        TestExpectedResult(description="Uncertain dependency or behavior is verified by an engineer.")
                    ],
                    related_files=files,
                    related_symbols=symbols,
                    related_recommendation_ids=[rec_id] if rec_id else [],
                    related_impact_finding_ids=finding_ids,
                    related_risk_item_ids=risk_ids,
                    evidence_references=refs,
                    insufficient_evidence=True,
                    human_review_required=True,
                )
            )
            continue

        # Primary category mapping
        cat_map = {
            TestType.API: TestCaseCategory.API,
            TestType.CONTRACT: TestCaseCategory.API,
            TestType.DATABASE: TestCaseCategory.DATABASE,
            TestType.SECURITY: TestCaseCategory.SECURITY,
            TestType.REGRESSION: TestCaseCategory.REGRESSION,
            TestType.INTEGRATION: TestCaseCategory.INTEGRATION,
            TestType.UNIT: TestCaseCategory.POSITIVE,
        }
        primary_cat = cat_map.get(ttype, TestCaseCategory.POSITIVE)

        raw_cases.append(
            GeneratedTestCase(
                test_case_id=_next_id(),
                title=f"{primary_cat.value.title()} test for {target_label}",
                description=str(rec.get("description") or f"Verify {target_label}."),
                objective=f"Verify expected {primary_cat.value.lower()} behavior of {target_label}.",
                test_category=primary_cat,
                test_type=ttype,
                priority=prio,
                status=TestCaseStatus.NEEDS_REVIEW if human_review else TestCaseStatus.VALIDATED,
                preconditions=[TestPrecondition(description=f"Target {target_label} is initialized in an isolated test environment.")],
                test_data_requirements=[
                    TestDataRequirement(name="valid_input", description=f"Valid inputs matching {target_label} contract.")
                ],
                test_steps=[
                    TestStep(step_number=1, action=f"Prepare valid test inputs for {target_label}."),
                    TestStep(step_number=2, action=f"Execute {target_label} and capture result."),
                ],
                expected_results=[
                    TestExpectedResult(
                        description=str(rec.get("expected_validation_outcome") or f"{target_label} succeeds as expected.")
                    )
                ],
                related_files=files,
                related_symbols=symbols,
                related_recommendation_ids=[rec_id] if rec_id else [],
                related_impact_finding_ids=finding_ids,
                related_risk_item_ids=risk_ids,
                evidence_references=refs,
                human_review_required=human_review,
            )
        )

        # Generate negative & boundary cases when signature/validation evidence exists
        sym_meta = symbols_by_name.get(target_label)
        has_sig_evidence = bool(sym_meta and sym_meta.get("signature_changed")) or ttype == TestType.API
        if task_input.include_negative_cases and has_sig_evidence:
            raw_cases.append(
                GeneratedTestCase(
                    test_case_id=_next_id(),
                    title=f"Negative validation test for {target_label}",
                    description=f"Verify invalid input handling for {target_label} based on modified contract.",
                    objective=f"Ensure {target_label} rejects or handles invalid inputs gracefully.",
                    test_category=TestCaseCategory.NEGATIVE,
                    test_type=ttype,
                    priority=prio,
                    status=TestCaseStatus.NEEDS_REVIEW,
                    preconditions=[TestPrecondition(description=f"Contract/signature of {target_label} is available.")],
                    test_data_requirements=[
                        TestDataRequirement(name="invalid_input", description="Malformed or out-of-contract input.")
                    ],
                    test_steps=[
                        TestStep(step_number=1, action=f"Supply invalid input to {target_label}."),
                        TestStep(step_number=2, action="Observe raised exception or validation error response."),
                    ],
                    expected_results=[
                        TestExpectedResult(description=f"{target_label} fails safely with expected error handling.")
                    ],
                    related_files=files,
                    related_symbols=symbols,
                    related_recommendation_ids=[rec_id] if rec_id else [],
                    related_impact_finding_ids=finding_ids,
                    related_risk_item_ids=risk_ids,
                    evidence_references=refs,
                    human_review_required=True,
                )
            )

        if task_input.include_boundary_cases and ttype == TestType.UNIT:
            if has_sig_evidence:
                raw_cases.append(
                    GeneratedTestCase(
                        test_case_id=_next_id(),
                        title=f"Boundary test for {target_label}",
                        description=f"Verify boundary/default parameter behavior for {target_label}.",
                        objective=f"Validate boundary and default-argument behavior of {target_label}.",
                        test_category=TestCaseCategory.BOUNDARY,
                        test_type=TestType.UNIT,
                        priority=prio,
                        status=TestCaseStatus.NEEDS_REVIEW,
                        preconditions=[TestPrecondition(description=f"Updated signature of {target_label} inspected.")],
                        test_steps=[
                            TestStep(step_number=1, action=f"Invoke {target_label} with boundary/default parameters."),
                        ],
                        expected_results=[
                            TestExpectedResult(description=f"{target_label} handles boundary values without regression.")
                        ],
                        related_files=files,
                        related_symbols=symbols,
                        related_recommendation_ids=[rec_id] if rec_id else [],
                        related_impact_finding_ids=finding_ids,
                        related_risk_item_ids=risk_ids,
                        evidence_references=refs,
                        human_review_required=True,
                    )
                )

    consolidated = consolidate_duplicate_test_cases(raw_cases)
    validated_cases, rejected_count = validate_test_cases(consolidated, known)
    validated_cases = validated_cases[: task_input.max_test_cases]

    by_cat: dict[str, int] = {}
    by_prio: dict[str, int] = {p.value: 0 for p in TestPriority}
    hr_count = 0
    insuff_count = 0
    for tc in validated_cases:
        by_cat[tc.test_category.value] = by_cat.get(tc.test_category.value, 0) + 1
        by_prio[tc.priority.value] = by_prio.get(tc.priority.value, 0) + 1
        if tc.human_review_required:
            hr_count += 1
        if tc.insufficient_evidence:
            insuff_count += 1

    summary = TestCaseGenerationSummary(
        total_test_cases=len(validated_cases),
        cases_by_category=by_cat,
        cases_by_priority=by_prio,
        human_review_required_count=hr_count,
        insufficient_evidence_count=insuff_count,
        rejected_or_downgraded_count=rejected_count,
    )

    avg_conf = 80.0 if validated_cases and insuff_count == 0 else (55.0 if validated_cases else 20.0)
    exec_summary = (
        f"Rule-based test case generation: produced {len(validated_cases)} structured test case(s) "
        f"from {len(recommendations)} strategy recommendation(s) ({hr_count} flagged for human review)."
    )

    return TestCaseGenerationOutput(
        executive_summary=exec_summary,
        generation_mode="deterministic_fallback",
        summary=summary,
        test_cases=validated_cases,
        evidence_references=list(ev_ref_map.values()),
        confidence_assessment=avg_conf,
        limitations=[
            "Rule-based deterministic test case generation used.",
            "Generated test cases are reviewable definitions and have not been executed.",
        ],
    )


def build_test_case_generation_prompt(
    context: AnalysisContext,
    deterministic: TestCaseGenerationOutput,
) -> str:
    """Build a bounded, secret-free prompt for LLM-assisted test case refinement."""
    prev = _extract_previous_outputs(context)
    ts_recs = ((prev.get("test_strategy") or {}).get("recommendations") or [])[:15]
    risk_items = ((prev.get("risk_assessment") or {}).get("risk_items") or [])[:10]
    cu_summary = (prev.get("change_understanding") or {}).get("executive_summary")

    payload = {
        "analysis_id": context.analysis_id,
        "change_understanding_summary": cu_summary,
        "top_recommendations": ts_recs,
        "top_changed_components": context.changed_symbols[:15],
        "top_impact_findings": context.impact_findings[:15],
        "top_risk_items": risk_items,
        "summary": deterministic.summary.model_dump(),
    }
    return (
        "Summarize the generated test cases using ONLY the provided artifacts. Do NOT invent "
        "files, symbols, endpoints, recommendation IDs, finding IDs, or risk IDs. Return ONLY valid "
        "JSON with keys: executive_summary (string), additional_notes (list of strings), "
        "referenced_files (list of strings), referenced_symbols (list of strings), "
        "referenced_recommendation_ids (list of strings), referenced_finding_ids (list of ints), "
        "referenced_risk_ids (list of strings).\n\n"
        f"{json.dumps(payload)}"
    )


def merge_test_case_llm_or_fallback(
    llm_content: str,
    fallback: TestCaseGenerationOutput,
    context: AnalysisContext,
) -> tuple[TestCaseGenerationOutput, list[str]]:
    """Validate structured LLM JSON output and reject any unsupported references."""
    warnings: list[str] = []
    stripped = llm_content.strip()
    if stripped.startswith("[mock:"):
        warnings.append(
            "Mock LLM provider active; using deterministic test case generation."
        )
        return fallback, warnings

    try:
        parsed = json.loads(stripped)
        payload = _TestCaseLLMPayload.model_validate(parsed)
    except Exception:
        warnings.append(
            "LLM returned malformed or non-JSON output; reverted to deterministic test case fallback."
        )
        return fallback, warnings

    prev = _extract_previous_outputs(context)
    known = _known_entities(context, prev)

    if (
        any(fp not in known["files"] for fp in payload.referenced_files)
        or any(sym not in known["symbols"] for sym in payload.referenced_symbols)
        or any(rid not in known["rec_ids"] for rid in payload.referenced_recommendation_ids)
        or any(fid not in known["finding_ids"] for fid in payload.referenced_finding_ids)
        or any(rk not in known["risk_ids"] for rk in payload.referenced_risk_ids)
    ):
        warnings.append(
            "LLM referenced unsupported files, symbols, or IDs; rejected AI narrative and reverted to deterministic fallback."
        )
        return fallback, warnings

    updated_cases = [
        tc.model_copy(update={"generation_mode": "ai_assisted"})
        for tc in fallback.test_cases
    ]
    merged = fallback.model_copy(
        update={
            "executive_summary": payload.executive_summary,
            "generation_mode": "ai_assisted",
            "test_cases": updated_cases,
            "limitations": [
                "AI-assisted test case summary validated against persisted analysis artifacts.",
                "Generated test cases are reviewable definitions and have not been executed.",
            ],
        }
    )
    return merged, warnings
