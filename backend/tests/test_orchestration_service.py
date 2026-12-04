"""Unit tests for the Analysis Orchestration Engine service."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import (
    Analysis,
    AnalysisReport,
    AnalysisStatus,
    Repository,
    RepositorySourceType,
)
from app.db.session import Base
from app.services import orchestration_service
from app.services.orchestration_service import (
    PIPELINE_STAGES,
    StageStatus,
    create_initial_pipeline_state,
    execute_analysis_pipeline,
)


@pytest.fixture()
def db_engine_and_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    try:
        yield engine, TestingSession
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _seed_zip_repos_and_analysis(TestingSession: sessionmaker[Session]) -> int:
    with TestingSession() as db:
        r1 = Repository(
            name="orch-v1",
            source_type=RepositorySourceType.ZIP,
            ingestion_metadata={
                "snapshot_files": {
                    "pay.py": "def charge(x: int) -> int:\n    return x\n",
                    "order.py": "from pay import charge\n\ndef place(x: int) -> int:\n    return charge(x)\n",
                }
            },
        )
        r2 = Repository(
            name="orch-v2",
            source_type=RepositorySourceType.ZIP,
            ingestion_metadata={
                "snapshot_files": {
                    "pay.py": "def charge(x: int, fee: int = 1) -> int:\n    return x + fee\n",
                    "order.py": "from pay import charge\n\ndef place(x: int) -> int:\n    return charge(x)\n",
                }
            },
        )
        db.add_all([r1, r2])
        db.flush()

        analysis = Analysis(
            repository_id=r2.id,
            status=AnalysisStatus.PENDING,
            pipeline_state_json=create_initial_pipeline_state(
                {"baseline_repository_id": r1.id, "max_depth": 4}
            ),
        )
        db.add(analysis)
        db.commit()
        return analysis.id


def test_full_pipeline_execution_order_progress_and_report(db_engine_and_session) -> None:
    engine, TestingSession = db_engine_and_session
    aid = _seed_zip_repos_and_analysis(TestingSession)

    execute_analysis_pipeline(aid, engine)

    with TestingSession() as db:
        analysis = db.get(Analysis, aid)
        assert analysis is not None
        assert analysis.status == AnalysisStatus.COMPLETED
        assert analysis.progress_percentage == 100.0
        assert analysis.completed_at is not None

        stages = analysis.pipeline_state_json["stages"]
        assert [s["stage_name"] for s in stages] == list(PIPELINE_STAGES)
        assert all(s["status"] == StageStatus.COMPLETED.value for s in stages)

        report = db.query(AnalysisReport).filter_by(analysis_id=aid).one()
        assert "report_json" in report.__dict__
        assert report.report_json["repository"]["name"] == "orch-v2"
        assert "risk_distribution" in report.report_json
        assert "pipeline_execution_summary" in report.report_json


@pytest.mark.parametrize(
    ("failing_stage", "expected_status"),
    [
        ("diff_analysis", AnalysisStatus.FAILED),
        ("dependency_graph", AnalysisStatus.PARTIALLY_COMPLETED),
        ("impact_analysis", AnalysisStatus.PARTIALLY_COMPLETED),
        ("evidence_assessment", AnalysisStatus.PARTIALLY_COMPLETED),
        ("risk_analysis", AnalysisStatus.PARTIALLY_COMPLETED),
    ],
)
def test_stage_failures_preserve_completed_stages_and_skip_dependents(
    db_engine_and_session,
    monkeypatch: pytest.MonkeyPatch,
    failing_stage: str,
    expected_status: AnalysisStatus,
) -> None:
    engine, TestingSession = db_engine_and_session
    aid = _seed_zip_repos_and_analysis(TestingSession)

    def boom(*_args, **_kwargs):
        raise RuntimeError(f"Simulated failure in {failing_stage}")

    patched = dict(orchestration_service._STAGE_HANDLERS)
    patched[failing_stage] = boom
    monkeypatch.setattr(orchestration_service, "_STAGE_HANDLERS", patched)

    execute_analysis_pipeline(aid, engine)

    with TestingSession() as db:
        analysis = db.get(Analysis, aid)
        assert analysis is not None
        assert analysis.status == expected_status
        assert 0.0 < analysis.progress_percentage < 100.0

        stages = {s["stage_name"]: s for s in analysis.pipeline_state_json["stages"]}
        assert stages[failing_stage]["status"] == StageStatus.FAILED.value
        assert "Simulated failure" in (stages[failing_stage]["error"] or "")

        fail_idx = PIPELINE_STAGES.index(failing_stage)
        for sname in PIPELINE_STAGES[:fail_idx]:
            assert stages[sname]["status"] == StageStatus.COMPLETED.value
        for sname in PIPELINE_STAGES[fail_idx + 1 :]:
            assert stages[sname]["status"] == StageStatus.SKIPPED.value


def test_retry_resumes_without_rerunning_completed_stages(
    db_engine_and_session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, TestingSession = db_engine_and_session
    aid = _seed_zip_repos_and_analysis(TestingSession)

    call_counts: dict[str, int] = {s: 0 for s in PIPELINE_STAGES}
    original_handlers = dict(orchestration_service._STAGE_HANDLERS)

    def make_wrapper(name: str, should_fail: bool = False):
        def _wrapped(db, analysis, params):
            call_counts[name] += 1
            if should_fail:
                raise RuntimeError("Transient graph failure")
            return original_handlers[name](db, analysis, params)

        return _wrapped

    first_run = {
        name: make_wrapper(name, should_fail=(name == "dependency_graph"))
        for name in PIPELINE_STAGES
    }
    monkeypatch.setattr(orchestration_service, "_STAGE_HANDLERS", first_run)
    execute_analysis_pipeline(aid, engine)

    assert call_counts["validate_readiness"] == 1
    assert call_counts["diff_analysis"] == 1
    assert call_counts["dependency_graph"] == 1
    assert call_counts["impact_analysis"] == 0

    # Prepare retry state like the retry endpoint
    with TestingSession() as db:
        analysis = db.get(Analysis, aid)
        assert analysis is not None
        state = dict(analysis.pipeline_state_json)
        for s in state["stages"]:
            if s["status"] != StageStatus.COMPLETED.value:
                s["status"] = StageStatus.PENDING.value
                s["error"] = None
        analysis.pipeline_state_json = state
        analysis.status = AnalysisStatus.PENDING
        analysis.retry_count += 1
        db.commit()

    second_run = {name: make_wrapper(name, should_fail=False) for name in PIPELINE_STAGES}
    monkeypatch.setattr(orchestration_service, "_STAGE_HANDLERS", second_run)
    execute_analysis_pipeline(aid, engine)

    # Already completed stages must NOT be re-executed
    assert call_counts["validate_readiness"] == 1
    assert call_counts["diff_analysis"] == 1
    assert call_counts["dependency_graph"] == 2
    assert call_counts["impact_analysis"] == 1
    assert call_counts["generate_report"] == 1

    with TestingSession() as db:
        analysis = db.get(Analysis, aid)
        assert analysis is not None
        assert analysis.status == AnalysisStatus.COMPLETED
        assert analysis.progress_percentage == 100.0
