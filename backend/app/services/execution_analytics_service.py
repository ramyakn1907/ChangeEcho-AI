"""Historical Execution Analytics, Reliability Scoring, Duration, and Comparison Service."""

from __future__ import annotations

import statistics
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Analysis,
    ExecutionBatchRecord,
    ExecutionOrchestration,
    TestExecution,
    TestResult,
)
from app.schemas.execution_analytics import (
    AnalyticsPeriod,
    ExecutionAnalyticsSummary,
    ExecutionDurationMetric,
    FailureFrequencyMetric,
    FailureTrend,
    FailureTrendMetric,
    HistoricalComparison,
    HistoricalExecutionRecord,
    ReliabilityCategory,
    TestReliabilityMetrics,
)
from app.services.execution_output_parser import ParsedFailureItem
from app.services.failure_classification_service import classify_failure


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _time_bounds(records: list[HistoricalExecutionRecord]) -> tuple[datetime | None, datetime | None]:
    if not records:
        return None, None
    ts = [r.created_at for r in records]
    return min(ts), max(ts)


def _resolve_period_dates(
    period: AnalyticsPeriod,
    start_date: datetime | None,
    end_date: datetime | None,
) -> tuple[datetime | None, datetime | None]:
    now = datetime.now(timezone.utc)
    if period == AnalyticsPeriod.LAST_7_DAYS:
        return now - timedelta(days=7), now
    if period == AnalyticsPeriod.LAST_30_DAYS:
        return now - timedelta(days=30), now
    if period == AnalyticsPeriod.LAST_90_DAYS:
        return now - timedelta(days=90), now
    if period == AnalyticsPeriod.CUSTOM:
        return _aware(start_date), _aware(end_date)
    return _aware(start_date), _aware(end_date)


def get_historical_executions(
    db: Session,
    *,
    repository_id: Optional[int] = None,
    analysis_id: Optional[int] = None,
    orchestration_id: Optional[int] = None,
    test_identifier: Optional[str] = None,
    framework: Optional[str] = None,
    execution_status: Optional[str] = None,
    execution_mode: Optional[str] = None,
    period: AnalyticsPeriod = AnalyticsPeriod.ALL_TIME,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
) -> list[HistoricalExecutionRecord]:
    """Retrieve persisted historical TestExecution & TestResult records without fabrication."""
    stmt = (
        select(TestExecution, Analysis.repository_id)
        .join(Analysis, TestExecution.analysis_id == Analysis.id)
        .order_by(TestExecution.created_at.asc(), TestExecution.id.asc())
    )
    if repository_id is not None:
        stmt = stmt.where(Analysis.repository_id == repository_id)
    if analysis_id is not None:
        stmt = stmt.where(TestExecution.analysis_id == analysis_id)
    if framework is not None:
        stmt = stmt.where(TestExecution.framework == framework.lower())
    if execution_status is not None:
        stmt = stmt.where(TestExecution.execution_status == execution_status.lower())

    orch_exec_ids: set[int] | None = None
    exec_mode_map: dict[int, str] = {}
    if orchestration_id is not None or execution_mode is not None:
        o_stmt = select(ExecutionOrchestration, ExecutionBatchRecord).join(
            ExecutionBatchRecord, ExecutionBatchRecord.orchestration_id == ExecutionOrchestration.id
        )
        if orchestration_id is not None:
            o_stmt = o_stmt.where(ExecutionOrchestration.id == orchestration_id)
        if execution_mode is not None:
            o_stmt = o_stmt.where(ExecutionOrchestration.execution_mode == execution_mode.upper())
        orch_exec_ids = set()
        for orch, batch in db.execute(o_stmt).all():
            for eid in batch.execution_ids_json or []:
                orch_exec_ids.add(int(eid))
                exec_mode_map[int(eid)] = orch.execution_mode

    start_bound, end_bound = _resolve_period_dates(period, start_date, end_date)
    rows = db.execute(stmt).all()
    if not rows:
        return []

    exec_ids = [ex.id for ex, _ in rows]
    tr_rows = list(
        db.execute(
            select(TestResult)
            .where(TestResult.execution_id.in_(exec_ids))
            .order_by(TestResult.id.asc())
        )
        .scalars()
        .all()
    )
    results_by_exec: dict[int, list[dict]] = {}
    for tr in tr_rows:
        results_by_exec.setdefault(tr.execution_id, []).append(
            {
                "id": tr.id,
                "test_name": tr.test_name,
                "status": tr.status,
                "output": tr.output,
                "error_message": tr.error_message,
                "sanitized_traceback": tr.sanitized_traceback,
                "code_identifier": tr.code_identifier,
                "duration": tr.duration,
            }
        )

    records: list[HistoricalExecutionRecord] = []
    for ex, repo_id in rows:
        if orch_exec_ids is not None and ex.id not in orch_exec_ids:
            continue

        created = _aware(ex.created_at) or datetime.now(timezone.utc)
        if start_bound is not None and created < start_bound:
            continue
        if end_bound is not None and created > end_bound:
            continue

        tr_list = results_by_exec.get(ex.id, [])
        if test_identifier is not None:
            tr_list = [r for r in tr_list if r["test_name"] == test_identifier]
            if not tr_list:
                continue

        dur: float | None = None
        if ex.started_at is not None and ex.completed_at is not None:
            s_ts = _aware(ex.started_at)
            e_ts = _aware(ex.completed_at)
            if s_ts is not None and e_ts is not None and e_ts >= s_ts:
                dur = round((e_ts - s_ts).total_seconds(), 4)
        elif tr_list:
            known_durs = [float(r["duration"]) for r in tr_list if isinstance(r.get("duration"), (int, float))]
            if known_durs:
                dur = round(sum(known_durs), 4)

        records.append(
            HistoricalExecutionRecord(
                execution_id=ex.id,
                analysis_id=ex.analysis_id,
                repository_id=repo_id,
                parent_execution_id=ex.parent_execution_id,
                retry_attempt=ex.retry_attempt,
                execution_status=ex.execution_status,
                framework=ex.framework,
                execution_mode=exec_mode_map.get(ex.id),
                timed_out=bool(ex.timed_out),
                error_details=ex.error_details,
                created_at=created,
                started_at=_aware(ex.started_at),
                completed_at=_aware(ex.completed_at),
                duration_seconds=dur,
                test_results=tr_list,
            )
        )
    return records


