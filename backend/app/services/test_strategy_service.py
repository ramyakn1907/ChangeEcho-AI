"""Deterministic Test Strategy generation, prioritization, and coverage gap service."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from app.agents.context import AnalysisContext
from app.schemas.test_strategy import (
    CoverageGapStatus,
    TestCoverageGap,
    TestEvidenceReference,
    TestPriority,
    TestRecommendation,
    TestScenario,
    TestStrategyInput,
    TestStrategyOutput,
    TestStrategySummary,
    TestType,
)


class _TestStrategyLLMPayload(BaseModel):
    """Validated JSON structure expected from an LLM provider."""

    executive_summary: str = Field(..., min_length=1)
    additional_notes: list[str] = Field(default_factory=list)
    referenced_files: list[str] = Field(default_factory=list)
    referenced_finding_ids: list[int] = Field(default_factory=list)


def calculate_test_priority_score(
    impact_score: float | None,
    risk_score: float | None,
    dependency_distance: int | None,
    evidence_confidence: float | None,
) -> tuple[float, TestPriority, str]:
    """Deterministic 0-100 testing priority score (distinct from failure probability)."""
    eff_impact = float(impact_score) if impact_score is not None else 35.0
    eff_risk = float(risk_score) if risk_score is not None else 35.0
    eff_conf = float(evidence_confidence) if evidence_confidence is not None else 30.0
    dist = dependency_distance if dependency_distance is not None and dependency_distance >= 1 else 1
    dist_weight = 10.0 if dist <= 1 else max(2.0, 10.0 / dist)

    raw = eff_impact * 0.45 + eff_risk * 0.30 + dist_weight + eff_conf * 0.15
    score = round(max(0.0, min(100.0, raw)), 2)

    if score >= 80.0:
        tier = TestPriority.CRITICAL
    elif score >= 60.0:
        tier = TestPriority.HIGH
    elif score >= 40.0:
        tier = TestPriority.MEDIUM
    else:
        tier = TestPriority.LOW

    explanation = (
        f"Priority {tier.value} ({score}/100) from impact={eff_impact}, "
        f"risk={eff_risk}, distance={dist}, confidence={eff_conf}."
    )
    return score, tier, explanation


def _is_api_file(file_path: str) -> bool:
    low = file_path.lower()
    return "/api/" in low or low.startswith("api/") or "/routes" in low or "/schemas/" in low


def _is_db_file(file_path: str) -> bool:
    low = file_path.lower()
    return "/db/" in low or low.startswith("db/") or "models.py" in low or "migration" in low


def _is_security_relevant(file_path: str, symbol_name: str = "") -> bool:
    combined = f"{file_path} {symbol_name}".lower()
    return any(tok in combined for tok in ("auth", "token", "secret", "password", "permission", "security"))


def build_deterministic_test_strategy(
    context: AnalysisContext,
    task_input: TestStrategyInput,
) -> TestStrategyOutput:
    """Generate prioritized, evidence-grounded test recommendations and coverage gaps."""
    ev_ref_map: dict[str, TestEvidenceReference] = {}

    def _add_ref(ref_id: str, source_type: str, file_path: str | None, desc: str) -> str:
        if ref_id not in ev_ref_map:
            ev_ref_map[ref_id] = TestEvidenceReference(
                reference_id=ref_id,
                source_type=source_type,
                file_path=file_path,
                description=desc,
            )
        return ref_id

    if not context.changed_files and not context.changed_symbols and not context.impact_findings:
        return TestStrategyOutput(
            executive_summary=(
                "Rule-based test strategy: insufficient repository change or impact evidence "
                "to recommend targeted tests."
            ),
            analysis_mode="deterministic_fallback",
            strategy_summary=TestStrategySummary(),
            recommendations=[],
            coverage_gaps=[
                TestCoverageGap(
                    gap_id="gap_1",
                    component="repository",
                    gap_status=CoverageGapStatus.UNKNOWN_COVERAGE,
                    description="No changed files, symbols, or impact findings are available in AnalysisContext.",
                    recommended_action="Run change detection, graph construction, and impact analysis first.",
                )
            ],
            confidence_assessment=15.0,
            limitations=[
                "Rule-based deterministic strategy only.",
                "No changed files or impact findings were present in AnalysisContext.",
            ],
        )

    risk_by_finding: dict[int, dict[str, Any]] = {
        int(rf["finding_id"]): rf
        for rf in context.risk_findings
        if rf.get("finding_id") is not None
    }

    # Keyed by (target_component, TestType) for consolidation
    rec_buckets: dict[tuple[str, TestType], dict[str, Any]] = {}

    def _upsert_rec(
        component: str,
        test_type: TestType,
        title: str,
        description: str,
        reason: str,
        expected_outcome: str,
        score: float,
        priority: TestPriority,
        priority_expl: str,
        file_path: str | None,
        symbol_name: str | None,
        finding_id: int | None,
        dep_path: list[str] | None,
        refs: list[str],
        human_review: bool,
        scenario: TestScenario | None,
    ) -> None:
        key = (component, test_type)
        if key not in rec_buckets:
            rec_buckets[key] = {
                "component": component,
                "test_type": test_type,
                "title": title,
                "description": description,
                "reason": reason,
                "expected_outcome": expected_outcome,
                "score": score,
                "priority": priority,
                "priority_expl": priority_expl,
                "files": {file_path} if file_path else set(),
                "symbols": {symbol_name} if symbol_name else set(),
                "finding_ids": [finding_id] if finding_id is not None else [],
                "paths": [dep_path] if dep_path else [],
                "refs": list(dict.fromkeys(refs)),
                "human_review": human_review,
                "scenarios": {scenario.scenario_title: scenario} if scenario else {},
            }
        else:
            b = rec_buckets[key]
            if score > b["score"]:
                b["score"] = score
                b["priority"] = priority
                b["priority_expl"] = priority_expl
            b["human_review"] = b["human_review"] or human_review
            if file_path:
                b["files"].add(file_path)
            if symbol_name:
                b["symbols"].add(symbol_name)
            if finding_id is not None and finding_id not in b["finding_ids"]:
                b["finding_ids"].append(finding_id)
            if dep_path and dep_path not in b["paths"]:
                b["paths"].append(dep_path)
            for r in refs:
                if r not in b["refs"]:
                    b["refs"].append(r)
            if scenario and scenario.scenario_title not in b["scenarios"]:
                b["scenarios"][scenario.scenario_title] = scenario

    # 1. File-level rules (API, Database, Security)
    for cf in context.changed_files:
        fp = str(cf.get("file_path") or "")
        if not fp:
            continue
        f_ref = _add_ref(
            f"changed_file:{cf.get('id', fp)}",
            "changed_file",
            fp,
            f"{cf.get('change_type')} file {fp}",
        )
        score, prio, p_expl = calculate_test_priority_score(50.0, 50.0, 1, 75.0)

        if _is_api_file(fp):
            scen = TestScenario(
                scenario_title=f"Validate API contract for {fp}",
                objective=f"Verify HTTP status codes and schema validation for endpoints in {fp}.",
                preconditions=[f"Modified file {fp} is loaded in test client."],
                test_steps=[
                    "Send valid request payload and verify expected 2xx response schema.",
                    "Send invalid payload and verify 422 validation error.",
                ],
                expected_result="Endpoints conform to updated request/response schemas.",
                related_changed_component=fp,
                supporting_evidence=[f_ref],
            )
            _upsert_rec(
                fp,
                TestType.API,
                f"API & contract tests for {fp}",
                f"Verify API endpoints and Pydantic schemas affected by changes in {fp}.",
                f"Modified file '{fp}' belongs to the API/schema layer.",
                "API routes return expected status codes and validated response schemas.",
                score,
                prio,
                p_expl,
                fp,
                None,
                None,
                None,
                [f_ref],
                False,
                scen if task_input.include_scenarios else None,
            )

        if _is_db_file(fp):
            db_score, db_prio, db_expl = calculate_test_priority_score(65.0, 65.0, 1, 80.0)
            scen = TestScenario(
                scenario_title=f"Validate database schema & persistence for {fp}",
                objective=f"Verify ORM models, constraints, and migration-free initialization for {fp}.",
                preconditions=["Isolated temporary SQLite database initialized."],
                test_steps=[
                    "Initialize schema on fresh and existing SQLite databases.",
                    "Perform CRUD and relationship persistence checks.",
                ],
                expected_result="Models persist and query without constraint or schema errors.",
                related_changed_component=fp,
                supporting_evidence=[f_ref],
            )
            _upsert_rec(
                fp,
                TestType.DATABASE,
                f"Database & persistence tests for {fp}",
                f"Verify SQLAlchemy models, foreign keys, and schema updates in {fp}.",
                f"Modified file '{fp}' defines database models or session initialization.",
                "Database schema and CRUD operations succeed with integrity preserved.",
                db_score,
                db_prio,
                db_expl,
                fp,
                None,
                None,
                None,
                [f_ref],
                False,
                scen if task_input.include_scenarios else None,
            )

        if _is_security_relevant(fp):
            sec_score, sec_prio, sec_expl = calculate_test_priority_score(70.0, 70.0, 1, 70.0)
            scen = TestScenario(
                scenario_title=f"Security validation for {fp}",
                objective=f"Verify authentication, authorization, and secret-handling controls in {fp}.",
                preconditions=["Test environment configured without production secrets."],
                test_steps=[
                    "Verify unauthorized requests are rejected.",
                    "Confirm secrets/tokens are never exposed in logs or responses.",
                ],
                expected_result="Access controls hold and no credentials leak.",
                related_changed_component=fp,
                supporting_evidence=[f_ref],
            )
            _upsert_rec(
                fp,
                TestType.SECURITY,
                f"Security & access-control tests for {fp}",
                f"Validate security-sensitive logic modified in {fp}.",
                f"Modified file '{fp}' touches authentication, token, or permission logic.",
                "Security boundaries hold under negative and boundary inputs.",
                sec_score,
                sec_prio,
                sec_expl,
                fp,
                None,
                None,
                None,
                [f_ref],
                True,
                scen if task_input.include_scenarios else None,
            )

    # 2. Symbol-level rules (Unit tests for changed functions/methods/classes)
    for sym in context.changed_symbols:
        fp = str(sym.get("file_path") or "")
        qname = str(sym.get("qualified_name") or sym.get("symbol_name") or "")
        stype = str(sym.get("symbol_type") or "function")
        if stype == "import" or sym.get("symbol_change_type") == "deleted":
            continue
        sym_ref = _add_ref(
            f"changed_symbol:{sym.get('id', qname)}",
            "changed_symbol",
            fp or None,
            f"{sym.get('symbol_change_type')} {stype} {qname}",
        )
        sig_changed = bool(sym.get("signature_changed"))
        score, prio, p_expl = calculate_test_priority_score(
            70.0 if sig_changed else 50.0,
            65.0 if sig_changed else 45.0,
            1,
            85.0,
        )
        scen = TestScenario(
            scenario_title=f"Unit test {qname} behavior and edge cases",
            objective=f"Verify {stype} '{qname}' handles valid, boundary, and error inputs.",
            preconditions=[f"Target symbol '{qname}' imported from '{fp}'."],
            test_steps=[
                f"Invoke '{qname}' with representative valid inputs.",
                f"Invoke '{qname}' with boundary/invalid inputs and assert expected behavior.",
            ],
            expected_result=f"'{qname}' returns expected results without unhandled exceptions.",
            related_changed_component=qname,
            supporting_evidence=[sym_ref],
        )
        _upsert_rec(
            qname,
            TestType.UNIT,
            f"Unit tests for {qname}",
            f"Test modified {stype} '{qname}' in {fp}" + (" (signature changed)." if sig_changed else "."),
            f"Symbol '{qname}' was {sym.get('symbol_change_type')} in {fp}.",
            f"'{qname}' behaves correctly across normal and boundary cases.",
            score,
            prio,
            p_expl,
            fp or None,
            qname,
            None,
            None,
            [sym_ref],
            False,
            scen if task_input.include_scenarios else None,
        )

    # 3. Impact & Risk finding rules (Regression, Integration, Manual Review)
    for imp in context.impact_findings:
        fid = imp.get("id")
        comp = str(imp.get("affected_component") or "unknown_component")
        fp = imp.get("affected_file_path")
        risk_entry = risk_by_finding.get(int(fid)) if fid is not None else None
        imp_score = float(imp.get("impact_score") or 50.0)
        r_score = float(risk_entry["risk_score"]) if risk_entry and risk_entry.get("risk_score") is not None else None
        ev_conf = float(
            risk_entry["evidence_confidence_score"]
            if risk_entry and risk_entry.get("evidence_confidence_score") is not None
            else (imp.get("evidence_confidence_score") or 40.0)
        )
        dist = int(imp.get("dependency_distance") or 1)
        impact_path = imp.get("impact_path") or {}
        path_nodes = list(impact_path.get("path_nodes") or [])
        rel_types = set(impact_path.get("relationship_types") or [])

        refs: list[str] = []
        if fid is not None:
            refs.append(_add_ref(f"impact_finding:{fid}", "impact_finding", fp, comp))

        ev_strength = str((risk_entry or {}).get("evidence_strength") or "")
        is_weak = ev_strength in {"weak", "insufficient", "conflicting"} or imp.get("impact_type") == "unresolved"

        score, prio, p_expl = calculate_test_priority_score(imp_score, r_score, dist, ev_conf)

        if is_weak:
            scen = TestScenario(
                scenario_title=f"Manual investigation of unresolved/weak impact on {comp}",
                objective=f"Confirm whether '{comp}' is actually affected by the change.",
                preconditions=["Evidence is incomplete or statically unresolved."],
                test_steps=[
                    f"Inspect '{comp}' in '{fp or 'unknown file'}' manually.",
                    "Verify runtime call binding and determine required automated tests.",
                ],
                expected_result="Impact relationship is confirmed or ruled out with evidence.",
                related_changed_component=comp,
                supporting_evidence=refs,
                is_manual_investigation=True,
            )
            _upsert_rec(
                comp,
                TestType.MANUAL_REVIEW,
                f"Manual review for {comp}",
                f"Investigate {comp}; supporting evidence is {ev_strength or 'unresolved'}.",
                "Weak, conflicting, or unresolved dependency evidence prevents confident automation.",
                "Engineers confirm whether downstream coupling is active at runtime.",
                score,
                prio,
                p_expl,
                fp,
                comp,
                int(fid) if fid is not None else None,
                path_nodes or None,
                refs,
                True,
                scen if task_input.include_scenarios else None,
            )
        else:
            ttype = TestType.INTEGRATION if ("CALLS" in rel_types and dist == 1) else TestType.REGRESSION
            scen = TestScenario(
                scenario_title=f"{ttype.value.title()} test for {comp}",
                objective=f"Verify '{comp}' continues working with modified upstream dependencies.",
                preconditions=[f"Dependency path {' -> '.join(path_nodes)} exists." if path_nodes else f"Component {comp} is reachable."],
                test_steps=[
                    f"Execute '{comp}' exercising the dependency on changed code.",
                    "Assert expected outputs, state transitions, and error handling.",
                ],
                expected_result=f"'{comp}' passes without regression.",
                related_changed_component=comp,
                supporting_evidence=refs,
            )
            _upsert_rec(
                comp,
                ttype,
                f"{ttype.value.title()} tests for {comp}",
                f"Verify downstream component '{comp}' affected via {', '.join(sorted(rel_types)) or 'dependency'}.",
                str(imp.get("explanation") or f"Downstream dependency on changed code (distance={dist})."),
                f"No regression observed in '{comp}'.",
                score,
                prio,
                p_expl,
                fp,
                comp,
                int(fid) if fid is not None else None,
                path_nodes or None,
                refs,
                prio == TestPriority.CRITICAL,
                scen if task_input.include_scenarios else None,
            )

    # Materialize and rank recommendations
    recommendations: list[TestRecommendation] = []
    for idx, (_key, b) in enumerate(rec_buckets.items(), start=1):
        recommendations.append(
            TestRecommendation(
                recommendation_id=f"rec_{idx}",
                title=b["title"],
                description=b["description"],
                test_type=b["test_type"],
                priority=b["priority"],
                priority_score=b["score"],
                priority_explanation=b["priority_expl"],
                affected_files=sorted(b["files"]),
                affected_symbols=sorted(b["symbols"]),
                related_impact_finding_ids=b["finding_ids"],
                dependency_paths=b["paths"],
                test_scenarios=list(b["scenarios"].values()),
                evidence_references=b["refs"],
                reason_for_recommendation=b["reason"],
                expected_validation_outcome=b["expected_outcome"],
                human_review_required=b["human_review"],
            )
        )

    recommendations.sort(key=lambda r: (-r.priority_score, r.recommendation_id))
    recommendations = recommendations[: task_input.max_recommendations]

    # 4. Coverage gap analysis
    coverage_gaps: list[TestCoverageGap] = []
    if task_input.include_coverage_gaps:
        gap_idx = 1
        for imp in context.impact_findings:
            fid = imp.get("id")
            risk_entry = risk_by_finding.get(int(fid)) if fid is not None else None
            ev_conf = float(
                (risk_entry or {}).get("evidence_confidence_score")
                or imp.get("evidence_confidence_score")
                or 0.0
            )
            if imp.get("impact_type") == "unresolved" or ev_conf < 55.0:
                coverage_gaps.append(
                    TestCoverageGap(
                        gap_id=f"gap_{gap_idx}",
                        component=str(imp.get("affected_component") or "unknown"),
                        file_path=imp.get("affected_file_path"),
                        gap_status=CoverageGapStatus.CONFIRMED_GAP
                        if imp.get("impact_type") == "unresolved"
                        else CoverageGapStatus.POTENTIAL_GAP,
                        description="High/downstream impact component lacks strong static evidence or resolved dependency path.",
                        evidence_references=[f"impact_finding:{fid}"] if fid is not None else [],
                        recommended_action="Investigate dependency binding and add targeted regression tests.",
                    )
                )
                gap_idx += 1

        if not coverage_gaps and context.changed_files:
            coverage_gaps.append(
                TestCoverageGap(
                    gap_id="gap_1",
                    component=str(context.changed_files[0].get("file_path") or "changed_files"),
                    file_path=context.changed_files[0].get("file_path"),
                    gap_status=CoverageGapStatus.UNKNOWN_COVERAGE,
                    description="Existing test suite coverage for changed files has not been executed in this workflow.",
                    recommended_action="Run the recommended tests against the repository to verify coverage.",
                )
            )

    by_prio: dict[str, int] = {p.value: 0 for p in TestPriority}
    by_type: dict[str, int] = {}
    total_scenarios = 0
    hr_count = 0
    for r in recommendations:
        by_prio[r.priority.value] = by_prio.get(r.priority.value, 0) + 1
        by_type[r.test_type.value] = by_type.get(r.test_type.value, 0) + 1
        total_scenarios += len(r.test_scenarios)
        if r.human_review_required:
            hr_count += 1

    summary = TestStrategySummary(
        total_recommendations=len(recommendations),
        recommendations_by_priority=by_prio,
        recommendations_by_type=by_type,
        total_scenarios=total_scenarios,
        total_coverage_gaps=len(coverage_gaps),
        human_review_required_count=hr_count,
    )

    avg_conf = (
        round(
            sum(
                float(rf.get("evidence_confidence_score") or 70.0)
                for rf in context.risk_findings
            )
            / len(context.risk_findings),
            2,
        )
        if context.risk_findings
        else (75.0 if recommendations else 20.0)
    )

    exec_summary = (
        f"Rule-based test strategy: generated {len(recommendations)} prioritized recommendation(s) "
        f"({by_prio['CRITICAL']} critical, {by_prio['HIGH']} high) with {total_scenarios} scenario(s) "
        f"and {len(coverage_gaps)} coverage gap(s)."
    )

    return TestStrategyOutput(
        executive_summary=exec_summary,
        analysis_mode="deterministic_fallback",
        strategy_summary=summary,
        recommendations=recommendations,
        coverage_gaps=coverage_gaps,
        evidence_references=list(ev_ref_map.values()),
        confidence_assessment=avg_conf,
        limitations=[
            "Rule-based deterministic test strategy used.",
            "Tests are recommended only and have not been executed.",
        ],
    )


def build_test_strategy_prompt(
    context: AnalysisContext,
    deterministic: TestStrategyOutput,
) -> str:
    """Build a bounded, secret-free prompt for LLM-assisted test strategy refinement."""
    cu_res = context.previous_agent_results.get("change_understanding")
    di_res = context.previous_agent_results.get("dependency_impact")
    cu_summary = (
        cu_res.summary
        if cu_res is not None
        else context.execution_metadata.get("latest_change_understanding_summary")
    )
    di_summary = (
        di_res.summary
        if di_res is not None
        else context.execution_metadata.get("latest_dependency_impact_summary")
    )

    payload = {
        "analysis_id": context.analysis_id,
        "change_understanding_summary": cu_summary,
        "dependency_impact_summary": di_summary,
        "top_changed_components": context.changed_symbols[:20],
        "top_impact_findings": context.impact_findings[:20],
        "top_risk_items": context.risk_findings[:15],
        "strategy_summary": deterministic.strategy_summary.model_dump(),
    }
    return (
        "Summarize the prioritized test strategy using ONLY the provided artifacts. Do NOT invent "
        "files, test files, endpoints, or finding IDs. Return ONLY valid JSON with keys: "
        "executive_summary (string), additional_notes (list of strings), "
        "referenced_files (list of strings), referenced_finding_ids (list of ints).\n\n"
        f"{json.dumps(payload)}"
    )


def merge_test_strategy_llm_or_fallback(
    llm_content: str,
    fallback: TestStrategyOutput,
    context: AnalysisContext,
) -> tuple[TestStrategyOutput, list[str]]:
    """Validate structured LLM JSON output and reject unsupported file/finding references."""
    warnings: list[str] = []
    stripped = llm_content.strip()
    if stripped.startswith("[mock:"):
        warnings.append(
            "Mock LLM provider active; using deterministic test strategy."
        )
        return fallback, warnings

    try:
        parsed = json.loads(stripped)
        payload = _TestStrategyLLMPayload.model_validate(parsed)
    except Exception:
        warnings.append(
            "LLM returned malformed or non-JSON output; reverted to deterministic test strategy fallback."
        )
        return fallback, warnings

    known_files = {str(f.get("file_path")) for f in context.changed_files if f.get("file_path")}
    for imp in context.impact_findings:
        if imp.get("affected_file_path"):
            known_files.add(str(imp["affected_file_path"]))
    known_finding_ids = {int(imp["id"]) for imp in context.impact_findings if imp.get("id") is not None}

    if any(fp not in known_files for fp in payload.referenced_files) or any(
        fid not in known_finding_ids for fid in payload.referenced_finding_ids
    ):
        warnings.append(
            "LLM referenced unsupported files or finding IDs; rejected AI narrative and reverted to deterministic fallback."
        )
        return fallback, warnings

    merged = fallback.model_copy(
        update={
            "executive_summary": payload.executive_summary,
            "analysis_mode": "ai_assisted",
            "limitations": [
                "AI-assisted test strategy summary validated against persisted analysis artifacts.",
                "Tests are recommended only and have not been executed.",
            ],
        }
    )
    return merged, warnings
