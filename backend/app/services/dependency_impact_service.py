"""Dependency & Impact Reasoning service reusing graph_service and impact_service."""

from __future__ import annotations

import json
from typing import Any

import networkx as nx
from pydantic import BaseModel, Field

from app.agents.context import AnalysisContext
from app.schemas.dependency_impact import (
    BlastRadiusSummary,
    DependencyConclusionCategory,
    DependencyEvidenceReference,
    DependencyImpactInput,
    DependencyImpactOutput,
    DependencyPath,
    ImpactedComponent,
    ImpactReasoningConclusion,
)
from app.services.graph_service import REL_CALLS, REL_IMPORTS, REL_INHERITS, REL_REFERENCES
from app.services.impact_service import TracedImpactPath, _resolve_origins, trace_impact_paths


class _DependencyLLMPayload(BaseModel):
    """Validated JSON structure expected from an LLM provider."""

    executive_summary: str = Field(..., min_length=1)
    investigation_recommendations: list[str] = Field(default_factory=list)
    key_propagation_notes: list[str] = Field(default_factory=list)


def reconstruct_graph_from_context(context: AnalysisContext) -> nx.MultiDiGraph:
    """Reconstruct a NetworkX MultiDiGraph from serialized nodes/edges in AnalysisContext."""
    graph = nx.MultiDiGraph()
    nodes = context.execution_metadata.get("graph_nodes") or []
    edges = context.execution_metadata.get("graph_edges") or []

    for node in nodes:
        nid = node.get("node_id")
        if nid:
            graph.add_node(nid, **node)

    for edge in edges:
        src = edge.get("source_id")
        dst = edge.get("target_id")
        if src in graph and dst in graph:
            graph.add_edge(src, dst, **edge)

    return graph


def _build_changed_files_payload(
    context: AnalysisContext,
    task_input: DependencyImpactInput,
) -> list[dict[str, Any]]:
    """Convert AnalysisContext changed_files and changed_symbols into impact_service input."""
    syms_by_file: dict[str, list[dict[str, Any]]] = {}
    for s in context.changed_symbols:
        if task_input.symbol_filters:
            sym_set = set(task_input.symbol_filters)
            if s.get("symbol_name") not in sym_set and s.get("qualified_name") not in sym_set:
                continue
        syms_by_file.setdefault(str(s.get("file_path") or ""), []).append(s)

    allowed_files = set(task_input.file_filters) if task_input.file_filters else None
    payload: list[dict[str, Any]] = []
    for cf in context.changed_files:
        fp = str(cf.get("file_path") or "")
        if allowed_files is not None and fp not in allowed_files:
            continue
        payload.append(
            {
                "file_path": fp,
                "change_type": cf.get("change_type", "modified"),
                "symbols": syms_by_file.get(fp, []),
            }
        )
    return payload


def _compute_priority_score(
    existing_impact_score: float | None,
    path_length: int,
    relationship_types: list[str],
    evidence_confidence: float | None,
    distinct_paths: int,
    resolution_status: str,
) -> float:
    """Transparent deterministic prioritization score (0-100) preserving existing_impact_score."""
    if existing_impact_score is not None:
        base = existing_impact_score * 0.65
    else:
        primary_rel = relationship_types[0] if relationship_types else REL_REFERENCES
        rel_base = {
            REL_CALLS: 45.0,
            REL_INHERITS: 42.0,
            REL_IMPORTS: 32.0,
            REL_REFERENCES: 25.0,
        }.get(primary_rel, 20.0)
        base = rel_base + (15.0 / max(1, path_length))

    path_bonus = min(15.0, max(0, distinct_paths - 1) * 5.0)
    conf_bonus = ((evidence_confidence if evidence_confidence is not None else 60.0) / 100.0) * 15.0
    res_mult = 1.0 if resolution_status == "resolved" else 0.7 if resolution_status == "external" else 0.55

    score = (base + path_bonus + conf_bonus) * res_mult
    return round(max(0.0, min(100.0, score)), 2)