def _is_execution_failed(rec: HistoricalExecutionRecord) -> bool:
    if rec.execution_status in {"failed", "timed_out"}:
        return True
    if rec.execution_status == "completed":
        return any(str(r.get("status", "")).lower() in {"failed", "error"} for r in rec.test_results)
    return False


def _is_execution_passed(rec: HistoricalExecutionRecord) -> bool:
    if rec.execution_status != "completed":
        return False
    return not _is_execution_failed(rec)


def calculate_execution_summary(
    records: list[HistoricalExecutionRecord],
    *,
    period: AnalyticsPeriod = AnalyticsPeriod.ALL_TIME,
) -> ExecutionAnalyticsSummary:
    """Compute execution summary excluding cancelled/skipped/incomplete from pass-rate denominator."""
    t_start, t_end = _time_bounds(records)
    if not records:
        return ExecutionAnalyticsSummary(period=period, data_available=False)

    unique_tests: set[str] = set()
    passed = 0
    failed = 0
    skipped = 0
    cancelled = 0
    durations: list[float] = []

    for rec in records:
        for tr in rec.test_results:
            tname = str(tr.get("test_name") or "").strip()
            if tname:
                unique_tests.add(tname)

        st = rec.execution_status.lower()
        if st == "cancelled":
            cancelled += 1
        elif st == "skipped":
            skipped += 1
        elif st in {"failed", "timed_out"}:
            failed += 1
        elif st == "completed":
            if rec.test_results and all(str(r.get("status", "")).lower() == "skipped" for r in rec.test_results):
                skipped += 1
            elif _is_execution_failed(rec):
                failed += 1
            else:
                passed += 1

        if rec.duration_seconds is not None:
            durations.append(rec.duration_seconds)

    denom = passed + failed
    pass_rate = round((passed / denom) * 100.0, 2) if denom > 0 else None
    fail_rate = round((failed / denom) * 100.0, 2) if denom > 0 else None

    return ExecutionAnalyticsSummary(
        period=period,
        time_range_start=t_start,
        time_range_end=t_end,
        sample_size=len(records),
        unique_tests_count=len(unique_tests),
        total_executions=len(records),
        passed_executions=passed,
        failed_executions=failed,
        skipped_executions=skipped,
        cancelled_executions=cancelled,
        pass_rate_denominator=denom,
        pass_rate=pass_rate,
        failure_rate=fail_rate,
        average_duration_seconds=round(statistics.mean(durations), 4) if durations else None,
        median_duration_seconds=round(statistics.median(durations), 4) if durations else None,
        duration_sample_size=len(durations),
        data_available=True,
    )


