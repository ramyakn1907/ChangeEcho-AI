"""Unit tests for the Evidence-Based Code Impact Analysis Engine."""

import networkx as nx

from app.db.models import ImpactLevel
from app.services.graph_service import (
    REL_CALLS,
    REL_IMPORTS,
    REL_INHERITS,
    build_repository_graph,
)
from app.services.impact_service import (
    ChangedOrigin,
    TracedImpactPath,
    analyze_change_impact,
    calculate_impact_scores,
    classify_impact_severity,
    deduplicate_impact_findings,
)


def test_no_changed_files_returns_empty_findings() -> None:
    built = build_repository_graph({"app.py": "def ok():\n    return 1\n"}, "repo")
    findings, stats, warnings = analyze_change_impact(built.graph, [])
    assert findings == []
    assert stats["total_impacted_components"] == 0
    assert warnings == []


def test_direct_transitive_and_multihop_call_impact() -> None:
    snapshot = {
        "payment.py": (
            "def process_payment(amount: float) -> bool:\n"
            "    return amount > 0\n"
        ),
        "order.py": (
            "from payment import process_payment\n\n"
            "def create_order(amount: float) -> bool:\n"
            "    return process_payment(amount)\n"
        ),
        "checkout.py": (
            "from order import create_order\n\n"
            "def submit_order(amount: float) -> bool:\n"
            "    return create_order(amount)\n"
        ),
    }
    built = build_repository_graph(snapshot, "shop")
    changed_files = [
        {
            "file_path": "payment.py",
            "change_type": "modified",
            "symbols": [
                {
                    "symbol_name": "process_payment",
                    "qualified_name": "process_payment",
                    "symbol_type": "function",
                    "symbol_change_type": "modified",
                    "signature_changed": True,
                    "start_line": 1,
                    "end_line": 2,
                }
            ],
        }
    ]

    findings, stats, _warnings = analyze_change_impact(built.graph, changed_files, analysis_id=1)
    assert len(findings) >= 2
    by_id = {f.affected_node_id: f for f in findings}

    # Direct dependent: order.create_order calls symbol:payment.process_payment (or module:order imports module:payment)
    assert "function:order.create_order" in by_id
    order_finding = by_id["function:order.create_order"]
    assert order_finding.impact_type == "direct"
    assert order_finding.dependency_distance == 1
    assert "process_payment" in order_finding.explanation
    assert len(order_finding.evidence_items) >= 1
    assert order_finding.impact_path["path_nodes"][0] in {
        "symbol:payment.process_payment",
        "function:payment.process_payment",
    }

    assert "module:order" in by_id
    assert "module:checkout" in by_id
    checkout_mod = by_id["module:checkout"]
    assert checkout_mod.impact_type == "indirect"
    assert checkout_mod.dependency_distance == 2
    assert stats["direct_impacts"] >= 1
    assert stats["indirect_impacts"] >= 1


def test_class_inheritance_and_import_impact() -> None:
    snapshot = {
        "base.py": "class BaseModel:\n    pass\n",
        "child.py": "from base import BaseModel\n\nclass User(BaseModel):\n    pass\n",
    }
    built = build_repository_graph(snapshot, "orm")
    changed = [
        {
            "file_path": "base.py",
            "change_type": "modified",
            "symbols": [
                {
                    "symbol_name": "BaseModel",
                    "qualified_name": "BaseModel",
                    "symbol_type": "class",
                    "symbol_change_type": "modified",
                    "signature_changed": True,
                    "start_line": 1,
                    "end_line": 2,
                }
            ],
        }
    ]
    findings, _stats, _ = analyze_change_impact(built.graph, changed)
    by_id = {f.affected_node_id: f for f in findings}
    assert "module:child" in by_id
    assert "class:child.User" in by_id
    assert REL_INHERITS in by_id["class:child.User"].impact_path["relationship_types"]


def test_unresolved_relationship_and_circular_dependency_handling() -> None:
    g = nx.MultiDiGraph()
    g.add_node("function:a.fn", node_id="function:a.fn", node_type="Function", name="fn", qualified_name="a.fn", file_path="a.py")
    g.add_node("function:b.caller", node_id="function:b.caller", node_type="Function", name="caller", qualified_name="b.caller", file_path="b.py")
    g.add_node("module:a", node_id="module:a", node_type="Module", name="a", qualified_name="a", file_path="a.py")
    g.add_node("module:b", node_id="module:b", node_type="Module", name="b", qualified_name="b", file_path="b.py")
    g.add_edge("function:b.caller", "function:a.fn", relationship_type=REL_CALLS, resolution_status="unresolved", file_path="b.py")
    g.add_edge("module:a", "module:b", relationship_type=REL_IMPORTS, resolution_status="resolved", file_path="a.py")
    g.add_edge("module:b", "module:a", relationship_type=REL_IMPORTS, resolution_status="resolved", file_path="b.py")

    changed = [
        {
            "file_path": "a.py",
            "change_type": "modified",
            "symbols": [
                {
                    "symbol_name": "fn",
                    "qualified_name": "fn",
                    "symbol_type": "function",
                    "symbol_change_type": "modified",
                    "signature_changed": True,
                }
            ],
        }
    ]
    findings, stats, _ = analyze_change_impact(g, changed)
    by_id = {f.affected_node_id: f for f in findings}
    caller_finding = by_id["function:b.caller"]
    assert caller_finding.impact_type == "unresolved"
    assert caller_finding.severity != ImpactLevel.CRITICAL
    assert stats["unresolved_relationships"] >= 1


def test_deterministic_scoring_normalization_severity_and_deduplication() -> None:
    origin = ChangedOrigin(
        origin_node_id="function:a.fn",
        file_path="a.py",
        symbol_name="fn",
        symbol_type="function",
        change_type="modified",
        signature_changed=True,
    )
    p1 = TracedImpactPath(
        origin=origin,
        affected_node_id="function:b.use",
        path_nodes=["function:a.fn", "function:b.use"],
        relationship_types=[REL_CALLS],
        source_file_paths=["a.py", "b.py"],
        distance=1,
        impact_type="direct",
        resolution_status="resolved",
    )
    p2 = TracedImpactPath(
        origin=origin,
        affected_node_id="function:b.use",
        path_nodes=["function:a.fn", "function:mid", "function:b.use"],
        relationship_types=[REL_CALLS, REL_CALLS],
        source_file_paths=["a.py", "mid.py", "b.py"],
        distance=2,
        impact_type="indirect",
        resolution_status="resolved",
    )

    grouped = deduplicate_impact_findings([p1, p1, p2])
    assert len(grouped) == 1
    assert len(grouped["function:b.use"]) == 2

    score1, _ = calculate_impact_scores(p1, path_count=2, in_cycle=True)
    score2, _ = calculate_impact_scores(p1, path_count=2, in_cycle=True)
    assert score1 == score2
    assert 0.0 <= score1 <= 100.0
    assert classify_impact_severity(85.0, "resolved") == ImpactLevel.CRITICAL
    assert classify_impact_severity(85.0, "unresolved") == ImpactLevel.HIGH
    assert classify_impact_severity(65.0, "resolved") == ImpactLevel.HIGH
    assert classify_impact_severity(45.0, "resolved") == ImpactLevel.MEDIUM
    assert classify_impact_severity(25.0, "resolved") == ImpactLevel.LOW
    assert classify_impact_severity(10.0, "resolved") == ImpactLevel.INFORMATIONAL
