"""Service layer bridging AnalysisContext, AgentOrchestrator, LLMProvider, and DB persistence."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.agents.base import BaseAgent
from app.agents.change_understanding_agent import ChangeUnderstandingAgent
from app.agents.context import AnalysisContext
from app.agents.dependency_impact_agent import DependencyImpactAgent
from app.agents.execution_analytics_agent import ExecutionAnalyticsAgent
from app.agents.execution_results_agent import ExecutionResultsAgent
from app.agents.orchestrator import AgentOrchestrator
from app.agents.registry import AgentRegistry, default_agent_registry
from app.agents.risk_assessment_agent import RiskAssessmentAgent
from app.agents.test_case_generation_agent import TestCaseGenerationAgent
from app.agents.test_code_generation_agent import TestCodeGenerationAgent
from app.agents.test_discovery_agent import TestDiscoveryAgent
from app.agents.test_prioritization_agent import TestPrioritizationAgent
from app.agents.test_strategy_agent import TestStrategyAgent
from app.agents.schemas import (
    AgentExecutionConfig,
    AgentExecutionRequest,
    AgentResult,
    AgentStatus,
    AgentTaskInput,
    ExecutionPolicy,
    OrchestratedExecutionSummary,
)
from app.db.models import (
    AgentExecution,
    Analysis,
    AnalysisReport,
    ChangedFile,
    ChangedSymbol,
    EvidenceRecord,
    GeneratedTestCodeRecord,
    GraphNode,
    ImpactFinding,
    Repository,
    TestExecution,
    TestResult,
    TestSuggestion,
)
from app.services.graph_service import (
    calculate_graph_statistics,
    detect_circular_dependencies,
    serialize_graph,
)
from app.api.v1.graph import _load_nx_graph_from_db

_AGENT_RUN_LOCK = threading.Lock()
_ACTIVE_AGENT_ANALYSES: set[int] = set()


class AnalysisNotFoundForAgentError(Exception):
    """Raised when the target analysis_id does not exist."""


class ConcurrentAgentExecutionError(Exception):
    """Raised when agents are already executing for the same analysis_id."""


class ContextDiagnosticAgent(BaseAgent):
    """Built-in lightweight diagnostic agent verifying LLMProvider and AnalysisContext wiring."""

    agent_name = "context_diagnostic"
    agent_description = "Diagnostic foundation agent that summarizes AnalysisContext via the configured LLMProvider."
    agent_version = "0.1.0"
    supported_task_types = ("diagnostic_summary",)

    async def execute(
        self,
        context: AnalysisContext,
        task_input: AgentTaskInput,
        config: AgentExecutionConfig | None = None,
    ) -> AgentResult:
        timeout = config.timeout_seconds if config else 30.0
        prompt = (
            f"Analysis {context.analysis_id}: {len(context.changed_files)} changed files, "
            f"{len(context.impact_findings)} impact findings."
        )
        llm_resp = await self.invoke_llm(
            prompt=prompt,
            system_prompt="Provide a concise diagnostic summary.",
            timeout_seconds=timeout,
        )
        return AgentResult(
            agent_name=self.agent_name,
            agent_version=self.agent_version,
            status=AgentStatus.SUCCESS,
            summary=llm_resp.content,
            structured_output={
                "changed_files_count": len(context.changed_files),
                "impact_findings_count": len(context.impact_findings),
                "provider": llm_resp.provider,
            },
            evidence_references=[
                str(f.get("evidence_reference"))
                for f in context.impact_findings
                if f.get("evidence_reference")
            ],
            confidence_score=100.0,
            model_used=llm_resp.model,
        )


def register_builtin_agents(registry: AgentRegistry = default_agent_registry) -> None:
    """Register built-in foundation and specialized agents idempotently."""
    for agent_cls in (
        ContextDiagnosticAgent,
        ChangeUnderstandingAgent,
        DependencyImpactAgent,
        RiskAssessmentAgent,
        TestStrategyAgent,
        TestCaseGenerationAgent,
        TestCodeGenerationAgent,
        ExecutionResultsAgent,
        TestDiscoveryAgent,
        TestPrioritizationAgent,
        ExecutionAnalyticsAgent,
    ):
        try:
            registry.get(agent_cls.agent_name)
        except Exception:
            registry.register(agent_cls())


register_builtin_agents()


def build_analysis_context(db: Session, analysis_id: int) -> AnalysisContext:
    """Construct a session-free, JSON-serializable AnalysisContext from persisted analysis data."""
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise AnalysisNotFoundForAgentError(f"Analysis with id {analysis_id} was not found.")

    repository = db.get(Repository, analysis.repository_id)
    repo_meta = {
        "id": repository.id if repository else analysis.repository_id,
        "name": repository.name if repository else "unknown",
        "source_type": repository.source_type.value if repository else "unknown",
        "default_branch": repository.default_branch if repository else "main",
    }

    changed_files_rows = list(
        db.execute(select(ChangedFile).where(ChangedFile.analysis_id == analysis.id)).scalars().all()
    )
    changed_files: list[dict[str, Any]] = []
    changed_symbols: list[dict[str, Any]] = []

    for cf in changed_files_rows:
        changed_files.append(
            {
                "id": cf.id,
                "file_path": cf.file_path,
                "previous_file_path": cf.previous_file_path,
                "change_type": cf.change_type.value,
                "language": cf.language,
                "added_lines": cf.added_lines,
                "deleted_lines": cf.deleted_lines,
                "diff_excerpt": (cf.diff_summary or "")[:2000],
            }
        )
        syms = list(
            db.execute(select(ChangedSymbol).where(ChangedSymbol.changed_file_id == cf.id))
            .scalars()
            .all()
        )
        for s in syms:
            changed_symbols.append(
                {
                    "id": s.id,
                    "file_path": cf.file_path,
                    "symbol_name": s.symbol_name,
                    "qualified_name": s.qualified_name,
                    "symbol_type": s.symbol_type,
                    "symbol_change_type": s.symbol_change_type,
                    "signature_changed": s.signature_changed,
                    "old_signature": s.old_signature,
                    "new_signature": s.new_signature,
                    "old_start_line": s.old_start_line,
                    "old_end_line": s.old_end_line,
                    "start_line": s.start_line,
                    "end_line": s.end_line,
                }
            )

    graph_summary: dict[str, Any] = {}
    graph_nodes_serialized: list[dict[str, Any]] = []
    graph_edges_serialized: list[dict[str, Any]] = []
    has_graph = (
        db.execute(select(GraphNode.id).where(GraphNode.analysis_id == analysis.id).limit(1))
        .scalar_one_or_none()
        is not None
    )
    if has_graph:
        graph, _ = _load_nx_graph_from_db(db, analysis)
        serialized = serialize_graph(graph)
        graph_summary = serialized["statistics"]
        graph_nodes_serialized = serialized["nodes"]
        graph_edges_serialized = serialized["edges"]

    findings_rows = list(
        db.execute(select(ImpactFinding).where(ImpactFinding.analysis_id == analysis.id))
        .scalars()
        .all()
    )
    impact_findings: list[dict[str, Any]] = []
    risk_findings: list[dict[str, Any]] = []
    for f in findings_rows:
        impact_findings.append(
            {
                "id": f.id,
                "origin_node_id": f.origin_node_id,
                "affected_node_id": f.affected_node_id,
                "affected_component": f.affected_component,
                "affected_file_path": f.affected_file_path,
                "impact_score": f.impact_score,
                "impact_level": f.impact_level.value,
                "impact_type": f.impact_type,
                "dependency_distance": f.dependency_distance,
                "evidence_reference": f.evidence_reference,
                "evidence_confidence_score": f.evidence_confidence_score,
                "impact_path": f.impact_path_json,
                "explanation": f.explanation,
            }
        )
        if f.risk_score is not None:
            ra_json = f.risk_assessment_json or {}
            risk_findings.append(
                {
                    "finding_id": f.id,
                    "affected_component": f.affected_component,
                    "affected_file_path": f.affected_file_path,
                    "risk_score": f.risk_score,
                    "risk_level": f.risk_level,
                    "evidence_confidence_score": f.evidence_confidence_score,
                    "evidence_strength": f.evidence_strength,
                    "risk_factors": ra_json.get("risk_factors", []),
                    "recommendations": ra_json.get("recommendations", []),
                    "low_confidence_warning": ra_json.get("low_confidence_warning"),
                }
            )

    evidence_rows = list(
        db.execute(select(EvidenceRecord).where(EvidenceRecord.analysis_id == analysis.id))
        .scalars()
        .all()
    )
    evidence_records = [
        {
            "id": ev.id,
            "finding_id": ev.finding_id,
            "source_type": ev.source_type,
            "source_reference": ev.source_reference,
            "confidence": ev.confidence,
            "quality_status": ev.quality_status,
            "assessed_confidence": ev.assessed_confidence,
        }
        for ev in evidence_rows
    ]

    def _latest_agent_output(agent_name: str) -> dict[str, Any] | None:
        row = db.execute(
            select(AgentExecution)
            .where(
                AgentExecution.analysis_id == analysis.id,
                AgentExecution.agent_name == agent_name,
                AgentExecution.execution_status == AgentStatus.SUCCESS.value,
            )
            .order_by(AgentExecution.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        return dict(row.structured_output) if row is not None and row.structured_output else None

    cu_out = _latest_agent_output("change_understanding")
    di_out = _latest_agent_output("dependency_impact")
    ra_out = _latest_agent_output("risk_assessment")
    ts_out = _latest_agent_output("test_strategy")
    tcg_out = _latest_agent_output("test_case_generation")
    td_out = _latest_agent_output("test_discovery")
    if td_out is None:
        td_row = db.execute(
            select(AnalysisReport)
            .where(
                AnalysisReport.analysis_id == analysis.id,
                AnalysisReport.report_type == "test_discovery",
            )
            .order_by(AnalysisReport.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if td_row is not None and td_row.report_json:
            td_out = dict(td_row.report_json)

    manual_rows = list(
        db.execute(
            select(TestSuggestion).where(
                TestSuggestion.analysis_id == analysis.id,
                (TestSuggestion.source_agent == "manual") | (TestSuggestion.source_agent.is_(None)),
            )
        )
        .scalars()
        .all()
    )
    manual_suggestions = [
        {
            "id": m.id,
            "test_name": m.test_name,
            "test_type": m.test_type,
            "priority": m.priority,
            "related_files": (m.metadata_json or {}).get("related_files", []),
            "related_symbols": (m.metadata_json or {}).get("related_symbols", []),
        }
        for m in manual_rows
    ]

    exec_rows = list(
        db.execute(select(TestExecution).where(TestExecution.analysis_id == analysis.id))
        .scalars()
        .all()
    )
    serialized_execs: list[dict[str, Any]] = []
    results_by_exec: dict[str, list[dict[str, Any]]] = {}
    for ex in exec_rows:
        serialized_execs.append(
            {
                "id": ex.id,
                "analysis_id": ex.analysis_id,
                "execution_status": ex.execution_status,
                "started_at": ex.started_at.isoformat() if ex.started_at else None,
                "completed_at": ex.completed_at.isoformat() if ex.completed_at else None,
                "selected_code_ids_json": ex.selected_code_ids_json,
                "timeout_seconds": ex.timeout_seconds,
                "execution_summary_json": ex.execution_summary_json,
                "error_details": ex.error_details,
                "exit_code": ex.exit_code,
                "stdout": ex.stdout,
                "stderr": ex.stderr,
                "output_truncated": ex.output_truncated,
                "timed_out": ex.timed_out,
            }
        )
        tr_rows = list(
            db.execute(select(TestResult).where(TestResult.execution_id == ex.id))
            .scalars()
            .all()
        )
        results_by_exec[str(ex.id)] = [
            {
                "id": r.id,
                "test_name": r.test_name,
                "status": r.status,
                "output": r.output,
                "error_message": r.error_message,
                "sanitized_traceback": r.sanitized_traceback,
                "code_identifier": r.code_identifier,
                "duration": r.duration,
            }
            for r in tr_rows
        ]

    gen_code_rows = list(
        db.execute(
            select(GeneratedTestCodeRecord).where(GeneratedTestCodeRecord.analysis_id == analysis.id)
        )
        .scalars()
        .all()
    )
    serialized_gen_codes = [
        {
            "analysis_id": g.analysis_id,
            "code_identifier": g.code_identifier,
            "test_case_id": g.test_case_id,
            "file_name": g.file_name,
            "source_code": g.source_code,
            "generation_status": g.generation_status,
            "generation_mode": g.generation_mode,
            "human_review_required": g.human_review_required,
            "metadata_json": g.metadata_json,
        }
        for g in gen_code_rows
    ]

    return AnalysisContext(
        analysis_id=analysis.id,
        repository_id=analysis.repository_id,
        repository_metadata=repo_meta,
        changed_files=changed_files,
        changed_symbols=changed_symbols,
        dependency_graph_summary=graph_summary,
        impact_findings=impact_findings,
        evidence_records=evidence_records,
        risk_findings=risk_findings,
        execution_metadata={
            "base_commit": analysis.base_commit,
            "target_commit": analysis.target_commit,
            "analysis_status": analysis.status.value,
            "graph_nodes": graph_nodes_serialized,
            "graph_edges": graph_edges_serialized,
            "latest_change_understanding_summary": (cu_out or {}).get("executive_summary"),
            "latest_change_understanding_output": cu_out,
            "latest_dependency_impact_summary": (di_out or {}).get("executive_summary"),
            "latest_dependency_impact_output": di_out,
            "latest_risk_assessment_output": ra_out,
            "latest_test_strategy_output": ts_out,
            "latest_test_case_generation_output": tcg_out,
            "latest_test_discovery_output": td_out,
            "manual_test_suggestions": manual_suggestions,
            "test_executions": serialized_execs,
            "test_results_by_execution": results_by_exec,
            "generated_test_codes": serialized_gen_codes,
        },
    )


async def execute_agents_for_analysis(
    db: Session,
    analysis_id: int,
    requests: list[AgentExecutionRequest],
    policy: ExecutionPolicy | None = None,
    registry: AgentRegistry = default_agent_registry,
) -> OrchestratedExecutionSummary:
    """Build AnalysisContext, orchestrate requested agents, and persist AgentExecution rows."""
    with _AGENT_RUN_LOCK:
        if analysis_id in _ACTIVE_AGENT_ANALYSES:
            raise ConcurrentAgentExecutionError(
                f"Agents are already executing for analysis {analysis_id}."
            )
        _ACTIVE_AGENT_ANALYSES.add(analysis_id)

    try:
        context = build_analysis_context(db, analysis_id)
        orchestrator = AgentOrchestrator(registry)
        started_at = datetime.now(timezone.utc)
        summary = await orchestrator.run(context=context, requests=requests, policy=policy)
        completed_at = datetime.now(timezone.utc)

        req_by_name = {r.agent_name: r for r in requests}
        for res in summary.results:
            req = req_by_name.get(res.agent_name)
            exec_row = AgentExecution(
                analysis_id=analysis_id,
                agent_name=res.agent_name,
                agent_version=res.agent_version,
                execution_status=res.status.value,
                input_metadata=req.task_input.model_dump() if req else {},
                structured_output=res.structured_output,
                confidence_score=res.confidence_score,
                warnings=res.warnings,
                errors=res.errors,
                model_used=res.model_used,
                token_usage=res.token_usage,
                execution_duration=res.execution_duration_ms,
                started_at=started_at,
                completed_at=completed_at,
            )
            db.add(exec_row)
            db.flush()
            if res.agent_name == "test_case_generation" and res.status == AgentStatus.SUCCESS:
                db.execute(
                    delete(TestSuggestion).where(
                        TestSuggestion.analysis_id == analysis_id,
                        TestSuggestion.source_agent == "test_case_generation",
                    )
                )
                for tc in res.structured_output.get("test_cases", []):
                    db.add(
                        TestSuggestion(
                            analysis_id=analysis_id,
                            test_name=str(tc.get("title") or tc.get("test_case_id"))[:255],
                            test_type=str(tc.get("test_type") or "UNIT")[:64],
                            description=str(tc.get("description") or ""),
                            priority=str(tc.get("priority") or "MEDIUM")[:32],
                            status=str(tc.get("status") or "validated")[:32],
                            generated_test_code=None,
                            case_identifier=str(tc.get("test_case_id") or "")[:64],
                            source_agent="test_case_generation",
                            metadata_json=tc,
                        )
                    )
            elif res.agent_name == "test_code_generation" and res.status == AgentStatus.SUCCESS:
                db.execute(
                    delete(GeneratedTestCodeRecord).where(
                        GeneratedTestCodeRecord.analysis_id == analysis_id,
                    )
                )
                for art in res.structured_output.get("artifacts", []):
                    db.add(
                        GeneratedTestCodeRecord(
                            analysis_id=analysis_id,
                            agent_execution_id=exec_row.id,
                            code_identifier=str(art.get("generated_code_id") or "")[:64],
                            test_case_id=str(art.get("test_case_id") or "")[:64],
                            recommendation_id=(
                                str(art["recommendation_id"])[:64]
                                if art.get("recommendation_id")
                                else None
                            ),
                            language=str(art.get("language") or "python")[:32],
                            framework=str(art.get("framework") or "pytest")[:32],
                            file_name=str(art.get("file_name") or "test_generated.py")[:255],
                            source_code=str(art.get("source_code") or ""),
                            validation_report=art.get("validation"),
                            generation_status=str(art.get("status") or "needs_review")[:32],
                            generation_mode=str(
                                art.get("generation_mode") or "deterministic_fallback"
                            )[:32],
                            human_review_required=bool(art.get("human_review_required", True)),
                            metadata_json=art,
                        )
                    )
            elif res.agent_name == "execution_results" and res.status == AgentStatus.SUCCESS:
                qs = res.structured_output.get("quality_summary") or {}
                exec_id = qs.get("execution_id")
                db.add(
                    AnalysisReport(
                        analysis_id=analysis_id,
                        execution_id=int(exec_id) if exec_id is not None else None,
                        agent_execution_id=exec_row.id,
                        report_type="execution_analysis",
                        analysis_mode=str(
                            res.structured_output.get("analysis_mode") or "deterministic_fallback"
                        )[:32],
                        human_review_required=bool(
                            res.structured_output.get("human_review_required", True)
                        ),
                        summary=str(res.structured_output.get("executive_summary") or res.summary),
                        risk_score=0.0,
                        report_json=res.structured_output,
                    )
                )
            elif res.agent_name == "test_discovery" and res.status == AgentStatus.SUCCESS:
                db.execute(
                    delete(AnalysisReport).where(
                        AnalysisReport.analysis_id == analysis_id,
                        AnalysisReport.report_type == "test_discovery",
                    )
                )
                db.add(
                    AnalysisReport(
                        analysis_id=analysis_id,
                        execution_id=None,
                        agent_execution_id=exec_row.id,
                        report_type="test_discovery",
                        analysis_mode=str(
                            res.structured_output.get("discovery_mode") or "deterministic_fallback"
                        )[:32],
                        human_review_required=bool(
                            res.structured_output.get("human_review_required", True)
                        ),
                        summary=str(res.structured_output.get("executive_summary") or res.summary),
                        risk_score=0.0,
                        report_json=res.structured_output,
                    )
                )
            elif res.agent_name == "test_prioritization" and res.status == AgentStatus.SUCCESS:
                db.add(
                    AnalysisReport(
                        analysis_id=analysis_id,
                        execution_id=None,
                        agent_execution_id=exec_row.id,
                        report_type="regression_plan",
                        analysis_mode=str(
                            res.structured_output.get("prioritization_mode") or "deterministic_fallback"
                        )[:32],
                        human_review_required=bool(
                            res.structured_output.get("human_review_required", True)
                        ),
                        summary=str(res.structured_output.get("executive_summary") or res.summary),
                        risk_score=0.0,
                        report_json=res.structured_output,
                    )
                )
            elif res.agent_name == "execution_analytics" and res.status == AgentStatus.SUCCESS:
                db.add(
                    AnalysisReport(
                        analysis_id=analysis_id,
                        execution_id=None,
                        agent_execution_id=exec_row.id,
                        report_type="execution_analytics",
                        analysis_mode=str(
                            res.structured_output.get("analytics_mode") or "deterministic_fallback"
                        )[:32],
                        human_review_required=bool(
                            res.structured_output.get("human_review_required", True)
                        ),
                        summary=str(res.structured_output.get("executive_summary") or res.summary),
                        risk_score=0.0,
                        report_json=res.structured_output,
                    )
                )
        db.commit()
        return summary
    finally:
        with _AGENT_RUN_LOCK:
            _ACTIVE_AGENT_ANALYSES.discard(analysis_id)


def list_agent_executions(db: Session, analysis_id: int) -> list[AgentExecution]:
    """Return persisted AgentExecution rows for analysis_id."""
    if db.get(Analysis, analysis_id) is None:
        raise AnalysisNotFoundForAgentError(f"Analysis with id {analysis_id} was not found.")
    return list(
        db.execute(
            select(AgentExecution)
            .where(AgentExecution.analysis_id == analysis_id)
            .order_by(AgentExecution.id.asc())
        )
        .scalars()
        .all()
    )
