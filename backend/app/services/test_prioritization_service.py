"""Deterministic, evidence-based test prioritization scoring service."""

from __future__ import annotations

from typing import Any

from app.agents.context import AnalysisContext
from app.schemas.test_prioritization import (
    EvidenceStrengthLevel,
    PrioritizedTest,
    PriorityCategory,
    TestPriorityReason,
    TestSourceType,
)


def _category_from_score(score: float, has_defensible_relation: bool) -> PriorityCategory:
    if not has_defensible_relation or score <= 0.0:
        return PriorityCategory.NOT_SELECTED
    if score >= 80.0:
        return PriorityCategory.CRITICAL
    if score >= 60.0:
        return PriorityCategory.HIGH
    if score >= 40.0:
        return PriorityCategory.MEDIUM
    return PriorityCategory.LOW


def _history_lookup(context: AnalysisContext) -> tuple[dict[str, str], dict[str, float]]:
    """Return (latest_status_by_name, latest_duration_by_name) from persisted TestResult rows."""
    results_by_exec = dict(context.execution_metadata.get("test_results_by_execution") or {})
    executions = sorted(
        list(context.execution_metadata.get("test_executions") or []),
        key=lambda e: int(e.get("id", 0)),
    )
    statuses: dict[str, str] = {}
    durations: dict[str, float] = {}
    for ex in executions:
        eid = str(ex.get("id"))
        for r in results_by_exec.get(eid) or results_by_exec.get(ex.get("id")) or []:
            tname = str(r.get("test_name") or "").strip()
            if not tname:
                continue
            st = str(r.get("status") or "").strip().lower()
            statuses[tname] = st
            statuses[tname.split("::")[-1]] = st
            dur = r.get("duration")
            if isinstance(dur, (int, float)) and dur >= 0:
                durations[tname] = float(dur)
                durations[tname.split("::")[-1]] = float(dur)
    return statuses, durations


def _collect_candidates(context: AnalysisContext) -> list[dict[str, Any]]:
    """Gather deduplicated candidate tests from discovery, generated cases/code, and manual suggestions."""
    seen_ids: set[str] = set()
    candidates: list[dict[str, Any]] = []

    # 1. Discovered repository tests
    disc_out = context.execution_metadata.get("latest_test_discovery_output") or {}
    mappings_by_test: dict[str, list[dict[str, Any]]] = {}
    for m in disc_out.get("mappings") or []:
        tid = str(m.get("test_identifier") or "")
        if tid:
            mappings_by_test.setdefault(tid, []).append(m)

    for dt in disc_out.get("discovered_tests") or []:
        tid = str(dt.get("test_identifier") or "")
        if not tid or tid in seen_ids:
            continue
        seen_ids.add(tid)
        t_maps = mappings_by_test.get(tid, [])
        mapping_methods = [str(m.get("mapping_method") or "UNKNOWN") for m in t_maps]
        candidates.append(
            {
                "test_identifier": tid,
                "test_name": str(dt.get("function_or_class_name") or tid),
                "test_file_path": dt.get("test_file_path"),
                "test_framework": str(dt.get("framework") or "pytest"),
                "test_source": TestSourceType.DISCOVERED,
                "related_files": list(dt.get("related_source_files") or []),
                "related_symbols": list(dt.get("related_source_symbols") or []),
                "mapping_methods": mapping_methods,
                "evidence_references": list(dt.get("evidence_references") or []),
                "previous_execution_status": dt.get("execution_status"),
            }
        )

    # 2. Generated test cases / code
    gen_code_by_tc: dict[str, dict[str, Any]] = {}
    for gc in context.execution_metadata.get("generated_test_codes") or []:
        tcid = str(gc.get("test_case_id") or "")
        if tcid:
            gen_code_by_tc[tcid] = gc

    tcg_out = context.execution_metadata.get("latest_test_case_generation_output") or {}
    for tc in tcg_out.get("test_cases") or []:
        tcid = str(tc.get("test_case_id") or "")
        if not tcid:
            continue
        tid = f"generated:{tcid}"
        if tid in seen_ids:
            continue
        seen_ids.add(tid)
        gc = gen_code_by_tc.get(tcid)
        candidates.append(
            {
                "test_identifier": tid,
                "test_name": str(tc.get("title") or tcid),
                "test_file_path": gc.get("file_name") if gc else None,
                "test_framework": "pytest",
                "test_source": TestSourceType.GENERATED,
                "related_files": list(tc.get("related_files") or []),
                "related_symbols": list(tc.get("related_symbols") or []),
                "mapping_methods": ["DIRECT_IMPORT"] if tc.get("related_files") else [],
                "evidence_references": [f"test_case:{tcid}"] + list(tc.get("evidence_references") or []),
                "previous_execution_status": None,
            }
        )

    # 3. Manual test suggestions (only selected when constraints.include_manual=True)
    for ms in context.execution_metadata.get("manual_test_suggestions") or []:
        tid = f"manual:{ms.get('id')}"
        if tid in seen_ids:
            continue
        seen_ids.add(tid)
        candidates.append(
            {
                "test_identifier": tid,
                "test_name": str(ms.get("test_name") or tid),
                "test_file_path": None,
                "test_framework": "manual",
                "test_source": TestSourceType.MANUAL,
                "related_files": list(ms.get("related_files") or []),
                "related_symbols": list(ms.get("related_symbols") or []),
                "mapping_methods": ["DIRECT_IMPORT"] if ms.get("related_files") else [],
                "evidence_references": [f"manual_suggestion:{ms.get('id')}"],
                "previous_execution_status": None,
            }
        )

    return candidates


