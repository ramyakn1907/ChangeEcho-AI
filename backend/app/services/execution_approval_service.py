"""Approval and safety validation service for controlled test execution requests."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Analysis, GeneratedTestCodeRecord, TestExecution
from app.schemas.test_code_generation import TestCodeStatus, TestFramework, TestLanguage
from app.schemas.test_execution import TestExecutionRequest, TestExecutionStatus
from app.services.test_code_generation_service import validate_python_test_code

_SUPPORTED_PAIRS = frozenset({(TestLanguage.PYTHON.value, TestFramework.PYTEST.value)})
_ACTIVE_STATUSES = frozenset(
    {
        TestExecutionStatus.PENDING.value,
        TestExecutionStatus.APPROVED.value,
        TestExecutionStatus.QUEUED.value,
        TestExecutionStatus.PREPARING.value,
        TestExecutionStatus.RUNNING.value,
    }
)


class ExecutionAnalysisNotFoundError(Exception):
    """Raised when the target analysis_id does not exist."""


class ExecutionApprovalError(Exception):
    """Raised when explicit human approval or review acknowledgment is missing."""


class ExecutionValidationError(Exception):
    """Raised when selected code IDs, language/framework, safety, or limits fail validation."""


class ExecutionOwnershipError(Exception):
    """Raised when selected generated code belongs to a different analysis."""


class DuplicateExecutionRequestError(Exception):
    """Raised when an identical active execution request already exists."""


@dataclass(frozen=True)
class ApprovedExecutionPlan:
    """Validated, non-executable execution plan ready for lifecycle tracking."""

    analysis_id: int
    selected_records: list[GeneratedTestCodeRecord]
    selected_code_ids: list[str]
    total_test_functions: int


def validate_and_approve_execution(
    db: Session,
    analysis_id: int,
    request: TestExecutionRequest,
) -> ApprovedExecutionPlan:
    """Strictly validate ownership, safety, explicit human approval, limits, and duplicates."""
    if db.get(Analysis, analysis_id) is None:
        raise ExecutionAnalysisNotFoundError(f"Analysis with id {analysis_id} was not found.")

    # 1. Explicit approval is mandatory; generated code existence never implies approval.
    if not request.explicit_approval or not (request.approved_by and request.approved_by.strip()):
        raise ExecutionApprovalError(
            "Explicit human approval ('explicit_approval=True' and non-empty 'approved_by') is required before queueing."
        )

    # 2. Supported language/framework combination.
    pair = (request.language.value, request.framework.value)
    if pair not in _SUPPORTED_PAIRS:
        raise ExecutionValidationError(
            f"Unsupported language/framework combination: {pair[0]}/{pair[1]}."
        )

    # 3. Enforce max_test_count on requested artifacts.
    if len(request.generated_code_ids) > request.max_test_count:
        raise ExecutionValidationError(
            f"Requested {len(request.generated_code_ids)} code artifacts exceeds max_test_count={request.max_test_count}."
        )

    # 4. Resolve persisted GeneratedTestCodeRecord entries and verify ownership.
    selected_records: list[GeneratedTestCodeRecord] = []
    total_test_functions = 0

    for code_id in request.generated_code_ids:
        owned_row = db.execute(
            select(GeneratedTestCodeRecord)
            .where(
                GeneratedTestCodeRecord.analysis_id == analysis_id,
                GeneratedTestCodeRecord.code_identifier == code_id,
            )
            .order_by(GeneratedTestCodeRecord.id.desc())
            .limit(1)
        ).scalar_one_or_none()

        if owned_row is None:
            other_row = db.execute(
                select(GeneratedTestCodeRecord)
                .where(GeneratedTestCodeRecord.code_identifier == code_id)
                .limit(1)
            ).scalar_one_or_none()
            if other_row is not None:
                raise ExecutionOwnershipError(
                    f"Generated test code '{code_id}' does not belong to analysis {analysis_id}."
                )
            raise ExecutionValidationError(
                f"Unknown generated test code ID '{code_id}' for analysis {analysis_id}."
            )

        if owned_row.language != request.language.value or owned_row.framework != request.framework.value:
            raise ExecutionValidationError(
                f"Generated code '{code_id}' targets {owned_row.language}/{owned_row.framework}, "
                f"which does not match requested {request.language.value}/{request.framework.value}."
            )

        # 5. Reject unsafe, syntactically invalid, or incomplete template code (AST-only, never executed).
        if owned_row.generation_status == TestCodeStatus.REJECTED_UNSAFE.value:
            raise ExecutionValidationError(
                f"Generated test code '{code_id}' is marked rejected_unsafe and cannot be queued."
            )
        if owned_row.generation_status == TestCodeStatus.TEMPLATE_INCOMPLETE.value:
            raise ExecutionValidationError(
                f"Generated test code '{code_id}' is an incomplete template requiring completion before execution."
            )

        validation, fn_names, _, _ = validate_python_test_code(owned_row.source_code)
        if not validation.syntax_valid or not validation.static_safe:
            raise ExecutionValidationError(
                f"Generated test code '{code_id}' failed static AST syntax/safety validation."
            )
        if not fn_names:
            raise ExecutionValidationError(
                f"Generated test code '{code_id}' defines no pytest test_* functions."
            )

        # 6. Human review acknowledgment for code flagged as requiring review.
        if (
            owned_row.human_review_required
            or owned_row.generation_status == TestCodeStatus.NEEDS_REVIEW.value
        ) and not request.review_acknowledged:
            raise ExecutionApprovalError(
                f"Generated test code '{code_id}' requires human review; set 'review_acknowledged=True' after reviewing."
            )

        total_test_functions += len(fn_names)
        selected_records.append(owned_row)

    if total_test_functions > request.max_test_count:
        raise ExecutionValidationError(
            f"Total test functions ({total_test_functions}) exceeds max_test_count={request.max_test_count}."
        )

    # 7. Prevent duplicate active execution requests for same analysis and selected code set.
    normalized_selection = sorted(request.generated_code_ids)
    active_rows = db.execute(
        select(TestExecution).where(
            TestExecution.analysis_id == analysis_id,
            TestExecution.execution_status.in_(tuple(_ACTIVE_STATUSES)),
        )
    ).scalars().all()

    for existing in active_rows:
        existing_ids = sorted(existing.selected_code_ids_json or [])
        if existing_ids == normalized_selection:
            raise DuplicateExecutionRequestError(
                f"An active execution request (id={existing.id}, status={existing.execution_status}) "
                f"already exists for analysis {analysis_id} with the same selected test code."
            )

    return ApprovedExecutionPlan(
        analysis_id=analysis_id,
        selected_records=selected_records,
        selected_code_ids=list(request.generated_code_ids),
        total_test_functions=total_test_functions,
    )
