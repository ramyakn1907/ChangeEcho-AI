"""Deterministic change understanding engine and LLM prompt/fallback helpers."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from app.agents.context import AnalysisContext
from app.schemas.change_understanding import (
    AnalysisDepth,
    BehavioralImplication,
    ChangeClassification,
    ChangeConclusion,
    ChangeUnderstandingInput,
    ChangeUnderstandingOutput,
    EvidenceReference,
    FileChangeExplanation,
    StructuralChange,
    SymbolChangeExplanation,
)

_MAX_DIFF_PROMPT_CHARS = 4000
_CONFIG_EXTENSIONS = {".json", ".yaml", ".yml", ".toml", ".ini", ".env", ".cfg"}


class _LLMNarrativePayload(BaseModel):
    """Validated JSON structure expected from an LLM provider."""

    executive_summary: str = Field(..., min_length=1)
    classification: ChangeClassification = ChangeClassification.UNKNOWN
    behavioral_implications: list[str] = Field(default_factory=list)
    risks_and_uncertainties: list[str] = Field(default_factory=list)


def _filter_context_artifacts(
    context: AnalysisContext,
    task_input: ChangeUnderstandingInput,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Filter changed files, symbols, impact findings, and evidence records safely."""
    files = list(context.changed_files)
    if task_input.file_filters:
        allowed = set(task_input.file_filters)
        files = [f for f in files if f.get("file_path") in allowed]

    allowed_file_paths = {f.get("file_path") for f in files}
    symbols = [
        s
        for s in context.changed_symbols
        if not task_input.file_filters or s.get("file_path") in allowed_file_paths
    ]
    if task_input.symbol_filters:
        sym_set = set(task_input.symbol_filters)
        symbols = [
            s
            for s in symbols
            if s.get("symbol_name") in sym_set or s.get("qualified_name") in sym_set
        ]

    impacts = list(context.impact_findings) if task_input.include_dependency_context else []
    if task_input.file_filters and impacts:
        impacts = [
            i
            for i in impacts
            if i.get("affected_file_path") in allowed_file_paths
            or any(fp in str(i.get("evidence_reference") or "") for fp in allowed_file_paths)
        ]

    evidence = list(context.evidence_records) if task_input.include_evidence else []
    return files, symbols, impacts, evidence


def _collect_evidence_references(
    files: list[dict[str, Any]],
    symbols: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
) -> list[EvidenceReference]:
    """Build traceable EvidenceReference items exclusively from existing context records."""
    refs: list[EvidenceReference] = []
    for f in files:
        fid = f.get("id")
        ref_id = f"changed_file:{fid}" if fid is not None else f"changed_file:{f.get('file_path')}"
        refs.append(
            EvidenceReference(
                reference_id=ref_id,
                source_type="changed_file",
                file_path=f.get("file_path"),
                description=f"{f.get('change_type')} (+{f.get('added_lines', 0)}/-{f.get('deleted_lines', 0)})",
            )
        )

    for s in symbols:
        sid = s.get("id")
        start = s.get("start_line") or s.get("old_start_line")
        end = s.get("end_line") or s.get("old_end_line")
        line_range = f"{start}-{end}" if start and end else None
        ref_id = f"changed_symbol:{sid}" if sid is not None else f"changed_symbol:{s.get('qualified_name')}"
        refs.append(
            EvidenceReference(
                reference_id=ref_id,
                source_type="changed_symbol",
                file_path=s.get("file_path"),
                line_range=line_range,
                description=f"{s.get('symbol_change_type')} {s.get('symbol_type')} {s.get('qualified_name')}",
            )
        )

    for ev in evidence:
        ev_id = ev.get("id")
        if ev_id is not None:
            refs.append(
                EvidenceReference(
                    reference_id=f"evidence_record:{ev_id}",
                    source_type="evidence_record",
                    description=str(ev.get("source_reference") or ev.get("source_type") or ""),
                )
            )
    return refs


