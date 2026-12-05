"""Regression tests from the Analysis #2 risk-quality investigation.

Covers the two approved fixes:
  1. Source-root Python imports (``app.x`` inside ``backend/``) resolve to project modules.
  2. Newly added symbols no longer earn the signature-change bonus (impact +7, risk +12);
     modified and deleted symbols keep it.
All other weights and thresholds are unchanged and pinned here.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest

from app.db.models import ImpactLevel
from app.services.ast_change_service import detect_python_ast_changes
from app.services.evidence_service import EvidenceStrength, FindingEvidenceAssessment
from app.services.graph_service import build_repository_graph
from app.services.impact_service import analyze_change_impact
from app.services.risk_service import DEFAULT_RISK_WEIGHTS, analyze_finding_risk


def _strong_evidence() -> FindingEvidenceAssessment:
    return FindingEvidenceAssessment(
        finding_id=None,
        strength=EvidenceStrength.STRONG,
        confidence_score=100.0,
        total_records=1,
        unique_records=1,
        duplicate_records=0,
        issues=[],
        summary="",
        assessed_at=datetime.now(timezone.utc),
    )


def _import_edges(graph, source_module: str) -> dict[str, str]:
    return {
        target: data.get("resolution_status")
        for src, target, data in graph.out_edges(f"module:{source_module}", data=True)
        if data.get("relationship_type") == "IMPORTS"
    }


def _finding(impact_score: float, change_type: str, signature_changed: bool) -> dict[str, Any]:
    """Shape of an Analysis #2 helper -> test finding (CALLS, direct, resolved)."""
    return {
        "id": 1,
        "impact_type": "direct",
        "impact_score": impact_score,
        "affected_component": "backend.tests.test_shallow_clone_history.test_x",
        "affected_file_path": "backend/tests/test_shallow_clone_history.py",
        "metadata": {"resolution_status": "resolved", "in_cycle": False},
        "impact_path": {
            "relationship_types": ["CALLS"],
            "changed_symbol": {"change_type": change_type, "signature_changed": signature_changed},
        },
    }


# --------------------------------------------------------------------------- formula unchanged


def test_unrelated_risk_weights_are_unchanged() -> None:
    assert DEFAULT_RISK_WEIGHTS == {
        "impact_score_weight": 0.55,
        "direct_dependency_bonus": 12.0,
        "indirect_dependency_bonus": 6.0,
        "signature_change_bonus": 12.0,
        "circular_dependency_bonus": 10.0,
        "unresolved_exposure_bonus": 5.0,
        "multi_dependent_step": 2.5,
        "max_multi_dependent_bonus": 8.0,
        "evidence_confidence_weight": 0.10,
    }


def test_modified_symbol_with_signature_change_keeps_both_bonuses() -> None:
    """risk = 92 * 0.55 + direct 12 + signature 12 + dependents min(8, 10*2.5) + 100 * 0.10 = 92.6"""
    risk = analyze_finding_risk(_finding(92.0, "modified", True), _strong_evidence(), dependent_count=11)
    assert risk.risk_score == 92.6
    assert risk.risk_level == ImpactLevel.CRITICAL
    weights = {f.factor_type: f.weight for f in risk.risk_factors}
    assert weights == {"direct_dependency": 12.0, "signature_change": 12.0, "multiple_dependents": 8.0}


def test_deleted_symbol_keeps_signature_bonus() -> None:
    risk = analyze_finding_risk(_finding(92.0, "deleted", True), _strong_evidence(), dependent_count=11)
    assert "signature_change" in {f.factor_type for f in risk.risk_factors}
    assert risk.risk_score == 92.6


def test_full_evidence_confidence_raises_risk_by_ten_points() -> None:
    """Characterizes unchanged behaviour: confidence is ADDED to risk (+0.10 per point)."""
    base = {
        "impact_type": "direct",
        "impact_score": 80.0,
        "metadata": {"resolution_status": "resolved"},
        "impact_path": {"relationship_types": ["CALLS"], "changed_symbol": {}},
    }
    strong = analyze_finding_risk(base, _strong_evidence())
    moderate_ev = _strong_evidence()
    moderate_ev.confidence_score = 60.0
    moderate = analyze_finding_risk(base, moderate_ev)
    assert round(strong.risk_score - moderate.risk_score, 2) == 4.0


# --------------------------------------------------------------------------- fix 2: added symbols


