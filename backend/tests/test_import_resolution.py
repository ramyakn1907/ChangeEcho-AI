"""Regression tests for project-internal Python import resolution (source-root suffix matching)."""

from __future__ import annotations

from typing import Any

from app.services.graph_service import build_repository_graph, validate_graph
from app.services.impact_service import analyze_change_impact

SVC = "def f(x):\n    return x\n\nclass Base:\n    pass\n"


def _imports(graph, module: str) -> dict[str, str]:
    return {
        target: data.get("resolution_status")
        for _src, target, data in graph.out_edges(f"module:{module}", data=True)
        if data.get("relationship_type") == "IMPORTS"
    }


def _monorepo(extra: dict[str, str] | None = None) -> dict[str, str]:
    files = {
        "backend/app/__init__.py": "",
        "backend/app/services/__init__.py": "",
        "backend/app/services/svc.py": SVC,
        "backend/tests/__init__.py": "",
    }
    files.update(extra or {})
    return files


# 1. backend.app module vs app import --------------------------------------------------------


def test_source_root_import_resolves_to_repository_module() -> None:
    built = build_repository_graph(
        _monorepo(
            {
                "backend/tests/test_svc.py": (
                    "from app.services.svc import f\n"
                    "import app.services.svc as svc_mod\n"
                    "from app.services import svc\n\n"
                    "def test_f():\n    assert f(1) == 1\n"
                ),
            }
        )
    )
    g = built.graph
    assert validate_graph(g) == []
    edges = _imports(g, "backend.tests.test_svc")
    assert edges.get("module:backend.app.services.svc") == "resolved"
    assert edges.get("module:backend.app.services") == "resolved"
    assert not any(t.startswith("external:app") for t in edges)

    # The call now targets the canonical project symbol, so it links test -> production.
    call_targets = {
        t for _s, t, d in g.out_edges("function:backend.tests.test_svc.test_f", data=True)
        if d.get("relationship_type") == "CALLS"
    }
    assert "symbol:backend.app.services.svc.f" in call_targets


def test_inheritance_and_attribute_calls_use_canonical_names() -> None:
    built = build_repository_graph(
        _monorepo(
            {
                "backend/app/worker.py": (
                    "from app.services.svc import Base\n"
                    "import app.services.svc as s\n\n"
                    "class Worker(Base):\n"
                    "    def run(self):\n        return s.f(1)\n"
                ),
            }
        )
    )
    g = built.graph
    inherits = {
        t for _s, t, d in g.out_edges("class:backend.app.worker.Worker", data=True)
        if d.get("relationship_type") == "INHERITS"
    }
    assert inherits == {"class:backend.app.services.svc.Base"}
    calls = {
        t for _s, t, d in g.out_edges("method:backend.app.worker.Worker.run", data=True)
        if d.get("relationship_type") == "CALLS"
    }
    assert "symbol:backend.app.services.svc.f" in calls


def test_production_change_now_reaches_tests_through_impact_analysis() -> None:
    built = build_repository_graph(
        _monorepo(
            {
                "backend/tests/test_svc.py": (
                    "from app.services.svc import f\n\ndef test_f():\n    assert f(1) == 1\n"
                ),
            }
        )
    )
    changed: list[dict[str, Any]] = [
        {
            "file_path": "backend/app/services/svc.py",
            "change_type": "modified",
            "symbols": [
                {
                    "symbol_name": "f",
                    "qualified_name": "f",
                    "symbol_type": "function",
                    "symbol_change_type": "modified",
                    "signature_changed": True,
                }
            ],
        }
    ]
    findings, _stats, _warnings = analyze_change_impact(built.graph, changed)
    affected = {f.affected_node_id for f in findings}
    assert "function:backend.tests.test_svc.test_f" in affected


# 2. unique suffix matching ------------------------------------------------------------------


def test_unique_suffix_match_for_top_level_module_in_source_root() -> None:
    built = build_repository_graph(
        _monorepo(
            {
                "backend/main.py": "app = object()\n",
                "backend/tests/test_main.py": "from main import app\n",
            }
        )
    )
    assert _imports(built.graph, "backend.tests.test_main").get("module:backend.main") == "resolved"