def build_deterministic_dependency_impact(
    context: AnalysisContext,
    task_input: DependencyImpactInput,
    graph: nx.MultiDiGraph | None = None,
) -> DependencyImpactOutput:
    """Analyze graph dependencies, blast radius, and paths deterministically."""
    nx_graph = graph if graph is not None else reconstruct_graph_from_context(context)
    changed_files_payload = _build_changed_files_payload(context, task_input)

    if nx_graph.number_of_nodes() == 0:
        return DependencyImpactOutput(
            executive_summary=(
                "Rule-based fallback: Dependency graph is empty or not built; "
                "evidence is insufficient to trace downstream impact."
            ),
            analysis_mode="deterministic_fallback",
            conclusions=[
                ImpactReasoningConclusion(
                    conclusion_text="Dependency graph contains no nodes; downstream impact cannot be established.",
                    category=DependencyConclusionCategory.INSUFFICIENT_EVIDENCE,
                    confidence_score=10.0,
                    verification_status="insufficient_evidence",
                )
            ],
            confidence_assessment=10.0,
            investigation_recommendations=[
                "Build the dependency graph (POST /analyses/{analysis_id}/build-graph) before running dependency reasoning."
            ],
            limitations=[
                "Rule-based deterministic reasoning only.",
                "Dependency graph is empty.",
            ],
        )

    origins, _warnings = _resolve_origins(nx_graph, changed_files_payload)
    changed_components = [o.origin_node_id for o in origins]

    if not origins:
        return DependencyImpactOutput(
            executive_summary=(
                "Rule-based fallback: No changed files or symbols matched nodes in the dependency graph."
            ),
            analysis_mode="deterministic_fallback",
            changed_components=[],
            conclusions=[
                ImpactReasoningConclusion(
                    conclusion_text="No changed origins matched graph nodes; evidence is insufficient.",
                    category=DependencyConclusionCategory.INSUFFICIENT_EVIDENCE,
                    confidence_score=15.0,
                    verification_status="insufficient_evidence",
                )
            ],
            confidence_assessment=15.0,
            investigation_recommendations=[
                "Verify changed files are included in the repository snapshot and graph."
            ],
            limitations=[
                "Rule-based deterministic reasoning only.",
                "No changed components matched dependency graph nodes.",
            ],
        )

    # Trace all paths up to traversal_depth
    all_traced: list[TracedImpactPath] = []
    for origin in origins:
        all_traced.extend(
            trace_impact_paths(nx_graph, origin, max_depth=task_input.traversal_depth)
        )

    # Index existing ImpactFinding & EvidenceRecord data by affected_node_id
    finding_by_node: dict[str, dict[str, Any]] = {}
    for f in context.impact_findings:
        nid = f.get("affected_node_id") or (f.get("impact_path") or {}).get("affected_node_id")
        if nid:
            finding_by_node[str(nid)] = f

    evidence_by_finding: dict[int, list[int]] = {}
    for ev in context.evidence_records:
        fid = ev.get("finding_id")
        ev_id = ev.get("id")
        if fid is not None and ev_id is not None:
            evidence_by_finding.setdefault(int(fid), []).append(int(ev_id))

    # Group traced paths by affected_node_id (prevent duplicate components)
    grouped: dict[str, list[TracedImpactPath]] = {}
    seen_path_sigs: set[tuple[str, ...]] = set()
    for p in all_traced:
        if p.distance == 1 and not task_input.include_direct:
            continue
        if p.distance >= 2 and not task_input.include_transitive:
            continue
        if p.resolution_status == "unresolved" and not task_input.include_unresolved:
            continue
        sig = tuple(p.path_nodes)
        if sig in seen_path_sigs:
            continue
        seen_path_sigs.add(sig)
        grouped.setdefault(p.affected_node_id, []).append(p)

    direct_dependents: list[ImpactedComponent] = []
    transitive_dependents: list[ImpactedComponent] = []
    unresolved_deps: list[ImpactedComponent] = []
    dependency_paths: list[DependencyPath] = []
    evidence_refs: list[DependencyEvidenceReference] = []
    seen_ev_refs: set[str] = set()

    impacted_files: set[str] = set()
    impacted_symbols: set[str] = set()
    rel_type_counts: dict[str, int] = {}

    for node_id, paths in grouped.items():
        paths_sorted = sorted(
            paths,
            key=lambda item: (
                0 if item.resolution_status == "resolved" else 1,
                item.distance,
                len(item.path_nodes),
            ),
        )
        primary = paths_sorted[0]
        node_data = nx_graph.nodes.get(node_id, {})
        existing_f = finding_by_node.get(node_id)
        existing_score = float(existing_f["impact_score"]) if existing_f and existing_f.get("impact_score") is not None else None
        ev_conf = float(existing_f["evidence_confidence_score"]) if existing_f and existing_f.get("evidence_confidence_score") is not None else None
        finding_id = int(existing_f["id"]) if existing_f and existing_f.get("id") is not None else None

        rel_types_union = sorted({r for p in paths_sorted for r in p.relationship_types})
        for r in rel_types_union:
            rel_type_counts[r] = rel_type_counts.get(r, 0) + 1

        if node_data.get("file_path"):
            impacted_files.add(str(node_data["file_path"]))
        if node_data.get("node_type") in {"Class", "Function", "Method", "Symbol"}:
            impacted_symbols.add(node_id)

        priority = _compute_priority_score(
            existing_impact_score=existing_score,
            path_length=primary.distance,
            relationship_types=primary.relationship_types,
            evidence_confidence=ev_conf,
            distinct_paths=len(paths_sorted),
            resolution_status=primary.resolution_status,
        )

        comp = ImpactedComponent(
            node_id=node_id,
            name=str(node_data.get("name") or node_id),
            qualified_name=str(node_data.get("qualified_name") or node_id),
            node_type=str(node_data.get("node_type") or "Unknown"),
            file_path=node_data.get("file_path"),
            impact_type="unresolved" if primary.resolution_status == "unresolved" else ("direct" if primary.distance == 1 else "transitive"),
            path_length=primary.distance,
            distinct_paths_count=len(paths_sorted),
            relationship_types=rel_types_union,
            existing_impact_score=existing_score,
            evidence_confidence=ev_conf,
            priority_score=priority,
            resolution_status=primary.resolution_status,
            impact_finding_id=finding_id,
        )

        if comp.impact_type == "unresolved":
            unresolved_deps.append(comp)
        elif comp.impact_type == "direct":
            direct_dependents.append(comp)
        else:
            transitive_dependents.append(comp)

        for p in paths_sorted:
            path_refs: list[str] = [f"graph_node:{nid}" for nid in p.path_nodes]
            if finding_id is not None:
                path_refs.append(f"impact_finding:{finding_id}")
                for ev_id in evidence_by_finding.get(finding_id, []):
                    path_refs.append(f"evidence_record:{ev_id}")

            dependency_paths.append(
                DependencyPath(
                    origin_node_id=p.origin.origin_node_id,
                    impacted_node_id=node_id,
                    path_nodes=p.path_nodes,
                    relationship_types=p.relationship_types,
                    path_length=p.distance,
                    is_direct=(p.distance == 1),
                    resolution_status=p.resolution_status,
                    evidence_references=path_refs,
                )
            )

            if task_input.include_evidence:
                for nid in p.path_nodes:
                    ref_id = f"graph_node:{nid}"
                    if ref_id not in seen_ev_refs:
                        seen_ev_refs.add(ref_id)
                        ndata = nx_graph.nodes.get(nid, {})
                        evidence_refs.append(
                            DependencyEvidenceReference(
                                reference_id=ref_id,
                                source_type="graph_node",
                                file_path=ndata.get("file_path"),
                                description=f"{ndata.get('node_type', 'Node')} {ndata.get('qualified_name', nid)}",
                            )
                        )

    all_impacted = [*direct_dependents, *transitive_dependents, *unresolved_deps]
    all_impacted.sort(key=lambda c: (-c.priority_score, c.path_length, c.node_id))
    direct_dependents.sort(key=lambda c: (-c.priority_score, c.node_id))
    transitive_dependents.sort(key=lambda c: (-c.priority_score, c.path_length, c.node_id))
    unresolved_deps.sort(key=lambda c: (-c.priority_score, c.node_id))
    highest_exposure = all_impacted[:5]

    blast_radius = BlastRadiusSummary(
        changed_nodes_count=len(changed_components),
        direct_dependents_count=len(direct_dependents),
        transitive_dependents_count=len(transitive_dependents),
        impacted_files_count=len(impacted_files),
        impacted_symbols_count=len(impacted_symbols),
        unresolved_dependencies_count=len(unresolved_deps),
        affected_by_relationship_type=rel_type_counts,
        highest_exposure_components=[c.qualified_name for c in highest_exposure],
    )

    conclusions: list[ImpactReasoningConclusion] = []
    if direct_dependents:
        top = direct_dependents[0]
        top_path = next((p for p in dependency_paths if p.impacted_node_id == top.node_id), None)
        conclusions.append(
            ImpactReasoningConclusion(
                conclusion_text=(
                    f"{len(direct_dependents)} component(s) directly depend on changed code; "
                    f"'{top.qualified_name}' has highest direct exposure (priority {top.priority_score}/100)."
                ),
                category=DependencyConclusionCategory.DIRECT_DEPENDENCY,
                confidence_score=90.0,
                supporting_graph_nodes=top_path.path_nodes if top_path else [top.node_id],
                supporting_graph_edges=top_path.relationship_types if top_path else [],
                impact_finding_ids=[top.impact_finding_id] if top.impact_finding_id else [],
                evidence_record_ids=evidence_by_finding.get(top.impact_finding_id or -1, []),
                dependency_path=top_path.path_nodes if top_path else [],
                verification_status="confirmed_graph_relationship",
            )
        )

    if transitive_dependents:
        top_t = transitive_dependents[0]
        t_path = next((p for p in dependency_paths if p.impacted_node_id == top_t.node_id), None)
        conclusions.append(
            ImpactReasoningConclusion(
                conclusion_text=(
                    f"{len(transitive_dependents)} transitive dependent(s) are reachable up to depth "
                    f"{task_input.traversal_depth}, indicating potential cascade effects."
                ),
                category=DependencyConclusionCategory.TRANSITIVE_DEPENDENCY,
                confidence_score=75.0,
                supporting_graph_nodes=t_path.path_nodes if t_path else [top_t.node_id],
                supporting_graph_edges=t_path.relationship_types if t_path else [],
                impact_finding_ids=[top_t.impact_finding_id] if top_t.impact_finding_id else [],
                evidence_record_ids=evidence_by_finding.get(top_t.impact_finding_id or -1, []),
                dependency_path=t_path.path_nodes if t_path else [],
                verification_status="potential_cascade",
            )
        )

    multi_path_comps = [c for c in all_impacted if c.distinct_paths_count > 1]
    if multi_path_comps:
        conclusions.append(
            ImpactReasoningConclusion(
                conclusion_text=(
                    f"{len(multi_path_comps)} component(s) are reachable via multiple distinct dependency paths."
                ),
                category=DependencyConclusionCategory.SHARED_DEPENDENCY,
                confidence_score=85.0,
                supporting_graph_nodes=[c.node_id for c in multi_path_comps[:5]],
                verification_status="confirmed_graph_relationship",
            )
        )

    if unresolved_deps:
        conclusions.append(
            ImpactReasoningConclusion(
                conclusion_text=(
                    f"{len(unresolved_deps)} dependency relationship(s) could not be statically resolved "
                    "and require manual inspection."
                ),
                category=DependencyConclusionCategory.UNRESOLVED_DEPENDENCY,
                confidence_score=45.0,
                supporting_graph_nodes=[c.node_id for c in unresolved_deps[:5]],
                verification_status="unresolved",
            )
        )

    if not conclusions:
        conclusions.append(
            ImpactReasoningConclusion(
                conclusion_text="No downstream dependents were found for the changed components within traversal depth.",
                category=DependencyConclusionCategory.INSUFFICIENT_EVIDENCE,
                confidence_score=70.0,
                supporting_graph_nodes=changed_components,
                verification_status="confirmed_graph_relationship",
            )
        )

    recommendations: list[str] = []
    if direct_dependents:
        recommendations.append(
            f"Inspect direct dependents starting with '{direct_dependents[0].qualified_name}'."
        )
    if transitive_dependents:
        recommendations.append(
            "Verify multi-hop transitive callers for potential cascade behavior changes."
        )
    if unresolved_deps:
        recommendations.append(
            "Manually review unresolved dynamic calls or external references."
        )
    if not recommendations:
        recommendations.append("No downstream dependents detected; verify test coverage for changed files.")

    avg_conf = (
        round(sum(c.confidence_score for c in conclusions) / len(conclusions), 2)
        if conclusions
        else 50.0
    )
    if unresolved_deps and not direct_dependents and not transitive_dependents:
        avg_conf = min(avg_conf, 50.0)

    exec_summary = (
        f"Rule-based dependency reasoning: {len(changed_components)} changed node(s) affect "
        f"{blast_radius.direct_dependents_count} direct and {blast_radius.transitive_dependents_count} "
        f"transitive dependent(s) across {blast_radius.impacted_files_count} file(s)."
    )

    return DependencyImpactOutput(
        executive_summary=exec_summary,
        analysis_mode="deterministic_fallback",
        changed_components=changed_components,
        direct_dependents=direct_dependents,
        transitive_dependents=transitive_dependents,
        dependency_paths=dependency_paths,
        highest_exposure_components=highest_exposure,
        blast_radius_summary=blast_radius,
        unresolved_dependencies=unresolved_deps,
        conclusions=conclusions,
        evidence_references=evidence_refs,
        confidence_assessment=avg_conf,
        investigation_recommendations=recommendations,
        limitations=[
            "Rule-based deterministic graph reasoning used.",
            "Unresolved dynamic calls are flagged explicitly rather than inferred.",
        ],
    )


