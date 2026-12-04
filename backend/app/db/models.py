"""SQLAlchemy 2.0 ORM models for ChangeEcho AI."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import JSON, Boolean, DateTime, Enum, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class RepositorySourceType(str, enum.Enum):
    """Supported repository ingestion sources."""

    GITHUB = "github"
    ZIP = "zip"


class IngestionStatus(str, enum.Enum):
    """Lifecycle states for repository ingestion."""

    PENDING = "pending"
    CLONING = "cloning"
    COMPLETED = "completed"
    FAILED = "failed"


class AnalysisStatus(str, enum.Enum):
    """Lifecycle states for an analysis run."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"


class FileChangeType(str, enum.Enum):
    """Git/diff file change classifications."""

    ADDED = "added"
    MODIFIED = "modified"
    DELETED = "deleted"
    RENAMED = "renamed"
    UNCHANGED = "unchanged"


class ImpactLevel(str, enum.Enum):
    """Severity levels for impact findings."""

    INFORMATIONAL = "informational"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class TimestampMixin:
    """Reusable created_at and updated_at columns."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class Repository(TimestampMixin, Base):
    """Tracked software repository ingested via GitHub or ZIP."""

    __tablename__ = "repositories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[RepositorySourceType] = mapped_column(
        Enum(RepositorySourceType, native_enum=False, length=32),
        nullable=False,
    )
    repository_url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    default_branch: Mapped[str] = mapped_column(String(255), nullable=False, default="main")
    ingestion_status: Mapped[IngestionStatus] = mapped_column(
        Enum(IngestionStatus, native_enum=False, length=32),
        nullable=False,
        default=IngestionStatus.PENDING,
    )
    last_ingested_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    ingestion_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ingestion_metadata: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)

    analyses: Mapped[list["Analysis"]] = relationship(
        back_populates="repository",
        cascade="all, delete-orphan",
    )


class Analysis(TimestampMixin, Base):
    """Single change-impact analysis run against a repository."""

    __tablename__ = "analyses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    repository_id: Mapped[int] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[AnalysisStatus] = mapped_column(
        Enum(AnalysisStatus, native_enum=False, length=32),
        nullable=False,
        default=AnalysisStatus.PENDING,
    )
    base_commit: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    target_commit: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    current_stage: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    progress_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pipeline_state_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    diff_metadata: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)

    repository: Mapped["Repository"] = relationship(back_populates="analyses")
    changed_files: Mapped[list["ChangedFile"]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
    )
    graph_nodes: Mapped[list["GraphNode"]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
    )
    graph_edges: Mapped[list["GraphEdge"]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
    )
    evidence_records: Mapped[list["EvidenceRecord"]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
    )
    impact_findings: Mapped[list["ImpactFinding"]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
    )
    test_suggestions: Mapped[list["TestSuggestion"]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
    )
    test_executions: Mapped[list["TestExecution"]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
    )
    reports: Mapped[list["AnalysisReport"]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
    )
    agent_executions: Mapped[list["AgentExecution"]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
    )
    generated_test_codes: Mapped[list["GeneratedTestCodeRecord"]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
    )


class ChangedFile(Base):
    """File modified, added, deleted, or renamed within an analysis."""

    __tablename__ = "changed_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    previous_file_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    change_type: Mapped[FileChangeType] = mapped_column(
        Enum(FileChangeType, native_enum=False, length=32),
        nullable=False,
    )
    old_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    new_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    language: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    added_lines: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    deleted_lines: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    diff_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    diff_metadata: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)

    analysis: Mapped["Analysis"] = relationship(back_populates="changed_files")
    changed_symbols: Mapped[list["ChangedSymbol"]] = relationship(
        back_populates="changed_file",
        cascade="all, delete-orphan",
    )


class ChangedSymbol(Base):
    """AST-extracted code symbol affected within a changed file."""

    __tablename__ = "changed_symbols"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    changed_file_id: Mapped[int] = mapped_column(
        ForeignKey("changed_files.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    symbol_name: Mapped[str] = mapped_column(String(255), nullable=False)
    symbol_type: Mapped[str] = mapped_column(String(64), nullable=False)
    qualified_name: Mapped[str] = mapped_column(String(512), nullable=False)
    symbol_change_type: Mapped[str] = mapped_column(String(32), nullable=False, default="modified")
    start_line: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    end_line: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    old_start_line: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    old_end_line: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    signature_changed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    old_signature: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    new_signature: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)

    changed_file: Mapped["ChangedFile"] = relationship(back_populates="changed_symbols")


class GraphNode(Base):
    """Node in the dependency graph for an analysis."""

    __tablename__ = "graph_nodes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    node_type: Mapped[str] = mapped_column(String(64), nullable=False)
    node_identifier: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    analysis: Mapped["Analysis"] = relationship(back_populates="graph_nodes")
    outgoing_edges: Mapped[list["GraphEdge"]] = relationship(
        foreign_keys="GraphEdge.source_node_id",
        back_populates="source_node",
        cascade="all, delete-orphan",
    )
    incoming_edges: Mapped[list["GraphEdge"]] = relationship(
        foreign_keys="GraphEdge.target_node_id",
        back_populates="target_node",
        cascade="all, delete-orphan",
    )


class GraphEdge(Base):
    """Directed dependency edge between two GraphNode records."""

    __tablename__ = "graph_edges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_node_id: Mapped[int] = mapped_column(
        ForeignKey("graph_nodes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    target_node_id: Mapped[int] = mapped_column(
        ForeignKey("graph_nodes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    relationship_type: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)

    analysis: Mapped["Analysis"] = relationship(back_populates="graph_edges")
    source_node: Mapped["GraphNode"] = relationship(
        foreign_keys=[source_node_id],
        back_populates="outgoing_edges",
    )
    target_node: Mapped["GraphNode"] = relationship(
        foreign_keys=[target_node_id],
        back_populates="incoming_edges",
    )


class EvidenceRecord(Base):
    """Supporting evidence collected during change impact analysis."""

    __tablename__ = "evidence_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    finding_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("impact_findings.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(512), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    quality_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    assessed_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    analysis: Mapped["Analysis"] = relationship(back_populates="evidence_records")
    finding: Mapped[Optional["ImpactFinding"]] = relationship(back_populates="evidence_records")


class ImpactFinding(Base):
    """Assessed impact on a component identified by graph and diff analysis."""

    __tablename__ = "impact_findings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    affected_component: Mapped[str] = mapped_column(String(512), nullable=False)
    impact_level: Mapped[ImpactLevel] = mapped_column(
        Enum(ImpactLevel, native_enum=False, length=32),
        nullable=False,
    )
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    evidence_reference: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    origin_node_id: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    affected_node_id: Mapped[Optional[str]] = mapped_column(String(512), nullable=True, index=True)
    affected_file_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    affected_symbol: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    impact_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    impact_type: Mapped[str] = mapped_column(String(32), nullable=False, default="direct")
    dependency_distance: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    impact_path_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    evidence_strength: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    evidence_confidence_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    evidence_assessment_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    risk_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    risk_level: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    risk_assessment_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    analysis: Mapped["Analysis"] = relationship(back_populates="impact_findings")
    evidence_records: Mapped[list["EvidenceRecord"]] = relationship(
        back_populates="finding",
        cascade="all, delete-orphan",
    )


class TestSuggestion(TimestampMixin, Base):
    """Recommended or AI-generated regression test for an analysis."""

    __tablename__ = "test_suggestions"
    __test__ = False

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    test_name: Mapped[str] = mapped_column(String(255), nullable=False)
    test_type: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(32), nullable=False, default="medium")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="suggested")
    generated_test_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    case_identifier: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    source_agent: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)

    analysis: Mapped["Analysis"] = relationship(back_populates="test_suggestions")


class TestExecution(Base):
    """Sandbox test execution run associated with an analysis."""

    __tablename__ = "test_executions"
    __test__ = False

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    execution_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    current_stage: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    progress_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pipeline_state_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    diff_metadata: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    selected_code_ids_json: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    language: Mapped[str] = mapped_column(String(32), nullable=False, default="python")
    framework: Mapped[str] = mapped_column(String(32), nullable=False, default="pytest")
    explicit_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approved_by: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    approval_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    queued_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    max_test_count: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    execution_summary_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    error_details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    logs_json: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    execution_metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    container_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    exit_code: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    stdout: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    stderr: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    output_truncated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    timed_out: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    parent_execution_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("test_executions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    retry_attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    retry_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    analysis: Mapped["Analysis"] = relationship(back_populates="test_executions")
    results: Mapped[list["TestResult"]] = relationship(
        back_populates="execution",
        cascade="all, delete-orphan",
    )


class TestResult(Base):
    """Individual test case outcome within a TestExecution."""

    __tablename__ = "test_results"
    __test__ = False

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    execution_id: Mapped[int] = mapped_column(
        ForeignKey("test_executions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    test_name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    output: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sanitized_traceback: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    code_identifier: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    duration: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    execution: Mapped["TestExecution"] = relationship(back_populates="results")


class AnalysisReport(Base):
    """Evidence-backed summary report generated for an analysis."""

    __tablename__ = "analysis_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    execution_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("test_executions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    agent_execution_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("agent_executions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    report_type: Mapped[str] = mapped_column(String(32), nullable=False, default="analysis")
    analysis_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="deterministic_fallback")
    human_review_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    risk_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    analysis: Mapped["Analysis"] = relationship(back_populates="reports")


class AgentExecution(Base):
    """Persisted execution record for an AI agent run against an analysis."""

    __tablename__ = "agent_executions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    agent_version: Mapped[str] = mapped_column(String(64), nullable=False)
    execution_status: Mapped[str] = mapped_column(String(32), nullable=False)
    input_metadata: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    structured_output: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    warnings: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    errors: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    model_used: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    token_usage: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    execution_duration: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    analysis: Mapped["Analysis"] = relationship(back_populates="agent_executions")


class GeneratedTestCodeRecord(Base):
    """Persisted generated test source code artifact (stored as untrusted text, never executed)."""

    __tablename__ = "generated_test_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_execution_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("agent_executions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    code_identifier: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    test_case_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    recommendation_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    language: Mapped[str] = mapped_column(String(32), nullable=False, default="python")
    framework: Mapped[str] = mapped_column(String(32), nullable=False, default="pytest")
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_code: Mapped[str] = mapped_column(Text, nullable=False)
    validation_report: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    generation_status: Mapped[str] = mapped_column(String(32), nullable=False)
    generation_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    human_review_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    analysis: Mapped["Analysis"] = relationship(back_populates="generated_test_codes")


class ExecutionOrchestration(Base):
    """Persisted test execution orchestration run derived from an approved RegressionPlan."""

    __tablename__ = "execution_orchestrations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    regression_plan_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_reports.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    execution_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="sequential")
    orchestration_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    concurrency_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    batch_size: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    total_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    approved_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    blocked_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    passed_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cancelled_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    progress_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    retry_policy: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    configuration_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    blocked_tests_json: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    error_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    batches: Mapped[list["ExecutionBatchRecord"]] = relationship(
        back_populates="orchestration",
        cascade="all, delete-orphan",
        order_by="ExecutionBatchRecord.sequence_number.asc()",
    )


class ExecutionBatchRecord(Base):
    """Single deterministic execution batch within an ExecutionOrchestration."""

    __tablename__ = "execution_batch_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    orchestration_id: Mapped[int] = mapped_column(
        ForeignKey("execution_orchestrations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    execution_ids_json: Mapped[Optional[list[int]]] = mapped_column(JSON, nullable=True)
    result_summary_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    orchestration: Mapped["ExecutionOrchestration"] = relationship(back_populates="batches")