def test_added_symbol_gets_no_risk_signature_bonus_even_on_stale_persisted_findings() -> None:
    """A finding persisted before the fix still carries signature_changed=True and impact 92.

    Risk alone drops the +12: 92 * 0.55 + 12 + 8 + 10 = 80.6 (still CRITICAL until impact is
    recalculated, because that impact score still contains the old +7).
    """
    stale = analyze_finding_risk(_finding(92.0, "added", True), _strong_evidence(), dependent_count=11)
    assert "signature_change" not in {f.factor_type for f in stale.risk_factors}
    assert stale.risk_score == 80.6
    assert stale.risk_level == ImpactLevel.CRITICAL


def test_analysis2_top_finding_after_full_recalculation() -> None:
    """After impact is recalculated the +7 also disappears: impact 92 -> 85.

    risk = 85 * 0.55 + 12 + 8 + 10 = 76.75 -> HIGH (previously 92.6 CRITICAL).
    """
    fresh = analyze_finding_risk(_finding(85.0, "added", False), _strong_evidence(), dependent_count=11)
    assert fresh.risk_score == 76.75
    assert fresh.risk_level == ImpactLevel.HIGH


def _impact_for(symbol_change_type: str, signature_changed: bool) -> tuple[float, dict[str, Any]]:
    built = build_repository_graph(
        {
            "pkg/__init__.py": "",
            "pkg/a.py": "def helper(x):\n    return x\n\ndef caller():\n    return helper(1)\n",
        }
    )
    changed = [
        {
            "file_path": "pkg/a.py",
            "change_type": "modified",
            "symbols": [
                {
                    "symbol_name": "helper",
                    "qualified_name": "helper",
                    "symbol_type": "function",
                    "symbol_change_type": symbol_change_type,
                    "signature_changed": signature_changed,
                }
            ],
        }
    ]
    findings, _stats, _warnings = analyze_change_impact(built.graph, changed)
    caller = next(f for f in findings if f.affected_node_id == "function:pkg.a.caller")
    return caller.impact_score, caller.impact_path


@pytest.mark.parametrize(
    ("symbol_change_type", "signature_changed", "expected_bonus", "expected_flag"),
    [
        ("added", True, 0.0, False),  # new symbol: no previous contract
        ("modified", True, 7.0, True),  # genuine signature change keeps the bonus
        ("modified", False, 0.0, False),  # body-only change never had it
        ("deleted", True, 7.0, True),  # deletion breaks callers: treatment unchanged
    ],
)
def test_impact_signature_bonus_by_symbol_change_type(
    symbol_change_type: str, signature_changed: bool, expected_bonus: float, expected_flag: bool
) -> None:
    score, path = _impact_for(symbol_change_type, signature_changed)
    baseline, _ = _impact_for("modified", False)
    assert round(score - baseline, 2) == expected_bonus
    assert path["changed_symbol"]["signature_changed"] is expected_flag
    assert path["changed_symbol"]["change_type"] == symbol_change_type


def test_ast_flag_for_added_symbols_is_left_unchanged_for_other_consumers() -> None:
    """The AST layer still reports a new signature for added symbols; change-understanding and
    coverage-gap prioritisation read it. Only scoring ignores it for added symbols."""
    result = detect_python_ast_changes(None, "def helper(a, b):\n    return a + b\n")
    added = [c for c in result.symbol_changes if c.change_type == "added"]
    assert added and all(c.signature_changed for c in added)


# --------------------------------------------------------------------------- fix 1: imports


def test_imports_resolve_when_package_root_is_repository_root() -> None:
    built = build_repository_graph(
        {
            "app/__init__.py": "",
            "app/svc.py": "def f(x):\n    return x\n",
            "tests/test_svc.py": "from app.svc import f\n\ndef test_f():\n    assert f(1) == 1\n",
        }
    )
    assert _import_edges(built.graph, "tests.test_svc").get("module:app.svc") == "resolved"


def test_imports_resolve_when_package_root_is_a_subfolder() -> None:
    """Analysis #2 layout: modules named backend.app.*, code imports app.*."""
    built = build_repository_graph(
        {
            "backend/app/__init__.py": "",
            "backend/app/svc.py": "def f(x):\n    return x\n",
            "backend/tests/test_svc.py": "from app.svc import f\n\ndef test_f():\n    assert f(1) == 1\n",
        }
    )
    assert _import_edges(built.graph, "backend.tests.test_svc").get("module:backend.app.svc") == "resolved"