def prioritize_tests(context: AnalysisContext) -> list[PrioritizedTest]:
    """Deterministically score and prioritize candidate tests using persisted analysis evidence."""
    changed_file_set = {
        str(cf.get("file_path") or "") for cf in context.changed_files if cf.get("file_path")
    }
    changed_symbol_set = {
        str(cs.get("symbol_name") or "") for cs in context.changed_symbols if cs.get("symbol_name")
    }

    impacts_by_file: dict[str, list[dict[str, Any]]] = {}
    for imp in context.impact_findings:
        fp = str(imp.get("affected_file_path") or "")
        if fp:
            impacts_by_file.setdefault(fp, []).append(imp)

    risks_by_file: dict[str, list[dict[str, Any]]] = {}
    for rf in context.risk_findings:
        fp = str(rf.get("affected_file_path") or "")
        if fp:
            risks_by_file.setdefault(fp, []).append(rf)

    statuses_by_name, durations_by_name = _history_lookup(context)
    candidates = _collect_candidates(context)
    prioritized: list[PrioritizedTest] = []

    for cand in candidates:
        tid = cand["test_identifier"]
        tname = cand["test_name"]
        rel_files = [f for f in cand["related_files"] if f]
        rel_symbols = [s for s in cand["related_symbols"] if s]
        mapping_methods = list(cand["mapping_methods"])

        matched_changed_files = [f for f in rel_files if f in changed_file_set]
        matched_changed_symbols = [s for s in rel_symbols if s in changed_symbol_set]

        matched_impacts: list[dict[str, Any]] = []
        matched_risks: list[dict[str, Any]] = []
        dep_paths: list[list[str]] = []
        min_distance: int | None = None

        for fp in rel_files:
            for imp in impacts_by_file.get(fp, []):
                if imp not in matched_impacts:
                    matched_impacts.append(imp)
                dist = imp.get("dependency_distance")
                if isinstance(dist, int) and (min_distance is None or dist < min_distance):
                    min_distance = dist
                p_obj = imp.get("impact_path")
                if isinstance(p_obj, dict) and isinstance(p_obj.get("nodes"), list):
                    p_nodes = [str(n) for n in p_obj["nodes"]]
                    if p_nodes not in dep_paths:
                        dep_paths.append(p_nodes)
            for rf in risks_by_file.get(fp, []):
                if rf not in matched_risks:
                    matched_risks.append(rf)

        is_direct = any(
            m in {"DIRECT_IMPORT", "SYMBOL_REFERENCE"} for m in mapping_methods
        ) and bool(matched_changed_files or matched_changed_symbols)
        is_weak_mapping = bool(mapping_methods) and all(
            m in {"NAMING_CONVENTION", "GRAPH_RELATIONSHIP", "UNKNOWN"} for m in mapping_methods
        )
        has_defensible_relation = bool(
            matched_changed_files or matched_changed_symbols or matched_impacts or matched_risks
        )

        prev_status = (
            statuses_by_name.get(tid)
            or statuses_by_name.get(tname)
            or statuses_by_name.get(tname.split(".")[-1])
            or cand.get("previous_execution_status")
        )
        if isinstance(prev_status, str):
            prev_status = prev_status.lower()
            if prev_status in {"never_executed", "unknown"}:
                prev_status_display = prev_status
            else:
                prev_status_display = prev_status
        else:
            prev_status_display = None

        est_dur = (
            durations_by_name.get(tid)
            or durations_by_name.get(tname)
            or durations_by_name.get(tname.split(".")[-1])
        )

        reasons: list[TestPriorityReason] = []
        ev_refs = list(dict.fromkeys(cand["evidence_references"]))
        score = 0.0

        if not has_defensible_relation:
            reasons.append(
                TestPriorityReason(
                    reason_code="NO_DEFENSIBLE_RELATION",
                    description="Test has no defensible mapping to changed files, symbols, impact, or risk findings.",
                    score_delta=0.0,
                    evidence_references=[],
                )
            )
            prioritized.append(
                PrioritizedTest(
                    test_identifier=tid,
                    test_name=tname,
                    test_file_path=cand["test_file_path"],
                    test_framework=cand["test_framework"],
                    test_source=cand["test_source"],
                    evidence_confidence=0.0,
                    evidence_strength=EvidenceStrengthLevel.UNKNOWN,
                    is_direct_relationship=False,
                    previous_execution_status=prev_status_display,
                    estimated_duration_seconds=est_dur,
                    priority_score=0.0,
                    priority_category=PriorityCategory.NOT_SELECTED,
                    selection_reasons=reasons,
                    evidence_references=ev_refs,
                    human_review_required=True,
                )
            )
            continue

        # 1. Direct changed file (+25 max, no double counting)
        if matched_changed_files:
            file_refs = [f"changed_file:{fp}" for fp in matched_changed_files]
            ev_refs.extend(r for r in file_refs if r not in ev_refs)
            score += 25.0
            reasons.append(
                TestPriorityReason(
                    reason_code="CHANGED_FILE_COVERAGE",
                    description=f"Maps to changed file(s): {matched_changed_files}.",
                    score_delta=25.0,
                    evidence_references=file_refs,
                )
            )

        # 2. Direct changed symbol (+20 max, no double counting)
        if matched_changed_symbols:
            sym_refs = [f"changed_symbol:{sym}" for sym in matched_changed_symbols]
            ev_refs.extend(r for r in sym_refs if r not in ev_refs)
            score += 20.0
            reasons.append(
                TestPriorityReason(
                    reason_code="CHANGED_SYMBOL_COVERAGE",
                    description=f"References changed symbol(s): {matched_changed_symbols}.",
                    score_delta=20.0,
                    evidence_references=sym_refs,
                )
            )

        # 3. Impact finding (+20 max based on highest impact level, no double counting)
        impact_ids: list[int] = []
        if matched_impacts:
            impact_ids = [int(i["id"]) for i in matched_impacts if i.get("id") is not None]
            levels = {str(i.get("impact_level") or "").upper() for i in matched_impacts}
            imp_delta = 20.0 if ("CRITICAL" in levels or "HIGH" in levels) else 10.0 if "MEDIUM" in levels else 5.0
            imp_refs = [
                str(i.get("evidence_reference") or f"impact_finding:{i.get('id')}")
                for i in matched_impacts
            ]
            ev_refs.extend(r for r in imp_refs if r not in ev_refs)
            score += imp_delta
            reasons.append(
                TestPriorityReason(
                    reason_code="IMPACT_COMPONENT",
                    description=f"Covers impacted component(s) (findings={impact_ids}).",
                    score_delta=imp_delta,
                    evidence_references=imp_refs,
                )
            )

        # 4. Risk finding (+15 max based on highest risk level, no double counting)
        risk_labels: list[str] = []
        if matched_risks:
            risk_labels = sorted({str(r.get("risk_level") or "").upper() for r in matched_risks if r.get("risk_level")})
            risk_delta = 15.0 if ("CRITICAL" in risk_labels or "HIGH" in risk_labels) else 8.0 if "MEDIUM" in risk_labels else 4.0
            risk_refs = [f"risk_finding:{r.get('finding_id')}" for r in matched_risks if r.get("finding_id") is not None]
            ev_refs.extend(r for r in risk_refs if r not in ev_refs)
            score += risk_delta
            reasons.append(
                TestPriorityReason(
                    reason_code="RISK_COMPONENT",
                    description=f"Covers risk-assessed component(s) ({risk_labels}).",
                    score_delta=risk_delta,
                    evidence_references=risk_refs,
                )
            )

        # 5. Dependency-related component (+10 max when dependency path or distance >= 1 exists)
        if dep_paths or (min_distance is not None and min_distance >= 1):
            score += 10.0
            reasons.append(
                TestPriorityReason(
                    reason_code="DEPENDENCY_RELATION",
                    description="Supported by dependency graph path or downstream impact distance.",
                    score_delta=10.0,
                    evidence_references=[f"impact_finding:{iid}" for iid in impact_ids[:3]],
                )
            )

        # 6. Execution history adjustments (+10 failed, +5 passed)
        if prev_status_display == "failed":
            score += 10.0
            reasons.append(
                TestPriorityReason(
                    reason_code="PREVIOUS_FAILURE",
                    description="Test previously failed and is relevant to the current change.",
                    score_delta=10.0,
                    evidence_references=[f"execution_history:{tid}"],
                )
            )
        elif prev_status_display == "passed":
            score += 5.0
            reasons.append(
                TestPriorityReason(
                    reason_code="RECENT_PASS_VERIFIED",
                    description="Test has a verified passing execution in persisted history.",
                    score_delta=5.0,
                    evidence_references=[f"execution_history:{tid}"],
                )
            )

        # 7. Evidence penalty for weak/uncertain source mapping
        if is_weak_mapping and not matched_changed_symbols:
            penalty = -10.0
            score = max(1.0, score + penalty)
            reasons.append(
                TestPriorityReason(
                    reason_code="WEAK_MAPPING_PENALTY",
                    description="Penalty applied because mapping relies on naming convention or indirect graph association.",
                    score_delta=penalty,
                    evidence_references=[],
                )
            )

        normalized_score = round(min(100.0, max(0.0, score)), 2)
        category = _category_from_score(normalized_score, has_defensible_relation)

        if is_direct and matched_impacts:
            ev_strength = EvidenceStrengthLevel.STRONG
            ev_conf = 85.0
        elif is_direct or matched_changed_files:
            ev_strength = EvidenceStrengthLevel.MODERATE
            ev_conf = 65.0
        else:
            ev_strength = EvidenceStrengthLevel.WEAK
            ev_conf = 40.0

        prioritized.append(
            PrioritizedTest(
                test_identifier=tid,
                test_name=tname,
                test_file_path=cand["test_file_path"],
                test_framework=cand["test_framework"],
                test_source=cand["test_source"],
                related_changed_files=matched_changed_files,
                related_changed_symbols=matched_changed_symbols,
                related_impact_findings=impact_ids,
                related_risk_findings=risk_labels,
                dependency_paths=dep_paths,
                dependency_distance=min_distance,
                evidence_confidence=ev_conf,
                evidence_strength=ev_strength,
                is_direct_relationship=is_direct,
                previous_execution_status=prev_status_display,
                estimated_duration_seconds=est_dur,
                priority_score=normalized_score,
                priority_category=category,
                selection_reasons=reasons,
                evidence_references=ev_refs,
                human_review_required=ev_strength in {EvidenceStrengthLevel.WEAK, EvidenceStrengthLevel.UNKNOWN}
                or category in {PriorityCategory.CRITICAL, PriorityCategory.HIGH},
            )
        )

    prioritized.sort(
        key=lambda t: (-t.priority_score, -t.evidence_confidence, t.test_identifier)
    )
    return prioritized
