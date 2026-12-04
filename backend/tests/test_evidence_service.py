"""Unit tests for the Evidence Quality Assessment Engine."""

from app.services.evidence_service import (
    EvidenceStrength,
    assess_evidence_quality,
)


def _sample_finding() -> dict:
    return {
        "id": 1,
        "origin_node_id": "function:pay.charge",
        "affected_node_id": "function:order.place",
        "affected_component": "order.place",
        "evidence_reference": "pay.py:charge",
    }


def _complete_record(rec_id: int = 10) -> dict:
    return {
        "id": rec_id,
        "source_type": "dependency_path",
        "source_reference": "pay.py:charge",
        "content": "Path (function:pay.charge -> function:order.place) via [CALLS]",
        "confidence": 1.0,
        "metadata": {
            "changed_file_path": "pay.py",
            "changed_symbol": "charge",
            "changed_line_range": "1-5",
            "impact_path": ["function:pay.charge", "function:order.place"],
            "relationship_types": ["CALLS"],
            "resolution_status": "resolved",
        },
    }


def test_complete_strong_evidence_and_determinism() -> None:
    finding = _sample_finding()
    rec = _complete_record()

    a1 = assess_evidence_quality(
        finding,
        [rec],
        known_files={"pay.py"},
        known_nodes={"function:pay.charge", "function:order.place"},
    )
    a2 = assess_evidence_quality(
        finding,
        [rec],
        known_files={"pay.py"},
        known_nodes={"function:pay.charge", "function:order.place"},
    )
    assert a1.strength == EvidenceStrength.STRONG
    assert a1.confidence_score == 100.0
    assert a1.confidence_score == a2.confidence_score
    assert a1.issues == []


def test_missing_evidence_classified_insufficient() -> None:
    a = assess_evidence_quality(_sample_finding(), [])
    assert a.strength == EvidenceStrength.INSUFFICIENT
    assert a.confidence_score == 0.0
    assert any(i.issue_type == "missing_evidence" for i in a.issues)


def test_invalid_line_range_unresolved_and_incomplete_path() -> None:
    rec = {
        "id": 2,
        "source_type": "dependency_path",
        "source_reference": "pay.py:charge",
        "content": "Partial",
        "metadata": {
            "changed_file_path": "missing.py",
            "changed_symbol": "",
            "changed_line_range": "20-5",
            "impact_path": ["function:pay.charge"],
            "relationship_types": [],
            "resolution_status": "unresolved",
        },
    }
    a = assess_evidence_quality(
        _sample_finding(),
        [rec],
        known_files={"pay.py"},
        known_nodes={"function:pay.charge"},
    )
    assert a.strength in {EvidenceStrength.WEAK, EvidenceStrength.INSUFFICIENT}
    assert 0.0 <= a.confidence_score <= 100.0
    issue_types = {i.issue_type for i in a.issues}
    assert {
        "missing_changed_symbol",
        "missing_source_file",
        "invalid_line_range",
        "incomplete_dependency_path",
        "unresolved_relationship",
    }.issubset(issue_types)


def test_duplicate_evidence_not_counted_as_independent_support() -> None:
    rec1 = _complete_record(1)
    rec2 = _complete_record(2)
    a = assess_evidence_quality(_sample_finding(), [rec1, rec2])
    assert a.total_records == 2
    assert a.unique_records == 1
    assert a.duplicate_records == 1


def test_conflicting_evidence_detection() -> None:
    rec1 = _complete_record(1)
    rec2 = _complete_record(2)
    rec2["metadata"]["resolution_status"] = "unresolved"
    rec2["metadata"]["relationship_types"] = ["REFERENCES"]

    a = assess_evidence_quality(_sample_finding(), [rec1, rec2])
    assert a.strength == EvidenceStrength.CONFLICTING
    issue_types = {i.issue_type for i in a.issues}
    assert "conflicting_resolution_status" in issue_types
    assert "conflicting_relationship_types" in issue_types