def _infer_classification(
    files: list[dict[str, Any]],
    symbols: list[dict[str, Any]],
) -> ChangeClassification:
    """Conservatively classify changes based on observed file and symbol artifacts."""
    if not files and not symbols:
        return ChangeClassification.UNKNOWN

    categories: set[ChangeClassification] = set()
    for f in files:
        fp = str(f.get("file_path") or "").lower()
        if any(fp.endswith(ext) for ext in _CONFIG_EXTENSIONS):
            categories.add(ChangeClassification.CONFIGURATION_CHANGE)

    has_added_fn_or_cls = any(
        s.get("symbol_change_type") == "added"
        and s.get("symbol_type") in {"function", "async_function", "class", "method", "async_method"}
        for s in symbols
    )
    has_sig_change = any(bool(s.get("signature_changed")) for s in symbols)
    has_import_change = any(s.get("symbol_type") == "import" for s in symbols)
    has_body_only = any(
        s.get("symbol_change_type") == "modified" and not s.get("signature_changed")
        for s in symbols
    )

    if has_sig_change:
        categories.add(ChangeClassification.API_CHANGE)
    if has_added_fn_or_cls:
        categories.add(ChangeClassification.FEATURE_ADDITION)
    if has_import_change:
        categories.add(ChangeClassification.DEPENDENCY_CHANGE)
    if has_body_only and not has_sig_change and not has_added_fn_or_cls:
        categories.add(ChangeClassification.REFACTORING)

    if not categories:
        return ChangeClassification.UNKNOWN
    if len(categories) == 1:
        return next(iter(categories))
    return ChangeClassification.MIXED