def build_dependency_impact_prompt(
    context: AnalysisContext,
    deterministic: DependencyImpactOutput,
) -> str:
    """Build a bounded, secret-free prompt for LLM-assisted dependency reasoning."""
    cu_result = context.previous_agent_results.get("change_understanding")
    cu_summary = (
        cu_result.summary
        if cu_result is not None
        else context.execution_metadata.get("latest_change_understanding_summary")
    )

    payload = {
        "analysis_id": context.analysis_id,
        "change_understanding_summary": cu_summary,
        "changed_components": deterministic.changed_components[:15],
        "blast_radius": deterministic.blast_radius_summary.model_dump(),
        "top_paths": [p.model_dump() for p in deterministic.dependency_paths[:15]],
        "highest_exposure": [c.model_dump() for c in deterministic.highest_exposure_components[:5]],
        "graph_statistics": context.dependency_graph_summary,
    }
    return (
        "Explain the downstream dependency impact and blast radius using ONLY the provided graph "
        "artifacts. Return ONLY valid JSON with keys: executive_summary (string), "
        "investigation_recommendations (list of strings), key_propagation_notes (list of strings).\n\n"
        f"{json.dumps(payload)}"
    )


def merge_dependency_llm_or_fallback(
    llm_content: str,
    fallback: DependencyImpactOutput,
) -> tuple[DependencyImpactOutput, list[str]]:
    """Validate structured LLM JSON output or return deterministic fallback with warning."""
    warnings: list[str] = []
    stripped = llm_content.strip()
    if stripped.startswith("[mock:"):
        warnings.append(
            "Mock LLM provider active; using deterministic graph-based dependency reasoning."
        )
        return fallback, warnings

    try:
        parsed = json.loads(stripped)
        payload = _DependencyLLMPayload.model_validate(parsed)
    except Exception:
        warnings.append(
            "LLM returned malformed or non-JSON output; reverted to deterministic graph reasoning."
        )
        return fallback, warnings

    extra_conclusions = [
        ImpactReasoningConclusion(
            conclusion_text=note,
            category=DependencyConclusionCategory.POTENTIAL_CASCADE_EFFECT,
            confidence_score=max(40.0, fallback.confidence_assessment - 10.0),
            verification_status="potential_cascade",
        )
        for note in payload.key_propagation_notes
    ]

    merged = fallback.model_copy(
        update={
            "executive_summary": payload.executive_summary,
            "analysis_mode": "ai_assisted",
            "investigation_recommendations": (
                payload.investigation_recommendations or fallback.investigation_recommendations
            ),
            "conclusions": [*fallback.conclusions, *extra_conclusions],
            "limitations": [
                "AI-assisted narrative merged with deterministic NetworkX graph paths.",
                "Dependency propagation conclusions require targeted testing to confirm.",
            ],
        }
    )
    return merged, warnings
