"""Unit tests for Dependency & Impact Reasoning service."""

import networkx as nx
import pytest
from pydantic import ValidationError

from app.agents.context import AnalysisContext
from app.schemas.dependency_impact import (
    DependencyConclusionCategory,
    DependencyImpactInput,
)
from app.services.dependency_impact_service import (
    build_deterministic_dependency_impact,
    merge_dependency_llm_or_fallback,
)
from app.services.graph_service import REL_CALLS, REL_IMPORTS, build_repository_graph, serialize_graph


def _context_with_graph() -> tuple[AnalysisContext, nx.MultiDiGraph]:
    snapshot = {
        "pay.py": "def charge(x: int) -> int:\n    return x\n",
        "order.py": "from pay import charge\n\ndef create_order(x: int) -> int:\n    return charge(x)\n",
        "api.py": "from order import create_order\n\ndef submit(x: int) -> int:\n    return create_order(x)\n",
    }
    built = build_repository_graph(snapshot, "shop")
    serialized = serialize_graph(built.graph)
    ctx = AnalysisContext(
        analysis_id=1,
        repository_id=1,
        changed_files=[{"file_path": "pay.py", "change_type": "modified"}],
        changed_symbols=[
            {
                "file_path": "pay.py",
                "symbol_name": "charge",
                "qualified_name": "charge",
                "symbol_type": "function",
                "symbol_change_type": "modified",
                "signature_changed": True,
            }
        ],
        impact_findings=[
            {
                "id": 10,
                "affected_node_id": "function:order.create_order",
                "impact_score": 82.0,
                "evidence_confidence_score": 95.0,
            }
        ],
        evidence_records=[{"id": 50, "finding_id": 10}],
        execution_metadata={
            "graph_nodes": serialized["nodes"],
            "graph_edges": serialized["edges"],
        },
    )
    return ctx, built.graph


def test_invalid_traversal_depth_rejected() -> None:
    with pytest.raises(ValidationError):
        DependencyImpactInput(analysis_id=1, traversal_depth=0)
    with pytest.raises(ValidationError):
        DependencyImpactInput(analysis_id=1, traversal_depth=25)
    with pytest.raises(ValidationError):
        DependencyImpactInput(analysis_id=1, file_filters=["../secret.py"])


def test_direct_transitive_blast_radius_and_score_preservation() -> None:
    ctx, _ = _context_with_graph()
    out = build_deterministic_dependency_impact(
        ctx, DependencyImpactInput(analysis_id=1, traversal_depth=3)
    )
    assert out.analysis_mode == "deterministic_fallback"
    assert len(out.direct_dependents) >= 1
    assert len(out.transitive_dependents) >= 1
    assert out.blast_radius_summary.direct_dependents_count == len(out.direct_dependents)
    assert out.blast_radius_summary.transitive_dependents_count == len(out.transitive_dependents)

    # Preserve existing_impact_score on function:order.create_order
    order_comp = next(c for c in out.direct_dependents if c.node_id == "function:order.create_order")
    assert order_comp.existing_impact_score == 82.0
    assert order_comp.impact_finding_id == 10


def test_cycle_safe_multiple_paths_and_unresolved_handling() -> None:
    g = nx.MultiDiGraph()
    for nid, fp in [
        ("function:a.fn", "a.py"),
        ("function:b.mid1", "b.py"),
        ("function:c.mid2", "c.py"),
        ("function:d.target", "d.py"),
        ("function:u.caller", "u.py"),
    ]:
        g.add_node(nid, node_id=nid, node_type="Function", name=nid, qualified_name=nid, file_path=fp)

    # Two distinct paths from a.fn -> d.target + a cycle between b.mid1 and c.mid2
    g.add_edge("function:b.mid1", "function:a.fn", relationship_type=REL_CALLS, resolution_status="resolved")
    g.add_edge("function:c.mid2", "function:a.fn", relationship_type=REL_CALLS, resolution_status="resolved")
    g.add_edge("function:d.target", "function:b.mid1", relationship_type=REL_CALLS, resolution_status="resolved")
    g.add_edge("function:d.target", "function:c.mid2", relationship_type=REL_CALLS, resolution_status="resolved")
    g.add_edge("function:b.mid1", "function:c.mid2", relationship_type=REL_IMPORTS, resolution_status="resolved")
    g.add_edge("function:c.mid2", "function:b.mid1", relationship_type=REL_IMPORTS, resolution_status="resolved")
    # Unresolved call
    g.add_edge("function:u.caller", "function:a.fn", relationship_type=REL_CALLS, resolution_status="unresolved")

    ctx = AnalysisContext(
        analysis_id=2,
        repository_id=1,
        changed_files=[{"file_path": "a.py", "change_type": "modified"}],
        changed_symbols=[
            {"file_path": "a.py", "symbol_name": "fn", "qualified_name": "fn", "symbol_type": "function"}
        ],
    )
    out = build_deterministic_dependency_impact(
        ctx, DependencyImpactInput(analysis_id=2, traversal_depth=4), graph=g
    )
    # d.target appears only once in transitive_dependents with distinct_paths_count >= 2
    d_comps = [c for c in out.transitive_dependents if c.node_id == "function:d.target"]
    assert len(d_comps) == 1
    assert d_comps[0].distinct_paths_count >= 2
    assert any(c.node_id == "function:u.caller" for c in out.unresolved_dependencies)


def test_empty_graph_and_llm_merge_fallback() -> None:
    empty_ctx = AnalysisContext(analysis_id=3, repository_id=1)
    empty_out = build_deterministic_dependency_impact(
        empty_ctx, DependencyImpactInput(analysis_id=3)
    )
    assert empty_out.conclusions[0].category == DependencyConclusionCategory.INSUFFICIENT_EVIDENCE
    assert empty_out.confidence_assessment == 10.0

    ctx, _ = _context_with_graph()
    det = build_deterministic_dependency_impact(ctx, DependencyImpactInput(analysis_id=1))

    out_mock, w_mock = merge_dependency_llm_or_fallback("[mock:gpt-4o-mini] ok", det)
    assert out_mock.analysis_mode == "deterministic_fallback"
    assert w_mock

    out_bad, w_bad = merge_dependency_llm_or_fallback("invalid json", det)
    assert out_bad.analysis_mode == "deterministic_fallback"
    assert w_bad

    out_ai, w_ai = merge_dependency_llm_or_fallback(
        '{"executive_summary": "AI blast radius summary.", "investigation_recommendations": ["Test order.create_order"], "key_propagation_notes": ["Propagates to api.submit"]}',
        det,
    )
    assert out_ai.analysis_mode == "ai_assisted"
    assert w_ai == []