def test_suffix_inside_a_package_is_never_treated_as_a_source_root() -> None:
    """``import config`` must not bind to backend.app.core.config: backend/app/core is a package."""
    built = build_repository_graph(
        _monorepo(
            {
                "backend/app/core/__init__.py": "",
                "backend/app/core/config.py": "X = 1\n",
                "backend/tests/test_cfg.py": "import config\n",
            }
        )
    )
    edges = _imports(built.graph, "backend.tests.test_cfg")
    assert edges == {"external:config": "external"}


# 3. ambiguous suffix matches ----------------------------------------------------------------


def test_ambiguous_suffix_is_recorded_as_unresolved_and_never_guessed() -> None:
    built = build_repository_graph(
        {
            "backend/app/__init__.py": "",
            "backend/app/svc.py": SVC,
            "worker/app/__init__.py": "",
            "worker/app/svc.py": SVC,
            "scripts/run.py": "from app.svc import f\n\nf(1)\n",
        }
    )
    g = built.graph
    assert validate_graph(g) == []
    edges = _imports(g, "scripts.run")
    assert edges == {"unresolved:import:app.svc": "unresolved"}
    node = g.nodes["unresolved:import:app.svc"]
    assert node["metadata"]["ambiguous"] is True
    assert node["metadata"]["candidates"] == ["backend.app.svc", "worker.app.svc"]
    assert "module:backend.app.svc" not in edges and "module:worker.app.svc" not in edges


# 4. genuine third-party and standard-library imports ---------------------------------------


def test_third_party_and_stdlib_imports_stay_external() -> None:
    built = build_repository_graph(
        _monorepo(
            {
                # A project module that shares a name with the standard library.
                "backend/json.py": "def dumps(x):\n    return ''\n",
                "backend/app/services/use.py": (
                    "import json\nimport pytest\nfrom fastapi import FastAPI\nfrom sqlalchemy.orm import Session\n"
                ),
            }
        )
    )
    edges = _imports(built.graph, "backend.app.services.use")
    assert edges == {
        "external:json": "external",
        "external:pytest": "external",
        "external:fastapi": "external",
        "external:sqlalchemy.orm": "external",
    }


# 5. unresolved imports ----------------------------------------------------------------------


def test_missing_project_submodule_resolves_to_deepest_known_package() -> None:
    built = build_repository_graph(
        _monorepo({"backend/tests/test_x.py": "import app.services.missing\n"})
    )
    assert _imports(built.graph, "backend.tests.test_x") == {"module:backend.app.services": "resolved"}


def test_unknown_top_level_import_is_external_not_project() -> None:
    built = build_repository_graph(
        _monorepo({"backend/tests/test_x.py": "from nowhere.at.all import thing\n"})
    )
    assert _imports(built.graph, "backend.tests.test_x") == {"external:nowhere.at.all": "external"}


# 6. existing behaviour ----------------------------------------------------------------------


def test_repository_root_layout_is_unchanged() -> None:
    built = build_repository_graph(
        {
            "pkg/__init__.py": "",
            "pkg/a.py": "def g():\n    return 1\n",
            "pkg/b.py": "from pkg.a import g\nfrom . import a\nimport pkg.a\nimport os\n\ndef h():\n    return g()\n",
        }
    )
    edges = _imports(built.graph, "pkg.b")
    # ``from . import a`` resolves to the package itself, as before this fix.
    assert edges == {"module:pkg.a": "resolved", "module:pkg": "resolved", "external:os": "external"}
    calls = {
        t for _s, t, d in built.graph.out_edges("function:pkg.b.h", data=True)
        if d.get("relationship_type") == "CALLS"
    }
    assert calls == {"symbol:pkg.a.g"}


def test_relative_imports_are_not_suffix_matched() -> None:
    built = build_repository_graph(
        _monorepo({"backend/app/services/rel.py": "from .svc import f\nfrom .gone import y\n"})
    )
    edges = _imports(built.graph, "backend.app.services.rel")
    assert edges.get("module:backend.app.services.svc") == "resolved"
    assert "external:backend.app.services.gone" in edges
