"""Unit tests for SQLAlchemy 2.0 ORM models and relationships."""

from collections.abc import Generator
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db import (
    Analysis,
    AnalysisReport,
    AnalysisStatus,
    Base,
    ChangedFile,
    ChangedSymbol,
    EvidenceRecord,
    FileChangeType,
    GraphEdge,
    GraphNode,
    ImpactFinding,
    ImpactLevel,
    Repository,
    RepositorySourceType,
    TestExecution,
    TestResult,
    TestSuggestion,
)


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    """Create an isolated in-memory SQLite database for each test."""
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_all_tables_registered() -> None:
    expected_tables = {
        "repositories",
        "analyses",
        "changed_files",
        "changed_symbols",
        "graph_nodes",
        "graph_edges",
        "evidence_records",
        "impact_findings",
        "test_suggestions",
        "test_executions",
        "test_results",
        "analysis_reports",
    }
    assert expected_tables.issubset(set(Base.metadata.tables.keys()))


def test_repository_analysis_full_graph_and_cascade(db_session: Session) -> None:
    now = datetime.now(timezone.utc)

    repo = Repository(
        name="changeecho-sample",
        source_type=RepositorySourceType.GITHUB,
        repository_url="https://github.com/example/changeecho-sample",
        default_branch="main",
    )
    db_session.add(repo)
    db_session.flush()

    analysis_1 = Analysis(
        repository_id=repo.id,
        status=AnalysisStatus.COMPLETED,
        base_commit="abc1234",
        target_commit="def5678",
        started_at=now,
        completed_at=now,
    )
    analysis_2 = Analysis(
        repository_id=repo.id,
        status=AnalysisStatus.PENDING,
    )
    db_session.add_all([analysis_1, analysis_2])
    db_session.flush()

    assert len(repo.analyses) == 2

    changed_file = ChangedFile(
        analysis_id=analysis_1.id,
        file_path="app/services/billing.py",
        change_type=FileChangeType.MODIFIED,
        old_content="def total(a): return a",
        new_content="def total(a, tax=0.1): return a * (1 + tax)",
        language="python",
    )
    db_session.add(changed_file)
    db_session.flush()

    symbol = ChangedSymbol(
        changed_file_id=changed_file.id,
        symbol_name="total",
        symbol_type="function",
        qualified_name="app.services.billing.total",
        start_line=1,
        end_line=2,
    )
    db_session.add(symbol)

    node_src = GraphNode(
        analysis_id=analysis_1.id,
        node_type="function",
        node_identifier="app.services.billing.total",
        metadata_json={"file": "app/services/billing.py", "line": 1},
    )
    node_dst = GraphNode(
        analysis_id=analysis_1.id,
        node_type="function",
        node_identifier="app.api.checkout.create_invoice",
        metadata_json={"file": "app/api/checkout.py", "line": 14},
    )
    db_session.add_all([node_src, node_dst])
    db_session.flush()

    edge = GraphEdge(
        analysis_id=analysis_1.id,
        source_node_id=node_dst.id,
        target_node_id=node_src.id,
        relationship_type="calls",
    )
    db_session.add(edge)

    evidence = EvidenceRecord(
        analysis_id=analysis_1.id,
        source_type="ast_call_graph",
        source_reference="app/api/checkout.py:14",
        content="create_invoice calls billing.total with 1 positional argument.",
        confidence=0.95,
    )
    finding = ImpactFinding(
        analysis_id=analysis_1.id,
        affected_component="app.api.checkout.create_invoice",
        impact_level=ImpactLevel.HIGH,
        explanation="Signature change in billing.total may alter invoice totals.",
        confidence=0.9,
        evidence_reference="app/api/checkout.py:14",
    )
    suggestion = TestSuggestion(
        analysis_id=analysis_1.id,
        test_name="test_create_invoice_with_tax",
        test_type="regression",
        description="Verify invoice total includes default tax.",
        priority="high",
        status="generated",
        generated_test_code="def test_create_invoice_with_tax(): assert True",
    )
    execution = TestExecution(
        analysis_id=analysis_1.id,
        execution_status="completed",
        started_at=now,
        completed_at=now,
    )
    db_session.add_all([evidence, finding, suggestion, execution])
    db_session.flush()

    result = TestResult(
        execution_id=execution.id,
        test_name="test_create_invoice_with_tax",
        status="passed",
        output="1 passed in 0.02s",
        error_message=None,
        duration=0.02,
    )
    report = AnalysisReport(
        analysis_id=analysis_1.id,
        summary="1 high-impact component identified; 1 regression test passed.",
        risk_score=0.75,
        report_json={"affected_count": 1, "tests_passed": 1},
    )
    db_session.add_all([result, report])
    db_session.commit()

    db_session.refresh(analysis_1)
    assert len(analysis_1.changed_files) == 1
    assert len(analysis_1.changed_files[0].changed_symbols) == 1
    assert len(analysis_1.graph_nodes) == 2
    assert len(analysis_1.graph_edges) == 1
    assert analysis_1.graph_edges[0].source_node.node_identifier == "app.api.checkout.create_invoice"
    assert analysis_1.graph_edges[0].target_node.node_identifier == "app.services.billing.total"
    assert len(analysis_1.evidence_records) == 1
    assert len(analysis_1.impact_findings) == 1
    assert len(analysis_1.test_suggestions) == 1
    assert len(analysis_1.test_executions) == 1
    assert len(analysis_1.test_executions[0].results) == 1
    assert len(analysis_1.reports) == 1
    assert analysis_1.reports[0].report_json["tests_passed"] == 1

    # Verify ORM cascade delete removes child records cleanly
    db_session.delete(repo)
    db_session.commit()
    assert db_session.query(Repository).count() == 0
    assert db_session.query(Analysis).count() == 0
    assert db_session.query(ChangedFile).count() == 0
    assert db_session.query(ChangedSymbol).count() == 0
    assert db_session.query(GraphNode).count() == 0
    assert db_session.query(GraphEdge).count() == 0
    assert db_session.query(TestResult).count() == 0
    assert db_session.query(AnalysisReport).count() == 0
