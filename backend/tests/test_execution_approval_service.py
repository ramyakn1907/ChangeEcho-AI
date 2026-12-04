"""Unit tests for Execution Approval Service."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Analysis, GeneratedTestCodeRecord, Repository, TestExecution
from app.db.session import Base
from app.schemas.test_execution import TestExecutionRequest
from app.services.execution_approval_service import (
    DuplicateExecutionRequestError,
    ExecutionAnalysisNotFoundError,
    ExecutionApprovalError,
    ExecutionOwnershipError,
    ExecutionValidationError,
    validate_and_approve_execution,
)


@pytest.fixture()
def db_session(tmp_path: Path) -> Session:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'approval.db'}",
        connect_args={"check_same_thread": False},
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _seed_analysis_and_code(
    db: Session,
    *,
    code_id: str = "code_1",
    source_code: str = "import pytest\n\ndef test_ok():\n    assert 1 == 1\n",
    generation_status: str = "generated",
    human_review_required: bool = False,
    language: str = "python",
    framework: str = "pytest",
) -> tuple[int, int]:
    repo = Repository(name="repo-a", source_type="zip")
    db.add(repo)
    db.flush()
    analysis = Analysis(repository_id=repo.id, status="completed")
    db.add(analysis)
    db.flush()
    rec = GeneratedTestCodeRecord(
        analysis_id=analysis.id,
        code_identifier=code_id,
        test_case_id="tc_1",
        language=language,
        framework=framework,
        file_name="test_generated.py",
        source_code=source_code,
        generation_status=generation_status,
        generation_mode="deterministic_fallback",
        human_review_required=human_review_required,
    )
    db.add(rec)
    db.commit()
    return repo.id, analysis.id


def test_valid_approval_succeeds(db_session: Session) -> None:
    _, aid = _seed_analysis_and_code(db_session)
    req = TestExecutionRequest(
        generated_code_ids=["code_1"],
        explicit_approval=True,
        approved_by="qa-lead",
        approval_notes="Reviewed and approved.",
    )
    plan = validate_and_approve_execution(db_session, aid, req)
    assert plan.analysis_id == aid
    assert plan.selected_code_ids == ["code_1"]
    assert plan.total_test_functions == 1


def test_missing_approval_and_unknown_analysis_rejected(db_session: Session) -> None:
    _, aid = _seed_analysis_and_code(db_session)
    with pytest.raises(ExecutionAnalysisNotFoundError):
        validate_and_approve_execution(
            db_session,
            999999,
            TestExecutionRequest(
                generated_code_ids=["code_1"],
                explicit_approval=True,
                approved_by="qa-lead",
            ),
        )

    with pytest.raises(ExecutionApprovalError):
        validate_and_approve_execution(
            db_session,
            aid,
            TestExecutionRequest(generated_code_ids=["code_1"], explicit_approval=False),
        )

    with pytest.raises(ExecutionApprovalError):
        validate_and_approve_execution(
            db_session,
            aid,
            TestExecutionRequest(
                generated_code_ids=["code_1"],
                explicit_approval=True,
                approved_by="   ",
            ),
        )


def test_unknown_code_id_and_cross_analysis_ownership_rejected(db_session: Session) -> None:
    _, aid1 = _seed_analysis_and_code(db_session, code_id="code_a1")
    _, aid2 = _seed_analysis_and_code(db_session, code_id="code_a2")

    with pytest.raises(ExecutionValidationError):
        validate_and_approve_execution(
            db_session,
            aid1,
            TestExecutionRequest(
                generated_code_ids=["missing_code"],
                explicit_approval=True,
                approved_by="qa",
            ),
        )

    with pytest.raises(ExecutionOwnershipError):
        validate_and_approve_execution(
            db_session,
            aid1,
            TestExecutionRequest(
                generated_code_ids=["code_a2"],
                explicit_approval=True,
                approved_by="qa",
            ),
        )
    assert aid2 != aid1


def test_unsafe_and_incomplete_template_code_rejected(db_session: Session) -> None:
    _, aid_unsafe = _seed_analysis_and_code(
        db_session,
        code_id="code_unsafe",
        source_code="import os\ndef test_bad():\n    os.system('echo 1')\n",
        generation_status="rejected_unsafe",
    )
    with pytest.raises(ExecutionValidationError):
        validate_and_approve_execution(
            db_session,
            aid_unsafe,
            TestExecutionRequest(
                generated_code_ids=["code_unsafe"],
                explicit_approval=True,
                approved_by="qa",
            ),
        )

    _, aid_tpl = _seed_analysis_and_code(
        db_session,
        code_id="code_tpl",
        generation_status="template_incomplete",
        human_review_required=True,
    )
    with pytest.raises(ExecutionValidationError):
        validate_and_approve_execution(
            db_session,
            aid_tpl,
            TestExecutionRequest(
                generated_code_ids=["code_tpl"],
                explicit_approval=True,
                approved_by="qa",
                review_acknowledged=True,
            ),
        )


def test_human_review_required_enforced(db_session: Session) -> None:
    _, aid = _seed_analysis_and_code(
        db_session,
        code_id="code_rev",
        generation_status="needs_review",
        human_review_required=True,
    )
    with pytest.raises(ExecutionApprovalError):
        validate_and_approve_execution(
            db_session,
            aid,
            TestExecutionRequest(
                generated_code_ids=["code_rev"],
                explicit_approval=True,
                approved_by="qa",
                review_acknowledged=False,
            ),
        )

    plan = validate_and_approve_execution(
        db_session,
        aid,
        TestExecutionRequest(
            generated_code_ids=["code_rev"],
            explicit_approval=True,
            approved_by="qa",
            review_acknowledged=True,
        ),
    )
    assert plan.selected_code_ids == ["code_rev"]


def test_unsupported_language_framework_and_limits_and_duplicate_rejected(db_session: Session) -> None:
    with pytest.raises(ValidationError):
        TestExecutionRequest(
            generated_code_ids=["code_1"],
            explicit_approval=True,
            approved_by="qa",
            language="javascript",
        )
    with pytest.raises(ValidationError):
        TestExecutionRequest(
            generated_code_ids=["code_1"],
            explicit_approval=True,
            approved_by="qa",
            timeout_seconds=1,
        )
    with pytest.raises(ValidationError):
        TestExecutionRequest(
            generated_code_ids=["code_1"],
            explicit_approval=True,
            approved_by="qa",
            metadata={"command": "rm -rf /"},
        )

    _, aid = _seed_analysis_and_code(
        db_session,
        code_id="code_multi",
        source_code="def test_a():\n    assert True\ndef test_b():\n    assert True\n",
    )
    with pytest.raises(ExecutionValidationError):
        validate_and_approve_execution(
            db_session,
            aid,
            TestExecutionRequest(
                generated_code_ids=["code_multi"],
                explicit_approval=True,
                approved_by="qa",
                max_test_count=1,
            ),
        )

    # Duplicate active request
    db_session.add(
        TestExecution(
            analysis_id=aid,
            execution_status="queued",
            selected_code_ids_json=["code_multi"],
        )
    )
    db_session.commit()
    with pytest.raises(DuplicateExecutionRequestError):
        validate_and_approve_execution(
            db_session,
            aid,
            TestExecutionRequest(
                generated_code_ids=["code_multi"],
                explicit_approval=True,
                approved_by="qa",
            ),
        )