def build_deterministic_change_understanding(
    context: AnalysisContext,
    task_input: ChangeUnderstandingInput,
) -> ChangeUnderstandingOutput:
    """Produce a rule-based, evidence-grounded ChangeUnderstandingOutput without an LLM."""
    files, symbols, impacts, evidence = _filter_context_artifacts(context, task_input)
    evidence_refs = _collect_evidence_references(files, symbols, evidence)
    ref_ids = [r.reference_id for r in evidence_refs]

    if not files and not symbols:
        return ChangeUnderstandingOutput(
            executive_summary=(
                "Rule-based fallback: No changed files or symbols matched the analysis criteria; "
                "evidence is insufficient to infer behavioral implications."
            ),
            classification=ChangeClassification.UNKNOWN,
            analysis_mode="deterministic_fallback",
            conclusions=[
                ChangeConclusion(
                    conclusion_text="Insufficient change evidence available for behavioral analysis.",
                    category="insufficiency",
                    confidence_score=10.0,
                    evidence_references=[],
                    reasoning_summary="No changed files or changed symbols were present after filtering.",
                    verification_status="insufficient_evidence",
                )
            ],
            risks_and_uncertainties=["Evidence is insufficient: no changed files or symbols found."],
            evidence_references=[],
            confidence_assessment=10.0,
            limitations=[
                "Rule-based deterministic analysis only.",
                "No changed files or symbols were available in AnalysisContext.",
            ],
        )

    symbols_by_file: dict[str, list[dict[str, Any]]] = {}
    for s in symbols:
        symbols_by_file.setdefault(str(s.get("file_path") or ""), []).append(s)

    file_explanations: list[FileChangeExplanation] = []
    for f in files:
        fp = str(f.get("file_path") or "")
        fsyms = symbols_by_file.get(fp, [])
        file_explanations.append(
            FileChangeExplanation(
                file_path=fp,
                change_type=str(f.get("change_type") or "modified"),
                language=f.get("language"),
                added_lines=int(f.get("added_lines") or 0),
                deleted_lines=int(f.get("deleted_lines") or 0),
                modified_symbol_count=len(fsyms),
                summary=(
                    f"File '{fp}' was {f.get('change_type')} "
                    f"(+{f.get('added_lines', 0)}/-{f.get('deleted_lines', 0)} lines, "
                    f"{len(fsyms)} symbol change(s))."
                ),
            )
        )

    symbol_explanations: list[SymbolChangeExplanation] = []
    structural_changes: list[StructuralChange] = []
    behavioral_implications: list[BehavioralImplication] = []
    conclusions: list[ChangeConclusion] = []

    for s in symbols:
        sname = str(s.get("symbol_name") or "")
        qname = str(s.get("qualified_name") or sname)
        stype = str(s.get("symbol_type") or "function")
        ctype = str(s.get("symbol_change_type") or "modified")
        fp = s.get("file_path")
        sig_changed = bool(s.get("signature_changed"))
        start = s.get("start_line") or s.get("old_start_line")
        end = s.get("end_line") or s.get("old_end_line")
        line_range = f"{start}-{end}" if start and end else None
        sym_ref = (
            f"changed_symbol:{s['id']}"
            if s.get("id") is not None
            else f"changed_symbol:{qname}"
        )

        if stype == "import":
            implication = f"Import '{qname}' was {ctype}, altering module dependencies."
            structural_changes.append(
                StructuralChange(
                    category="import_change",
                    description=f"{ctype.capitalize()} import '{qname}'.",
                    file_path=fp,
                    symbol_name=sname,
                    evidence_references=[sym_ref],
                )
            )
            behavioral_implications.append(
                BehavioralImplication(
                    area="dependency",
                    description=f"Import change '{qname}' modifies module dependency wiring.",
                    verification_status="potential_implication",
                    evidence_references=[sym_ref],
                )
            )
        elif ctype == "added":
            implication = f"New {stype} '{qname}' was introduced; callers must explicitly invoke it to take effect."
            structural_changes.append(
                StructuralChange(
                    category="added_symbol",
                    description=f"Added {stype} '{qname}'.",
                    file_path=fp,
                    symbol_name=sname,
                    evidence_references=[sym_ref],
                )
            )
        elif ctype == "deleted":
            implication = f"Removed {stype} '{qname}'; any remaining references or callers may fail."
            structural_changes.append(
                StructuralChange(
                    category="removed_symbol",
                    description=f"Removed {stype} '{qname}'.",
                    file_path=fp,
                    symbol_name=sname,
                    evidence_references=[sym_ref],
                )
            )
            behavioral_implications.append(
                BehavioralImplication(
                    area="api_contract",
                    description=f"Removal of '{qname}' may break callers or imports referencing it.",
                    verification_status="potential_implication",
                    evidence_references=[sym_ref],
                )
            )
        elif sig_changed:
            implication = (
                f"Signature or decorators of {stype} '{qname}' changed, which may affect callers' "
                "arguments, defaults, or return contracts."
            )
            structural_changes.append(
                StructuralChange(
                    category="signature_change",
                    description=f"Modified signature of {stype} '{qname}'.",
                    file_path=fp,
                    symbol_name=sname,
                    evidence_references=[sym_ref],
                )
            )
            behavioral_implications.append(
                BehavioralImplication(
                    area="api_contract",
                    description=f"Signature change in '{qname}' may alter input/output contracts for dependents.",
                    verification_status="potential_implication",
                    evidence_references=[sym_ref],
                )
            )
        else:
            implication = (
                f"Implementation body of {stype} '{qname}' was modified while preserving its signature; "
                "internal business logic or validation may behave differently."
            )
            behavioral_implications.append(
                BehavioralImplication(
                    area="business_logic",
                    description=f"Body modification in '{qname}' may alter runtime behavior or data flow.",
                    verification_status="potential_implication",
                    evidence_references=[sym_ref],
                )
            )

        symbol_explanations.append(
            SymbolChangeExplanation(
                symbol_name=sname,
                qualified_name=qname,
                symbol_type=stype,
                change_type=ctype,
                file_path=fp,
                previous_signature=s.get("old_signature"),
                new_signature=s.get("new_signature"),
                line_range=line_range,
                behavioral_implication=implication,
                verification_status="confirmed_code_change",
            )
        )

    if task_input.analysis_depth == AnalysisDepth.BASIC:
        symbol_explanations = symbol_explanations[:10]

    classification = _infer_classification(files, symbols)
    confidence = 85.0 if (symbols and evidence_refs) else 60.0 if files else 25.0

    conclusions.append(
        ChangeConclusion(
            conclusion_text=(
                f"Rule-based analysis confirmed {len(files)} changed file(s) and "
                f"{len(symbols)} changed symbol(s) classified as {classification.value}."
            ),
            category="confirmed_change",
            confidence_score=confidence,
            evidence_references=ref_ids[:10],
            reasoning_summary="Derived deterministically from persisted diff, AST symbol, and evidence records.",
            verification_status="confirmed",
        )
    )
    if impacts:
        conclusions.append(
            ChangeConclusion(
                conclusion_text=(
                    f"{len(impacts)} downstream component(s) have dependency links to the modified code "
                    "and may experience behavioral side effects."
                ),
                category="dependency_implication",
                confidence_score=max(40.0, confidence - 10.0),
                evidence_references=ref_ids[:10],
                reasoning_summary="Grounded in persisted ImpactFinding and dependency graph records.",
                verification_status="potential",
            )
        )

    risks = [
        f"Component '{i.get('affected_component')}' ({i.get('impact_level')}) may be affected: {i.get('explanation')}"
        for i in impacts[:5]
    ]
    if not symbols:
        risks.append("No AST symbol changes were extracted; behavioral impact remains unverified at symbol level.")

    exec_summary = (
        f"Rule-based summary: {len(files)} file(s) and {len(symbols)} symbol(s) changed "
        f"(classification: {classification.value}). "
        f"{len(impacts)} potentially affected downstream component(s) identified."
    )

    return ChangeUnderstandingOutput(
        executive_summary=exec_summary,
        classification=classification,
        analysis_mode="deterministic_fallback",
        file_explanations=file_explanations,
        symbol_explanations=symbol_explanations,
        structural_changes=structural_changes,
        behavioral_implications=behavioral_implications,
        conclusions=conclusions,
        risks_and_uncertainties=risks,
        evidence_references=evidence_refs,
        confidence_assessment=confidence,
        limitations=[
            "Rule-based deterministic fallback used (no live LLM narrative).",
            "Behavioral implications represent potential effects inferred from AST/diff artifacts, not runtime proof.",
        ],
    )