def calculate_test_reliability(
    records: list[HistoricalExecutionRecord],
    *,
    min_observations: int = 3,
) -> list[TestReliabilityMetrics]:
    """Compute sample-size-aware deterministic reliability scores (0-100) per unique test."""
    t_start, t_end = _time_bounds(records)
    by_test: dict[str, list[tuple[HistoricalExecutionRecord, dict]]] = {}

    for rec in records:
        for tr in rec.test_results:
            tname = str(tr.get("test_name") or "").strip()
            if tname:
                by_test.setdefault(tname, []).append((rec, tr))

    metrics: list[TestReliabilityMetrics] = []
    for tname, entries in sorted(by_test.items()):
        # Group retry chains under original identity: count unique root runs for pass rate, track retries separately
        passed = 0
        failed = 0
        skipped = 0
        retries = 0
        outcomes: list[str] = []

        for rec, tr in entries:
            if rec.parent_execution_id is not None or rec.retry_attempt > 0:
                retries += 1
            st = str(tr.get("status") or "").lower()
            if st == "passed":
                passed += 1
                outcomes.append("passed")
            elif st in {"failed", "error"}:
                failed += 1
                outcomes.append("failed")
            elif st == "skipped":
                skipped += 1

        completed_obs = passed + failed
        if completed_obs == 0:
            metrics.append(
                TestReliabilityMetrics(
                    test_identifier=tname,
                    total_observations=0,
                    skipped_count=skipped,
                    retry_count=retries,
                    reliability_category=ReliabilityCategory.INSUFFICIENT_DATA,
                    confidence_score=0.0,
                    time_range_start=t_start,
                    time_range_end=t_end,
                    rationale="No completed pass/fail observations; cannot compute reliability.",
                )
            )
            continue

        pass_rate = round((passed / completed_obs) * 100.0, 2)
        transitions = sum(1 for i in range(1, len(outcomes)) if outcomes[i] != outcomes[i - 1])
        consistency = 1.0 - (transitions / max(1, completed_obs - 1)) if completed_obs > 1 else 1.0
        recency_penalty = 10.0 if outcomes[-1] == "failed" else 0.0
        retry_penalty = min(10.0, retries * 2.5)
        raw_score = (pass_rate * 0.75) + (consistency * 25.0) - recency_penalty - retry_penalty
        rel_score = round(min(100.0, max(0.0, raw_score)), 2)

        # Sample-size-aware confidence (capped low when observations < min_observations)
        conf = round(min(95.0, (completed_obs / max(1, min_observations * 2)) * 80.0 + 15.0), 2)
        if completed_obs < min_observations:
            cat = ReliabilityCategory.INSUFFICIENT_DATA
            conf = min(conf, 40.0)
            rationale = (
                f"Only {completed_obs} completed observation(s) (< minimum {min_observations}); "
                "classified INSUFFICIENT_DATA."
            )
        elif rel_score >= 85.0 and pass_rate >= 90.0:
            cat = ReliabilityCategory.RELIABLE
            rationale = f"Consistent pass rate ({pass_rate}%) across {completed_obs} completed observations."
        elif rel_score >= 65.0:
            cat = ReliabilityCategory.MOSTLY_RELIABLE
            rationale = f"Moderate reliability ({rel_score}) with {failed} failure(s) in {completed_obs} observations."
        else:
            cat = ReliabilityCategory.UNSTABLE
            rationale = f"Low reliability ({rel_score}) across {completed_obs} observations ({failed} failure(s))."

        metrics.append(
            TestReliabilityMetrics(
                test_identifier=tname,
                total_observations=completed_obs,
                passed_count=passed,
                failed_count=failed,
                skipped_count=skipped,
                retry_count=retries,
                pass_rate=pass_rate,
                reliability_score=rel_score,
                reliability_category=cat,
                confidence_score=conf,
                time_range_start=t_start,
                time_range_end=t_end,
                rationale=rationale,
            )
        )

    return metrics


def calculate_failure_frequency(
    records: list[HistoricalExecutionRecord],
) -> FailureFrequencyMetric:
    """Aggregate failure counts by deterministic FailureCategory and test identifier."""
    t_start, t_end = _time_bounds(records)
    by_cat: Counter[str] = Counter()
    by_test: Counter[str] = Counter()

    for rec in records:
        if rec.execution_status in {"failed", "timed_out"} and not rec.test_results:
            cat, _ = classify_failure(
                ParsedFailureItem(
                    test_identifier="sandbox_infrastructure",
                    failure_message=rec.error_details or "Sandbox execution failed",
                    is_infrastructure_failure=True,
                ),
                timed_out=rec.timed_out,
                execution_status=rec.execution_status,
            )
            by_cat[cat.value] += 1
            by_test["sandbox_infrastructure"] += 1
            continue

        for tr in rec.test_results:
            if str(tr.get("status", "")).lower() in {"failed", "error"}:
                tname = str(tr.get("test_name") or "unknown")
                cat, _ = classify_failure(
                    ParsedFailureItem(
                        test_identifier=tname,
                        failure_message=str(tr.get("error_message") or tr.get("output") or ""),
                        sanitized_traceback=tr.get("sanitized_traceback"),
                    ),
                    timed_out=rec.timed_out,
                    execution_status=rec.execution_status,
                )
                by_cat[cat.value] += 1
                by_test[tname] += 1

    return FailureFrequencyMetric(
        sample_size=len(records),
        time_range_start=t_start,
        time_range_end=t_end,
        failures_by_category=dict(by_cat),
        failures_by_test=dict(by_test),
    )


