"""Coverage gap detection and execution history integration service."""

from __future__ import annotations

from collections import Counter

from app.agents.context import AnalysisContext
from app.schemas.test_discovery import (
    CoverageGapCategory,
    DiscoveredTest,
    ExecutionHistoryStatus,
    MappingRelationship,
    TestCoverageGap,
    TestCoverageMapping,
    TestDiscoverySummary,
)


def integrate_execution_history(
    discovered_tests: list[DiscoveredTest],
    context: AnalysisContext,
) -> list[DiscoveredTest]:
    """Associate persisted TestResult execution history with discovered tests (read-only)."""
    results_by_exec = dict(context.execution_metadata.get("test_results_by_execution") or {})
    executions = sorted(
        list(context.execution_metadata.get("test_executions") or []),
        key=lambda e: int(e.get("id", 0)),
    )

    latest_status_by_name: dict[str, ExecutionHistoryStatus] = {}
    for ex in executions:
        eid = str(ex.get("id"))
        for r in results_by_exec.get(eid) or results_by_exec.get(ex.get("id")) or []:
            tname = str(r.get("test_name") or "").strip()
            raw_status = str(r.get("status") or "").strip().lower()
            if not tname:
                continue
            if raw_status == "passed":
                st = ExecutionHistoryStatus.PASSED
            elif raw_status in {"failed", "error"}:
                st = ExecutionHistoryStatus.FAILED
            elif raw_status == "skipped":
                st = ExecutionHistoryStatus.SKIPPED
            else:
                st = ExecutionHistoryStatus.UNKNOWN
            latest_status_by_name[tname] = st
            latest_status_by_name[tname.split("::")[-1]] = st

    updated: list[DiscoveredTest] = []
    for test in discovered_tests:
        short_fn = test.function_or_class_name.split(".")[-1]
        matched_status = (
            latest_status_by_name.get(test.test_identifier)
            or latest_status_by_name.get(test.function_or_class_name)
            or latest_status_by_name.get(short_fn)
        )
        if matched_status is not None:
            updated.append(
                test.model_copy(
                    update={
                        "previously_executed": True,
                        "execution_status": matched_status,
                    }
                )
            )
        else:
            updated.append(
                test.model_copy(
                    update={
                        "previously_executed": False,
                        "execution_status": ExecutionHistoryStatus.NEVER_EXECUTED,
                    }
                )
            )
    return updated


