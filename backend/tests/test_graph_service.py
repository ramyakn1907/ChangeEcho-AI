"""Unit tests for the NetworkX Code Dependency Graph Construction Engine."""

from app.services.graph_service import (
    REL_CALLS,
    REL_CONTAINS,
    REL_DEFINES,
    REL_IMPORTS,
    REL_INHERITS,
    GraphEdgeSpec,
    add_graph_relationships,
    build_repository_graph,
    detect_circular_dependencies,
    extract_class_inheritance,
    extract_function_calls,
    extract_import_dependencies,
    extract_symbol_nodes,
    get_direct_dependencies,
    get_direct_dependents,
    get_node_details,
    get_shortest_dependency_path,
    get_transitive_dependencies,
    get_transitive_dependents,
    serialize_graph,
    validate_graph,
)


def test_empty_repository_graph() -> None:
    built = build_repository_graph({}, repository_name="empty-repo")
    assert built.statistics["total_nodes"] == 1
    assert built.statistics["total_edges"] == 0
    assert built.statistics["files_analyzed"] == 0
    assert validate_graph(built.graph) == []


def test_python_nodes_imports_calls_inheritance_and_nested_functions() -> None:
    snapshot = {
        "pkg/__init__.py": "",
        "pkg/base.py": (
            "class BaseService:\n"
            "    def ping(self) -> str:\n"
            "        return 'pong'\n"
        ),
        "pkg/worker.py": (
            "import json\n"
            "from pkg.base import BaseService\n\n"
            "def helper(x: int) -> int:\n"
            "    def inner(y: int) -> int:\n"
            "        return y + 1\n"
            "    return inner(x)\n\n"
            "class Worker(BaseService):\n"
            "    def run(self) -> int:\n"
            "        unknown_external_call()\n"
            "        json.dumps({'ok': True})\n"
            "        return helper(1)\n"
        ),
    }

    built = build_repository_graph(snapshot, repository_name="demo")
    g = built.graph
    assert validate_graph(g) == []

    # File, Module, Class, Function, Method nodes
    node_types = {data["node_type"] for _nid, data in g.nodes(data=True)}
    assert {"Repository", "File", "Module", "Class", "Function", "Method", "Import"}.issubset(
        node_types
    )
    assert "function:pkg.worker.helper" in g
    assert "function:pkg.worker.helper.inner" in g
    assert "class:pkg.worker.Worker" in g
    assert "method:pkg.worker.Worker.run" in g

    # Imports (resolved local + external)
    imports = extract_import_dependencies(g)
    assert any(
        e["source_id"] == "module:pkg.worker"
        and e["target_id"] == "module:pkg.base"
        and e["resolution_status"] == "resolved"
        for e in imports
    )
    assert any(
        e["source_id"] == "module:pkg.worker"
        and e["target_id"] == "external:json"
        and e["resolution_status"] == "external"
        for e in imports
    )

    # Inheritance
    inherits = extract_class_inheritance(g)
    assert any(
        e["source_id"] == "class:pkg.worker.Worker"
        and e["target_id"] == "class:pkg.base.BaseService"
        for e in inherits
    )

    # Calls (resolved, external, unresolved)
    calls = extract_function_calls(g)
    assert any(
        e["source_id"] == "method:pkg.worker.Worker.run"
        and e["target_id"] == "function:pkg.worker.helper"
        and e["resolution_status"] == "resolved"
        for e in calls
    )
    assert any(
        e["source_id"] == "method:pkg.worker.Worker.run"
        and e["target_id"] == "unresolved:call:unknown_external_call"
        and e["resolution_status"] == "unresolved"
        for e in calls
    )
    assert built.statistics["unresolved_relationships"] >= 1
    assert built.statistics["external_dependencies"] >= 1
    assert len(extract_symbol_nodes(g)) > 0


def test_circular_imports_and_traversal() -> None:
    snapshot = {
        "a.py": "import b\ndef fa():\n    pass\n",
        "b.py": "import c\ndef fb():\n    pass\n",
        "c.py": "import a\nimport d\ndef fc():\n    pass\n",
        "d.py": "def fd():\n    pass\n",
    }
    built = build_repository_graph(snapshot, repository_name="cycles-repo")
    g = built.graph

    assert len(built.cycles) == 1
    assert built.cycles[0]["cycle_length"] == 3
    assert set(built.cycles[0]["node_ids"]) == {"module:a", "module:b", "module:c"}
    assert built.statistics["circular_dependency_count"] == 1

    # Direct vs transitive dependencies & dependents with relationship filtering
    direct_deps = get_direct_dependencies(g, "module:a", relationship_types={REL_IMPORTS})
    assert [d["node_id"] for d in direct_deps] == ["module:b"]

    trans_deps_d1 = get_transitive_dependencies(
        g, "module:a", max_depth=1, relationship_types={REL_IMPORTS}
    )
    assert [d["node_id"] for d in trans_deps_d1] == ["module:b"]

    trans_deps_d3 = get_transitive_dependencies(
        g, "module:a", max_depth=3, relationship_types={REL_IMPORTS}
    )
    assert {d["node_id"] for d in trans_deps_d3} == {"module:b", "module:c", "module:d"}

    direct_dependents = get_direct_dependents(g, "module:d", relationship_types={REL_IMPORTS})
    assert [d["node_id"] for d in direct_dependents] == ["module:c"]

    trans_dependents = get_transitive_dependents(
        g, "module:d", max_depth=3, relationship_types={REL_IMPORTS}
    )
    assert {d["node_id"] for d in trans_dependents} == {"module:c", "module:b", "module:a"}

    path = get_shortest_dependency_path(
        g, "module:a", "module:d", relationship_types={REL_IMPORTS}
    )
    assert path == ["module:a", "module:b", "module:c", "module:d"]
    assert get_node_details(g, "module:a")["node_type"] == "Module"


def test_duplicate_edge_prevention_and_serialization() -> None:
    built = build_repository_graph({"one.py": "def f():\n    pass\n"}, repository_name="dedup")
    g = built.graph
    before = g.number_of_edges()
    add_graph_relationships(
        g,
        [
            GraphEdgeSpec(
                source_id="file:one.py",
                target_id="module:one",
                relationship_type=REL_CONTAINS,
                file_path="one.py",
                line_number=None,
            )
        ],
    )
    assert g.number_of_edges() == before

    serialized = serialize_graph(g, warnings=built.warnings)
    assert "nodes" in serialized
    assert "edges" in serialized
    assert "statistics" in serialized
    assert "cycles" in serialized


def test_invalid_python_syntax_and_non_python_files() -> None:
    snapshot = {
        "broken.py": "def bad(:\n    pass\n",
        "web/index.ts": "import { api } from './api';\nexport const x = 1;\n",
        "README.md": "# Docs\n",
    }
    built = build_repository_graph(snapshot, repository_name="mixed")
    assert built.statistics["files_analyzed"] == 3
    assert len(built.warnings) == 3
    assert any("syntax error" in w["message"].lower() for w in built.warnings)
    assert any("typescript" in w["message"].lower() for w in built.warnings)
    assert any("unsupported" in w["message"].lower() for w in built.warnings)