def calculate_failure_trends(
    records: list[HistoricalExecutionRecord],
) -> FailureTrendMetric:
    """Compare earlier half vs recent half of completed executions to detect failure trends."""
    t_start, t_end = _time_bounds(records)
    completed = [r for r in records if r.execution_status in {"completed", "failed", "timed_out"}]
    if len(completed) < 4:
        return FailureTrendMetric(
            trend=FailureTrend.INSUFFICIENT_DATA,
            sample_size=len(completed),
            time_range_start=t_start,
            time_range_end=t_end,
            rationale="At least 4 completed/failed executions are required to compute a failure trend.",
        )

    mid = len(completed) // 2
    earlier = completed[:mid]
    recent = completed[mid:]

    e_rate = round((sum(1 for r in earlier if _is_execution_failed(r)) / len(earlier)) * 100.0, 2)
    r_rate = round((sum(1 for r in recent if _is_execution_failed(r)) / len(recent)) * 100.0, 2)
    delta = r_rate - e_rate

    if delta >= 10.0:
        trend = FailureTrend.INCREASING
        rationale = f"Failure rate increased from {e_rate}% (n={len(earlier)}) to {r_rate}% (n={len(recent)})."
    elif delta <= -10.0:
        trend = FailureTrend.DECREASING
        rationale = f"Failure rate decreased from {e_rate}% (n={len(earlier)}) to {r_rate}% (n={len(recent)})."
    else:
        trend = FailureTrend.STABLE
        rationale = f"Failure rate remained stable ({e_rate}% -> {r_rate}%)."

    return FailureTrendMetric(
        trend=trend,
        sample_size=len(completed),
        time_range_start=t_start,
        time_range_end=t_end,
        earlier_failure_rate=e_rate,
        recent_failure_rate=r_rate,
        bucket_points=[
            {"bucket": "earlier", "sample_size": len(earlier), "failure_rate": e_rate},
            {"bucket": "recent", "sample_size": len(recent), "failure_rate": r_rate},
        ],
        rationale=rationale,
    )


def calculate_execution_duration_metrics(
    records: list[HistoricalExecutionRecord],
) -> ExecutionDurationMetric:
    """Analyze observed durations from TestResult and TestExecution (never invents missing values)."""
    t_start, t_end = _time_bounds(records)
    per_test_durs: dict[str, list[float]] = {}
    all_durs: list[float] = []

    for rec in records:
        for tr in rec.test_results:
            dur = tr.get("duration")
            tname = str(tr.get("test_name") or "").strip()
            if isinstance(dur, (int, float)) and dur >= 0 and tname:
                per_test_durs.setdefault(tname, []).append(float(dur))
                all_durs.append(float(dur))

    if not all_durs:
        all_durs = [rec.duration_seconds for rec in records if rec.duration_seconds is not None]

    if not all_durs:
        return ExecutionDurationMetric(sample_size=0, time_range_start=t_start, time_range_end=t_end)

    slowest = sorted(
        [
            {"test_identifier": tname, "mean_duration_seconds": round(statistics.mean(ds), 4), "sample_size": len(ds)}
            for tname, ds in per_test_durs.items()
        ],
        key=lambda x: -x["mean_duration_seconds"],
    )[:5]

    spikes: list[dict] = []
    for tname, ds in per_test_durs.items():
        if len(ds) >= 3:
            baseline = statistics.mean(ds[:-1])
            latest = ds[-1]
            if baseline > 0 and latest >= baseline * 1.75:
                spikes.append(
                    {
                        "test_identifier": tname,
                        "baseline_mean_seconds": round(baseline, 4),
                        "latest_seconds": round(latest, 4),
                    }
                )

    dur_trend = FailureTrend.INSUFFICIENT_DATA
    if len(all_durs) >= 4:
        mid = len(all_durs) // 2
        e_mean = statistics.mean(all_durs[:mid])
        r_mean = statistics.mean(all_durs[mid:])
        if e_mean > 0 and r_mean >= e_mean * 1.25:
            dur_trend = FailureTrend.INCREASING
        elif e_mean > 0 and r_mean <= e_mean * 0.75:
            dur_trend = FailureTrend.DECREASING
        else:
            dur_trend = FailureTrend.STABLE

    return ExecutionDurationMetric(
        sample_size=len(all_durs),
        time_range_start=t_start,
        time_range_end=t_end,
        mean_duration_seconds=round(statistics.mean(all_durs), 4),
        median_duration_seconds=round(statistics.median(all_durs), 4),
        min_duration_seconds=round(min(all_durs), 4),
        max_duration_seconds=round(max(all_durs), 4),
        duration_stddev_seconds=round(statistics.stdev(all_durs), 4) if len(all_durs) >= 2 else 0.0,
        duration_trend=dur_trend,
        slowest_tests=slowest,
        duration_spike_tests=spikes,
    )