def build_change_understanding_prompt(
    context: AnalysisContext,
    task_input: ChangeUnderstandingInput,
) -> str:
    """Build a bounded, secret-free JSON prompt for the LLMProvider."""
    files, symbols, impacts, _evidence = _filter_context_artifacts(context, task_input)

    diff_snippets: list[dict[str, Any]] = []
    remaining_chars = _MAX_DIFF_PROMPT_CHARS
    for f in files:
        excerpt = str(f.get("diff_excerpt") or "")[: min(800, remaining_chars)]
        remaining_chars = max(0, remaining_chars - len(excerpt))
        diff_snippets.append(
            {
                "file_path": f.get("file_path"),
                "change_type": f.get("change_type"),
                "added_lines": f.get("added_lines", 0),
                "deleted_lines": f.get("deleted_lines", 0),
                "diff_excerpt": excerpt,
            }
        )

    payload = {
        "analysis_id": context.analysis_id,
        "analysis_depth": task_input.analysis_depth.value,
        "changed_files": diff_snippets,
        "changed_symbols": symbols[:25],
        "impact_findings": impacts[:15],
        "dependency_graph_summary": context.dependency_graph_summary if task_input.include_dependency_context else {},
    }
    return (
        "Analyze the following code change artifacts and return ONLY valid JSON with keys: "
        "executive_summary (string), classification (one of FEATURE_ADDITION, BUG_FIX, REFACTORING, "
        "API_CHANGE, PERFORMANCE_CHANGE, SECURITY_CHANGE, CONFIGURATION_CHANGE, DEPENDENCY_CHANGE, "
        "MIXED, UNKNOWN), behavioral_implications (list of strings), risks_and_uncertainties (list of strings).\n\n"
        f"{json.dumps(payload)}"
    )


def merge_llm_response_or_fallback(
    llm_content: str,
    fallback: ChangeUnderstandingOutput,
) -> tuple[ChangeUnderstandingOutput, list[str]]:
    """Validate LLM JSON output and merge into fallback, or return deterministic fallback with warning."""
    warnings: list[str] = []
    stripped = llm_content.strip()
    if stripped.startswith("[mock:"):
        warnings.append("Mock LLM provider active; using rule-based deterministic fallback conclusions.")
        return fallback, warnings

    try:
        parsed_json = json.loads(stripped)
        narrative = _LLMNarrativePayload.model_validate(parsed_json)
    except Exception:
        warnings.append("LLM returned malformed or non-JSON output; reverted to rule-based fallback.")
        return fallback, warnings

    extra_implications = [
        BehavioralImplication(
            area="business_logic",
            description=text,
            verification_status="potential_implication",
            evidence_references=[r.reference_id for r in fallback.evidence_references[:3]],
        )
        for text in narrative.behavioral_implications
    ]

    merged = fallback.model_copy(
        update={
            "executive_summary": narrative.executive_summary,
            "classification": narrative.classification,
            "analysis_mode": "ai_assisted",
            "behavioral_implications": [*fallback.behavioral_implications, *extra_implications],
            "risks_and_uncertainties": narrative.risks_and_uncertainties or fallback.risks_and_uncertainties,
            "limitations": [
                "AI-assisted narrative merged with deterministic AST/diff evidence.",
                "Behavioral implications require regression testing to confirm.",
            ],
        }
    )
    return merged, warnings