def detect_coverage_gaps(
    *,
    discovered_tests: list[DiscoveredTest],
    mappings: list[TestCoverageMapping],
    context: AnalysisContext,
    measured_coverage: dict[str, float] | None = None,
    coverage_threshold: float = 80.0,
) -> tuple[list[TestCoverageGap], TestDiscoverySummary]:
    """Compare discovered tests & execution history against changed/impacted/risky components."""
    tests_by_id = {t.test_identifier: t for t in discovered_tests}
    mappings_by_file: dict[str, list[TestCoverageMapping]] = {}
    mappings_by_symbol: dict[tuple[str, str], list[TestCoverageMapping]] = {}

    direct_count = 0
    indirect_count = 0
    unmapped_count = 0

    for m in mappings:
        if m.mapping_method in {MappingRelationship.DIRECT_IMPORT, MappingRelationship.SYMBOL_REFERENCE}:
            direct_count += 1
        elif m.mapping_method in {MappingRelationship.GRAPH_RELATIONSHIP, MappingRelationship.NAMING_CONVENTION}:
            indirect_count += 1
        else:
            unmapped_count += 1

        if m.source_file:
            mappings_by_file.setdefault(m.source_file, []).append(m)
            if m.source_symbol:
                mappings_by_symbol.setdefault((m.source_file, m.source_symbol), []).append(m)

    risk_by_file: dict[str, str] = {}
    impacts_by_file: dict[str, list[int]] = {}
    for imp in context.impact_findings:
        fp = str(imp.get("affected_file_path") or "")
        fid = imp.get("id")
        if fp and isinstance(fid, int):
            impacts_by_file.setdefault(fp, []).append(fid)

    for rf in context.risk_findings:
        fp = str(rf.get("affected_file_path") or "")
        lvl = str(rf.get("risk_level") or "").upper()
        if fp and lvl:
            risk_by_file[fp] = lvl

    gaps: list[TestCoverageGap] = []
    changed_with_tests: list[str] = []
    changed_without_tests: list[str] = []
    high_risk_untested: list[str] = []

    for cf in context.changed_files:
        fp = str(cf.get("file_path") or "")
        if not fp:
            continue
        file_maps = mappings_by_file.get(fp, [])
        risk_lvl = risk_by_file.get(fp)
        imp_ids = impacts_by_file.get(fp, [])

        if not file_maps:
            changed_without_tests.append(fp)
            is_high_risk = risk_lvl in {"HIGH", "CRITICAL"}
            if is_high_risk:
                high_risk_untested.append(fp)
                gaps.append(
                    TestCoverageGap(
                        gap_id=f"gap_{len(gaps) + 1}",
                        category=CoverageGapCategory.HIGH_RISK_UNTESTED,
                        priority="CRITICAL" if risk_lvl == "CRITICAL" else "HIGH",
                        component_file=fp,
                        description=(
                            f"High-risk changed component '{fp}' ({risk_lvl}) has no discovered repository tests."
                        ),
                        recommended_test_type="INTEGRATION" if imp_ids else "UNIT",
                        related_impact_finding_ids=imp_ids,
                        risk_level=risk_lvl,
                        measured_coverage_available=measured_coverage is not None and fp in measured_coverage,
                        measured_coverage_percent=(measured_coverage or {}).get(fp),
                        evidence_references=[f"changed_file:{fp}"],
                    )
                )
            else:
                gaps.append(
                    TestCoverageGap(
                        gap_id=f"gap_{len(gaps) + 1}",
                        category=CoverageGapCategory.NO_TEST_FOUND,
                        priority="HIGH" if imp_ids else "MEDIUM",
                        component_file=fp,
                        description=f"Changed file '{fp}' has no discovered tests in the analyzed repository.",
                        recommended_test_type="UNIT",
                        related_impact_finding_ids=imp_ids,
                        risk_level=risk_lvl,
                        measured_coverage_available=measured_coverage is not None and fp in measured_coverage,
                        measured_coverage_percent=(measured_coverage or {}).get(fp),
                        evidence_references=[f"changed_file:{fp}"],
                    )
                )
        else:
            changed_with_tests.append(fp)
            rel_test_ids = sorted({m.test_identifier for m in file_maps})
            has_direct = any(
                m.mapping_method in {MappingRelationship.DIRECT_IMPORT, MappingRelationship.SYMBOL_REFERENCE}
                for m in file_maps
            )
            if not has_direct:
                gaps.append(
                    TestCoverageGap(
                        gap_id=f"gap_{len(gaps) + 1}",
                        category=CoverageGapCategory.INDIRECT_TEST_COVERAGE,
                        priority="MEDIUM",
                        component_file=fp,
                        description=(
                            f"Changed file '{fp}' only has indirect test mappings (naming convention or graph association)."
                        ),
                        related_discovered_tests=rel_test_ids,
                        related_impact_finding_ids=imp_ids,
                        risk_level=risk_lvl,
                        evidence_references=[f"changed_file:{fp}"],
                    )
                )

            has_passing = any(
                tests_by_id.get(tid) is not None
                and tests_by_id[tid].execution_status == ExecutionHistoryStatus.PASSED
                for tid in rel_test_ids
            )
            if not has_passing:
                gaps.append(
                    TestCoverageGap(
                        gap_id=f"gap_{len(gaps) + 1}",
                        category=CoverageGapCategory.EXECUTION_NOT_VERIFIED,
                        priority="HIGH" if risk_lvl in {"HIGH", "CRITICAL"} else "MEDIUM",
                        component_file=fp,
                        description=(
                            f"Discovered tests for '{fp}' have no recorded passing execution in ChangeEcho."
                        ),
                        related_discovered_tests=rel_test_ids,
                        related_impact_finding_ids=imp_ids,
                        risk_level=risk_lvl,
                        evidence_references=[f"changed_file:{fp}"],
                    )
                )

        if measured_coverage is not None and fp in measured_coverage:
            pct = measured_coverage[fp]
            if pct < coverage_threshold:
                gaps.append(
                    TestCoverageGap(
                        gap_id=f"gap_{len(gaps) + 1}",
                        category=CoverageGapCategory.LOW_MEASURED_COVERAGE,
                        priority="HIGH" if pct < 50.0 else "MEDIUM",
                        component_file=fp,
                        description=(
                            f"Measured coverage for '{fp}' is {pct:.1f}%, below threshold {coverage_threshold:.1f}%."
                        ),
                        measured_coverage_available=True,
                        measured_coverage_percent=pct,
                        evidence_references=[f"coverage:{fp}"],
                    )
                )

    # Check changed symbols without identifiable symbol-level tests
    for cs in context.changed_symbols:
        fp = str(cs.get("file_path") or "")
        sym = str(cs.get("symbol_name") or "")
        if not fp or not sym:
            continue
        if (fp, sym) not in mappings_by_symbol:
            gaps.append(
                TestCoverageGap(
                    gap_id=f"gap_{len(gaps) + 1}",
                    category=CoverageGapCategory.SYMBOL_NOT_COVERED,
                    priority="HIGH" if cs.get("signature_changed") else "MEDIUM",
                    component_file=fp,
                    component_symbol=sym,
                    description=(
                        f"Changed symbol '{sym}' in '{fp}' has no identifiable direct symbol-level test mapping."
                    ),
                    evidence_references=[f"changed_symbol:{fp}:{sym}"],
                )
            )

    if measured_coverage is None and context.changed_files:
        gaps.append(
            TestCoverageGap(
                gap_id=f"gap_{len(gaps) + 1}",
                category=CoverageGapCategory.COVERAGE_UNKNOWN,
                priority="LOW",
                component_file=str(context.changed_files[0].get("file_path") or "repository"),
                description="No measured coverage report was ingested; actual line/branch coverage is UNKNOWN.",
                measured_coverage_available=False,
                measured_coverage_percent=None,
                evidence_references=[],
            )
        )

    fw_counts = dict(Counter(t.framework for t in discovered_tests))
    lang_counts = dict(Counter(t.language for t in discovered_tests))
    method_counts = dict(Counter(t.discovery_method.value for t in discovered_tests))
    exec_counts = dict(Counter(t.execution_status.value for t in discovered_tests))
    gap_counts = dict(Counter(g.category.value for g in gaps))

    summary = TestDiscoverySummary(
        total_discovered_tests=len(discovered_tests),
        tests_by_framework=fw_counts,
        tests_by_language=lang_counts,
        tests_by_discovery_method=method_counts,
        direct_mappings_count=direct_count,
        indirect_mappings_count=indirect_count,
        unmapped_tests_count=unmapped_count,
        changed_components_with_tests=sorted(set(changed_with_tests)),
        changed_components_without_tests=sorted(set(changed_without_tests)),
        high_risk_components_without_tests=sorted(set(high_risk_untested)),
        execution_verification_counts=exec_counts,
        measured_coverage_available=measured_coverage is not None,
        coverage_status_note=(
            "Measured coverage data ingested."
            if measured_coverage is not None
            else "No measured coverage report was ingested; coverage is UNKNOWN and not reported as 0%."
        ),
        coverage_gap_breakdown=gap_counts,
    )
    return gaps, summary
