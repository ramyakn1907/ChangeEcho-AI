"""Historical regression pattern detection service (correlation != causation)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ChangedFile, ImpactFinding
from app.schemas.execution_analytics import HistoricalExecutionRecord, RegressionPattern
from app.services.execution_output_parser import ParsedFailureItem
from app.services.failure_classification_service import classify_failure


def detect_regression_patterns(
    db: Session,
    records: list[HistoricalExecutionRecord],
) -> list[RegressionPattern]:
    """Identify recurring historical failure patterns and correlate with changed components."""
    if not records:
        return []

    analysis_ids = sorted({r.analysis_id for r in records})
    cf_rows = list(
        db.execute(select(ChangedFile).where(ChangedFile.analysis_id.in_(analysis_ids)))
        .scalars()
        .all()
    )
    changed_by_analysis: dict[int, list[str]] = {}
    for cf in cf_rows:
        changed_by_analysis.setdefault(cf.analysis_id, []).append(cf.file_path)

    imp_rows = list(
        db.execute(select(ImpactFinding).where(ImpactFinding.analysis_id.in_(analysis_ids)))
        .scalars()
        .all()
    )
    impacted_by_analysis: dict[int, list[str]] = {}
    for imp in imp_rows:
        if imp.affected_file_path:
            impacted_by_analysis.setdefault(imp.analysis_id, []).append(imp.affected_file_path)

    # Group failures by test identifier across historical executions
    failures_by_test: dict[str, list[tuple[HistoricalExecutionRecord, dict]]] = {}
    passes_by_test: dict[str, list[HistoricalExecutionRecord]] = {}

    for rec in records:
        for tr in rec.test_results:
            tname = str(tr.get("test_name") or "").strip()
            if not tname:
                continue
            st = str(tr.get("status") or "").lower()
            if st in {"failed", "error"}:
                failures_by_test.setdefault(tname, []).append((rec, tr))
            elif st == "passed":
                passes_by_test.setdefault(tname, []).append(rec)

    patterns: list[RegressionPattern] = []
    for tname, fail_entries in sorted(failures_by_test.items()):
        exec_ids = sorted({rec.execution_id for rec, _ in fail_entries})
        rel_analyses = sorted({rec.analysis_id for rec, _ in fail_entries})
        ts_list = [rec.created_at for rec, _ in fail_entries]

        cats: set[str] = set()
        for rec, tr in fail_entries:
            cat, _ = classify_failure(
                ParsedFailureItem(
                    test_identifier=tname,
                    failure_message=str(tr.get("error_message") or tr.get("output") or ""),
                    sanitized_traceback=tr.get("sanitized_traceback"),
                ),
                timed_out=rec.timed_out,
                execution_status=rec.execution_status,
            )
            cats.add(cat.value)

        # Match changed/impacted files across analyses where test failed
        components: list[str] = []
        for aid in rel_analyses:
            for fp in changed_by_analysis.get(aid, []) + impacted_by_analysis.get(aid, []):
                stem = fp.rsplit("/", 1)[-1].replace(".py", "").lower()
                if stem and (stem in tname.lower() or fp.lower() in str(fail_entries).lower()):
                    if fp not in components:
                        components.append(fp)

        has_prior_pass = any(
            p.created_at < fail_entries[-1][0].created_at for p in passes_by_test.get(tname, [])
        )
        if len(fail_entries) >= 2:
            ptype = "recurring_failure"
            desc = f"Test '{tname}' failed {len(fail_entries)} times across {len(rel_analyses)} analysis run(s)."
        elif has_prior_pass:
            ptype = "new_regression_candidate"
            desc = f"Test '{tname}' previously passed and failed in a later execution."
        else:
            continue

        if components:
            ev_strength = "moderate"
            conf = min(80.0, 45.0 + len(fail_entries) * 10.0)
        else:
            ev_strength = "UNKNOWN"
            conf = 25.0

        patterns.append(
            RegressionPattern(
                pattern_id=f"pat_{len(patterns) + 1}",
                pattern_type=ptype,
                description=desc,
                affected_tests=[tname],
                related_source_components=components if components else ["UNKNOWN"],
                historical_execution_ids=exec_ids,
                related_analysis_ids=rel_analyses,
                failure_categories=sorted(cats),
                evidence_strength=ev_strength,
                confidence=conf,
                human_review_required=True,
                sample_size=len(fail_entries),
                time_range_start=min(ts_list),
                time_range_end=max(ts_list),
            )
        )

    return patterns
