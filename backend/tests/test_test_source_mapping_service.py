"""Unit tests for source-to-test mapping service."""

from __future__ import annotations

from app.agents.context import AnalysisContext
from app.schemas.test_discovery import (
    DiscoveredTest,
    DiscoveryMethod,
    MappingRelationship,
    TestSourceReference,
)
from app.services.test_source_mapping_service import map_tests_to_sources


def test_direct_symbol_graph_and_unknown_mappings() -> None:
    ctx = AnalysisContext(
        analysis_id=1,
        repository_id=1,
        changed_files=[
            {"file_path": "app/billing.py"},
            {"file_path": "app/auth.py"},
            {"file_path": "app/graph_target.py"},
        ],
        changed_symbols=[
            {"file_path": "app/auth.py", "symbol_name": "verify_token"},
        ],
        execution_metadata={
            "graph_nodes": [
                {"node_id": "n_test", "file_path": "tests/test_graph.py"},
                {"node_id": "n_tgt", "file_path": "app/graph_target.py"},
            ],
            "graph_edges": [{"source": "n_test", "target": "n_tgt"}],
        },
    )

    tests = [
        DiscoveredTest(
            test_identifier="tests/test_b.py::test_bill",
            test_file_path="tests/test_b.py",
            function_or_class_name="test_bill",
            framework="pytest",
            language="python",
            discovery_method=DiscoveryMethod.AST_DISCOVERY,
            source_references=[TestSourceReference(imported_module="app.billing", source_symbol="calc")],
        ),
        DiscoveredTest(
            test_identifier="tests/test_a.py::test_tok",
            test_file_path="tests/test_a.py",
            function_or_class_name="test_tok",
            framework="pytest",
            language="python",
            discovery_method=DiscoveryMethod.AST_DISCOVERY,
            source_references=[TestSourceReference(source_symbol="verify_token")],
        ),
        DiscoveredTest(
            test_identifier="tests/test_graph.py::test_g",
            test_file_path="tests/test_graph.py",
            function_or_class_name="test_g",
            framework="pytest",
            language="python",
            discovery_method=DiscoveryMethod.AST_DISCOVERY,
        ),
        DiscoveredTest(
            test_identifier="tests/test_orphan.py::test_orphan",
            test_file_path="tests/test_orphan.py",
            function_or_class_name="test_orphan",
            framework="pytest",
            language="python",
            discovery_method=DiscoveryMethod.AST_DISCOVERY,
        ),
    ]

    mapped, mappings = map_tests_to_sources(tests, ctx)
    by_test = {m.test_identifier: m for m in mappings}

    assert by_test["tests/test_b.py::test_bill"].mapping_method == MappingRelationship.DIRECT_IMPORT
    assert by_test["tests/test_b.py::test_bill"].source_file == "app/billing.py"

    assert by_test["tests/test_a.py::test_tok"].mapping_method == MappingRelationship.SYMBOL_REFERENCE
    assert by_test["tests/test_a.py::test_tok"].source_symbol == "verify_token"

    assert by_test["tests/test_graph.py::test_g"].mapping_method == MappingRelationship.GRAPH_RELATIONSHIP
    assert by_test["tests/test_graph.py::test_g"].source_file == "app/graph_target.py"

    assert by_test["tests/test_orphan.py::test_orphan"].mapping_method == MappingRelationship.UNKNOWN
    assert by_test["tests/test_orphan.py::test_orphan"].source_file is None
    assert len(mapped) == 4