def compare_execution_periods(
    baseline_records: list[HistoricalExecutionRecord],
    current_records: list[HistoricalExecutionRecord],
    *,
    baseline_label: str = "baseline",
    current_label: str = "current",
) -> HistoricalComparison:
    """Compare two historical execution populations with explicit sample sizes."""
    b_sum = calculate_execution_summary(baseline_records)
    c_sum = calculate_execution_summary(current_records)

    b_status: dict[str, set[str]] = {}
    c_status: dict[str, set[str]] = {}
    for rec in baseline_records:
        for tr in rec.test_results:
            tname = str(tr.get("test_name") or "").strip()
            if tname:
                b_status.setdefault(tname, set()).add(str(tr.get("status", "")).lower())
    for rec in current_records:
        for tr in rec.test_results:
            tname = str(tr.get("test_name") or "").strip()
            if tname:
                c_status.setdefault(tname, set()).add(str(tr.get("status", "")).lower())

    b_failed = {t for t, sts in b_status.items() if "failed" in sts or "error" in sts}
    c_failed = {t for t, sts in c_status.items() if "failed" in sts or "error" in sts}
    b_passed = {t for t, sts in b_status.items() if "passed" in sts and t not in b_failed}
    c_passed = {t for t, sts in c_status.items() if "passed" in sts and t not in c_failed}

    b_freq = calculate_failure_frequency(baseline_records)
    c_freq = calculate_failure_frequency(current_records)
    new_cats = sorted(set(c_freq.failures_by_category) - set(b_freq.failures_by_category))

    b_dur = calculate_execution_duration_metrics(baseline_records)
    c_dur = calculate_execution_duration_metrics(current_records)

    pass_delta = (
        round(c_sum.pass_rate - b_sum.pass_rate, 2)
        if (b_sum.pass_rate is not None and c_sum.pass_rate is not None)
        else None
    )
    fail_delta = (
        round(c_sum.failure_rate - b_sum.failure_rate, 2)
        if (b_sum.failure_rate is not None and c_sum.failure_rate is not None)
        else None
    )
    dur_delta = (
        round(c_dur.mean_duration_seconds - b_dur.mean_duration_seconds, 4)
        if (b_dur.mean_duration_seconds is not None and c_dur.mean_duration_seconds is not None)
        else None
    )

    pop_note = None
    if set(b_status.keys()) != set(c_status.keys()):
        pop_note = (
            f"Test populations differ between {baseline_label} ({len(b_status)} unique tests) "
            f"and {current_label} ({len(c_status)} unique tests)."
        )

    return HistoricalComparison(
        baseline_label=baseline_label,
        current_label=current_label,
        baseline_sample_size=b_sum.pass_rate_denominator,
        current_sample_size=c_sum.pass_rate_denominator,
        baseline_pass_rate=b_sum.pass_rate,
        current_pass_rate=c_sum.pass_rate,
        pass_rate_delta=pass_delta,
        baseline_failure_rate=b_sum.failure_rate,
        current_failure_rate=c_sum.failure_rate,
        failure_rate_delta=fail_delta,
        newly_failing_tests=sorted(c_failed & b_passed),
        recovered_tests=sorted(c_passed & b_failed),
        recurring_failures=sorted(c_failed & b_failed),
        new_failure_categories=new_cats,
        baseline_mean_duration_seconds=b_dur.mean_duration_seconds,
        current_mean_duration_seconds=c_dur.mean_duration_seconds,
        duration_delta_seconds=dur_delta,
        population_difference_note=pop_note,
    )
