"""Evidence-based deterministic code impact analysis engine."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import networkx as nx

from app.db.models import FileChangeType, ImpactLevel
from app.services.graph_service import (
    REL_CALLS,
    REL_IMPORTS,
    REL_INHERITS,
    REL_REFERENCES,
    _path_to_module_name,
    detect_circular_dependencies,
)

DEPENDENCY_RELATIONSHIPS: frozenset[str] = frozenset(
    {REL_CALLS, REL_INHERITS, REL_IMPORTS, REL_REFERENCES}
)

DEFAULT_IMPACT_WEIGHTS: dict[str, Any] = {
    "relationship": {
        REL_CALLS: 45.0,
        REL_INHERITS: 42.0,
        REL_IMPORTS: 32.0,
        REL_REFERENCES: 25.0,
    },
    "symbol_type": {
        "function": 15.0,
        "async_function": 15.0,
        "method": 15.0,
        "async_method": 15.0,
        "class": 18.0,
        "import": 10.0,
        "module": 8.0,
        "file": 8.0,
    },
    "signature_change_bonus": 7.0,
    "direct_distance_bonus": 15.0,
    "max_multi_path_bonus": 10.0,
    "multi_path_step": 4.0,
    "circular_dependency_bonus": 8.0,
    "resolution_multiplier": {
        "resolved": 1.0,
        "external": 0.75,
        "unresolved": 0.55,
    },
}

DEFAULT_SEVERITY_THRESHOLDS: dict[ImpactLevel, float] = {
    ImpactLevel.CRITICAL: 80.0,
    ImpactLevel.HIGH: 60.0,
    ImpactLevel.MEDIUM: 40.0,
    ImpactLevel.LOW: 20.0,
    ImpactLevel.INFORMATIONAL: 0.0,
}


@dataclass(frozen=True)
class ChangedOrigin:
    """Normalized changed file/symbol origin mapped to a graph node."""

    origin_node_id: str
    file_path: str
    symbol_name: str
    symbol_type: str
    change_type: str
    signature_changed: bool = False
    line_range: str | None = None


@dataclass
class TracedImpactPath:
    """Single traced dependency path from an origin node to an affected node."""

    origin: ChangedOrigin
    affected_node_id: str
    path_nodes: list[str]  # [origin_node_id, ..., affected_node_id]
    relationship_types: list[str]
    source_file_paths: list[str]
    distance: int
    impact_type: str  # direct | indirect | possible | unresolved
    resolution_status: str  # resolved | external | unresolved


@dataclass
class ImpactFindingSpec:
    """Structured, deduplicated, scored impact finding with evidence."""

    origin_node_id: str
    affected_node_id: str
    affected_component: str
    affected_file_path: str | None
    affected_symbol: str | None
    impact_score: float
    severity: ImpactLevel
    impact_type: str
    dependency_distance: int
    resolution_status: str
    confidence: float
    explanation: str
    evidence_reference: str | None
    impact_path: dict[str, Any]
    evidence_items: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


def _is_contract_signature_change(symbol_change_type: str | None, signature_changed: Any) -> bool:
    """True only when an EXISTING symbol's contract changed.

    A newly added symbol has no previous signature and no pre-existing callers, so it cannot
    break an existing contract and must not earn the signature-change bonus. Modified and
    deleted symbols keep their reported flag (deleting a symbol breaks its callers).
    """
    if str(symbol_change_type or "").lower() == "added":
        return False
    return bool(signature_changed)


def _resolve_origins(
    graph: nx.MultiDiGraph,
    changed_files: list[dict[str, Any]],
) -> tuple[list[ChangedOrigin], list[dict[str, str]]]:
    """Map changed files and symbols to existing nodes in the dependency graph."""
    origins: list[ChangedOrigin] = []
    warnings: list[dict[str, str]] = []
    seen_origin_ids: set[str] = set()

    for cf in changed_files:
        change_type = str(cf.get("change_type", ""))
        if change_type == FileChangeType.UNCHANGED.value:
            continue

        file_path = str(cf["file_path"])
        mod_name = _path_to_module_name(file_path)
        symbols = cf.get("symbols", [])

        for sym in symbols:
            sym_type = str(sym.get("symbol_type", "function"))
            base_type = sym_type.replace("async_", "")
            qual = str(sym.get("qualified_name", sym.get("symbol_name", "")))
            start_line = sym.get("start_line") or sym.get("old_start_line")
            end_line = sym.get("end_line") or sym.get("old_end_line")
            line_range = f"{start_line}-{end_line}" if start_line and end_line else None

            candidates = [
                f"{base_type}:{mod_name}.{qual}" if mod_name else f"{base_type}:{qual}",
                f"symbol:{mod_name}.{qual}" if mod_name else f"symbol:{qual}",
            ]
            for cand in candidates:
                if cand in graph and cand not in seen_origin_ids:
                    seen_origin_ids.add(cand)
                    sym_change_type = str(sym.get("symbol_change_type", change_type))
                    origins.append(
                        ChangedOrigin(
                            origin_node_id=cand,
                            file_path=file_path,
                            symbol_name=str(sym.get("symbol_name", qual)),
                            symbol_type=sym_type,
                            change_type=sym_change_type,
                            signature_changed=_is_contract_signature_change(
                                sym_change_type, sym.get("signature_changed", False)
                            ),
                            line_range=line_range,
                        )
                    )

        # Also include module and file nodes as origins so import-level impacts are traced
        for fallback_id, fallback_type in (
            (f"module:{mod_name}", "module"),
            (f"file:{file_path}", "file"),
        ):
            if fallback_id in graph and fallback_id not in seen_origin_ids:
                seen_origin_ids.add(fallback_id)
                origins.append(
                    ChangedOrigin(
                        origin_node_id=fallback_id,
                        file_path=file_path,
                        symbol_name=Path(file_path).name,
                        symbol_type=fallback_type,
                        change_type=change_type,
                    )
                )

        if not any(o.file_path == file_path for o in origins):
            warnings.append(
                {
                    "file_path": file_path,
                    "message": "Changed file has no matching node in the dependency graph (e.g., deleted or excluded file).",
                }
            )

    return origins, warnings


def trace_impact_paths(
    graph: nx.MultiDiGraph,
    origin: ChangedOrigin,
    max_depth: int = 4,
) -> list[TracedImpactPath]:
    """Trace actual incoming dependency paths from origin to affected dependents."""
    if origin.origin_node_id not in graph or max_depth < 1:
        return []

    traced: list[TracedImpactPath] = []
    # Queue holds: (current_node_id, path_nodes, rel_types, file_paths, res_statuses)
    queue: deque[tuple[str, list[str], list[str], list[str], list[str]]] = deque(
        [(origin.origin_node_id, [origin.origin_node_id], [], [origin.file_path], [])]
    )

    while queue:
        current_id, path_nodes, rel_types, file_paths, res_statuses = queue.popleft()
        depth = len(rel_types)
        if depth >= max_depth:
            continue

        # Incoming edges: dependent_id --[rel]--> current_id
        for dependent_id, _target, data in graph.in_edges(current_id, data=True):
            rel = str(data.get("relationship_type", ""))
            if rel not in DEPENDENCY_RELATIONSHIPS:
                continue
            if dependent_id in path_nodes:
                continue  # Prevent cycles in a single path

            node_data = graph.nodes.get(dependent_id, {})
            if node_data.get("node_type") == "Repository":
                continue

            res_status = str(data.get("resolution_status", "resolved"))
            dep_file = node_data.get("file_path") or data.get("file_path")
            new_path = [*path_nodes, dependent_id]
            new_rels = [*rel_types, rel]
            new_files = [*file_paths, dep_file] if dep_file else list(file_paths)
            new_statuses = [*res_statuses, res_status]

            overall_status = (
                "unresolved"
                if "unresolved" in new_statuses
                else "external"
                if "external" in new_statuses
                else "resolved"
            )
            new_depth = len(new_rels)
            if overall_status == "unresolved":
                impact_type = "unresolved"
            elif new_depth == 1:
                impact_type = "direct"
            else:
                impact_type = "indirect"

            traced.append(
                TracedImpactPath(
                    origin=origin,
                    affected_node_id=dependent_id,
                    path_nodes=new_path,
                    relationship_types=new_rels,
                    source_file_paths=new_files,
                    distance=new_depth,
                    impact_type=impact_type,
                    resolution_status=overall_status,
                )
            )
            queue.append((dependent_id, new_path, new_rels, new_files, new_statuses))

    return traced


def identify_direct_impacts(
    graph: nx.MultiDiGraph,
    origins: list[ChangedOrigin],
) -> list[TracedImpactPath]:
    """Identify all 1-hop direct dependency impacts."""
    direct: list[TracedImpactPath] = []
    for origin in origins:
        direct.extend(trace_impact_paths(graph, origin, max_depth=1))
    return direct


def identify_transitive_impacts(
    graph: nx.MultiDiGraph,
    origins: list[ChangedOrigin],
    max_depth: int = 4,
) -> list[TracedImpactPath]:
    """Identify multi-hop transitive dependency impacts (distance >= 2)."""
    transitive: list[TracedImpactPath] = []
    for origin in origins:
        for path in trace_impact_paths(graph, origin, max_depth=max_depth):
            if path.distance >= 2:
                transitive.append(path)
    return transitive


def calculate_impact_scores(
    path: TracedImpactPath,
    path_count: int = 1,
    in_cycle: bool = False,
    weights: dict[str, Any] | None = None,
) -> tuple[float, dict[str, float]]:
    """Calculate a transparent, deterministic 0-100 impact score with breakdown."""
    w = weights or DEFAULT_IMPACT_WEIGHTS
    primary_rel = path.relationship_types[0] if path.relationship_types else REL_REFERENCES
    rel_score = float(w["relationship"].get(primary_rel, 20.0))
    sym_score = float(w["symbol_type"].get(path.origin.symbol_type, 8.0))
    sig_bonus = float(w["signature_change_bonus"]) if path.origin.signature_changed else 0.0

    if path.distance <= 1:
        dist_score = float(w["direct_distance_bonus"])
    else:
        dist_score = max(2.0, float(w["direct_distance_bonus"]) / path.distance)

    multi_bonus = min(
        float(w["max_multi_path_bonus"]),
        max(0, path_count - 1) * float(w["multi_path_step"]),
    )
    cycle_bonus = float(w["circular_dependency_bonus"]) if in_cycle else 0.0
    multiplier = float(w["resolution_multiplier"].get(path.resolution_status, 0.7))

    raw_total = (rel_score + sym_score + sig_bonus + dist_score + multi_bonus + cycle_bonus) * multiplier
    normalized = round(max(0.0, min(100.0, raw_total)), 2)

    breakdown = {
        "relationship_score": rel_score,
        "symbol_score": sym_score,
        "signature_bonus": sig_bonus,
        "distance_score": round(dist_score, 2),
        "multi_path_bonus": multi_bonus,
        "cycle_bonus": cycle_bonus,
        "resolution_multiplier": multiplier,
    }
    return normalized, breakdown


def classify_impact_severity(
    score: float,
    resolution_status: str = "resolved",
    thresholds: dict[ImpactLevel, float] | None = None,
) -> ImpactLevel:
    """Classify impact severity from normalized score and evidence resolution status."""
    t = thresholds or DEFAULT_SEVERITY_THRESHOLDS
    if score >= t[ImpactLevel.CRITICAL] and resolution_status == "resolved":
        return ImpactLevel.CRITICAL
    if score >= t[ImpactLevel.HIGH]:
        return ImpactLevel.HIGH
    if score >= t[ImpactLevel.MEDIUM]:
        return ImpactLevel.MEDIUM
    if score >= t[ImpactLevel.LOW]:
        return ImpactLevel.LOW
    return ImpactLevel.INFORMATIONAL


def generate_impact_explanations(
    graph: nx.MultiDiGraph,
    primary_path: TracedImpactPath,
) -> str:
    """Generate a deterministic, evidence-backed explanation from the traced dependency path."""
    affected_data = graph.nodes.get(primary_path.affected_node_id, {})
    affected_name = affected_data.get("qualified_name") or primary_path.affected_node_id
    origin_name = f"{primary_path.origin.file_path}:{primary_path.origin.symbol_name}"

    if primary_path.resolution_status == "unresolved":
        return (
            f"{affected_name} has a possible or unresolved dependency on modified "
            f"{origin_name} (path depth {primary_path.distance})."
        )

    rel_chain = " -> ".join(primary_path.relationship_types)
    if primary_path.distance == 1:
        return (
            f"{affected_name} may be directly affected because it {rel_chain.lower()} "
            f"modified {origin_name}."
        )
    return (
        f"{affected_name} may be indirectly affected across {primary_path.distance} hops "
        f"({rel_chain}) originating from modified {origin_name}."
    )


def collect_impact_evidence(
    analysis_id: int | None,
    primary_path: TracedImpactPath,
    all_paths: list[TracedImpactPath],
) -> tuple[list[dict[str, Any]], bool]:
    """Collect traceable evidence records for an impact finding."""
    evidence_items: list[dict[str, Any]] = []
    evidence_complete = True

    for idx, p in enumerate(all_paths):
        if not p.path_nodes or not p.relationship_types:
            evidence_complete = False
        evidence_items.append(
            {
                "analysis_id": analysis_id,
                "source_type": "dependency_path" if idx == 0 else "alternate_dependency_path",
                "source_reference": f"{p.origin.file_path}:{p.origin.symbol_name}",
                "content": (
                    f"Path ({' -> '.join(p.path_nodes)}) via "
                    f"[{', '.join(p.relationship_types)}]"
                ),
                "confidence": 1.0 if p.resolution_status == "resolved" else 0.5,
                "metadata": {
                    "changed_file_path": p.origin.file_path,
                    "changed_symbol": p.origin.symbol_name,
                    "changed_line_range": p.origin.line_range,
                    "impact_path": p.path_nodes,
                    "relationship_types": p.relationship_types,
                    "graph_node_ids": p.path_nodes,
                    "resolution_status": p.resolution_status,
                    "evidence_complete": bool(p.path_nodes and p.relationship_types),
                },
            }
        )

    if not evidence_items:
        evidence_complete = False

    return evidence_items, evidence_complete


def deduplicate_impact_findings(
    traced_paths: list[TracedImpactPath],
) -> dict[str, list[TracedImpactPath]]:
    """Group traced paths by affected_node_id to prevent duplicate findings for the same component."""
    grouped: dict[str, list[TracedImpactPath]] = {}
    seen_signatures: set[tuple[str, str, tuple[str, ...]]] = set()

    for path in traced_paths:
        sig = (path.origin.origin_node_id, path.affected_node_id, tuple(path.path_nodes))
        if sig in seen_signatures:
            continue
        seen_signatures.add(sig)
        grouped.setdefault(path.affected_node_id, []).append(path)

    return grouped


def rank_impact_findings(findings: list[ImpactFindingSpec]) -> list[ImpactFindingSpec]:
    """Sort findings deterministically by impact_score desc, distance asc, node_id asc."""
    return sorted(
        findings,
        key=lambda f: (-f.impact_score, f.dependency_distance, f.affected_node_id),
    )


def calculate_impact_statistics(findings: list[ImpactFindingSpec]) -> dict[str, Any]:
    """Compute aggregate impact statistics from findings."""
    by_severity: dict[str, int] = {level.value: 0 for level in ImpactLevel}
    by_file: dict[str, int] = {}
    by_symbol_type: dict[str, int] = {}
    direct_count = 0
    indirect_count = 0
    resolved_count = 0
    unresolved_count = 0
    incomplete_evidence = 0
    scores: list[float] = []
    max_depth = 0

    for f in findings:
        by_severity[f.severity.value] = by_severity.get(f.severity.value, 0) + 1
        if f.affected_file_path:
            by_file[f.affected_file_path] = by_file.get(f.affected_file_path, 0) + 1
        sym_type = f.metadata.get("affected_node_type", "Unknown")
        by_symbol_type[sym_type] = by_symbol_type.get(sym_type, 0) + 1

        if f.impact_type == "direct":
            direct_count += 1
        else:
            indirect_count += 1

        if f.resolution_status == "resolved":
            resolved_count += 1
        else:
            unresolved_count += 1

        if not f.metadata.get("evidence_complete", True):
            incomplete_evidence += 1

        scores.append(f.impact_score)
        max_depth = max(max_depth, f.dependency_distance)

    avg_score = round(sum(scores) / len(scores), 2) if scores else 0.0
    highest_score = max(scores) if scores else 0.0

    return {
        "total_impacted_components": len(findings),
        "direct_impacts": direct_count,
        "indirect_impacts": indirect_count,
        "findings_by_severity": by_severity,
        "findings_by_file": by_file,
        "findings_by_symbol_type": by_symbol_type,
        "average_impact_score": avg_score,
        "highest_impact_score": highest_score,
        "maximum_dependency_depth": max_depth,
        "resolved_relationships": resolved_count,
        "unresolved_relationships": unresolved_count,
        "findings_with_incomplete_evidence": incomplete_evidence,
    }


def analyze_change_impact(
    graph: nx.MultiDiGraph,
    changed_files: list[dict[str, Any]],
    analysis_id: int | None = None,
    max_depth: int = 4,
) -> tuple[list[ImpactFindingSpec], dict[str, Any], list[dict[str, str]]]:
    """Run full deterministic, evidence-based impact analysis over diff + dependency graph."""
    origins, warnings = _resolve_origins(graph, changed_files)
    if not origins:
        stats = calculate_impact_statistics([])
        return [], stats, warnings

    all_paths: list[TracedImpactPath] = []
    for origin in origins:
        all_paths.extend(trace_impact_paths(graph, origin, max_depth=max_depth))

    cycles = detect_circular_dependencies(graph)
    cycle_node_ids: set[str] = {nid for cycle in cycles for nid in cycle.get("node_ids", [])}

    grouped = deduplicate_impact_findings(all_paths)
    findings: list[ImpactFindingSpec] = []

    for affected_node_id, paths in grouped.items():
        # Pick shortest, highest-resolution path as primary
        sorted_paths = sorted(
            paths,
            key=lambda p: (
                0 if p.resolution_status == "resolved" else 1,
                p.distance,
                len(p.path_nodes),
            ),
        )
        primary = sorted_paths[0]
        in_cycle = (
            primary.origin.origin_node_id in cycle_node_ids
            or affected_node_id in cycle_node_ids
        )
        score, breakdown = calculate_impact_scores(
            primary,
            path_count=len(sorted_paths),
            in_cycle=in_cycle,
        )
        severity = classify_impact_severity(score, resolution_status=primary.resolution_status)
        explanation = generate_impact_explanations(graph, primary)
        evidence_items, evidence_complete = collect_impact_evidence(
            analysis_id=analysis_id,
            primary_path=primary,
            all_paths=sorted_paths,
        )

        node_data = graph.nodes.get(affected_node_id, {})
        affected_component = node_data.get("qualified_name") or affected_node_id
        affected_file_path = node_data.get("file_path")
        affected_symbol = node_data.get("name")

        findings.append(
            ImpactFindingSpec(
                origin_node_id=primary.origin.origin_node_id,
                affected_node_id=affected_node_id,
                affected_component=affected_component,
                affected_file_path=affected_file_path,
                affected_symbol=affected_symbol,
                impact_score=score,
                severity=severity,
                impact_type=primary.impact_type,
                dependency_distance=primary.distance,
                resolution_status=primary.resolution_status,
                confidence=1.0 if primary.resolution_status == "resolved" else 0.5,
                explanation=explanation,
                evidence_reference=f"{primary.origin.file_path}:{primary.origin.symbol_name}",
                impact_path={
                    "origin_node_id": primary.origin.origin_node_id,
                    "affected_node_id": affected_node_id,
                    "path_nodes": primary.path_nodes,
                    "relationship_types": primary.relationship_types,
                    "source_file_paths": primary.source_file_paths,
                    "depth": primary.distance,
                    "changed_symbol": {
                        "name": primary.origin.symbol_name,
                        "type": primary.origin.symbol_type,
                        "change_type": primary.origin.change_type,
                        "signature_changed": primary.origin.signature_changed,
                        "line_range": primary.origin.line_range,
                    },
                },
                evidence_items=evidence_items,
                metadata={
                    "affected_node_type": node_data.get("node_type", "Unknown"),
                    "path_count": len(sorted_paths),
                    "in_cycle": in_cycle,
                    "evidence_complete": evidence_complete,
                    "score_breakdown": breakdown,
                },
            )
        )

    ranked = rank_impact_findings(findings)
    stats = calculate_impact_statistics(ranked)
    return ranked, stats, warnings
