"""Potential flaky-test detection service (never modifies or disables tests)."""

from __future__ import annotations

from app.schemas.execution_analytics import (
    FlakinessClassification,
    FlakyTestCandidate,
    HistoricalExecutionRecord,
)
from app.services.execution_output_parser import ParsedFailureItem
from app.services.failure_classification_service import classify_failure


def detect_flaky_tests(
    records: list[HistoricalExecutionRecord],
    *,
    min_sample_size: int = 5,
) -> list[FlakyTestCandidate]:
    """Identify potential flaky tests from inconsistent outcomes across completed executions."""
    if not records:
        return []

    by_test: dict[str, list[tuple[HistoricalExecutionRecord, dict]]] = {}
    for rec in records:
        if rec.execution_status not in {"completed", "failed", "timed_out"}:
            continue
        for tr in rec.test_results:
            tname = str(tr.get("test_name") or "").strip()
            if tname:
                by_test.setdefault(tname, []).append((rec, tr))

    candidates: list[FlakyTestCandidate] = []
    for tname, entries in sorted(by_test.items()):
        outcomes: list[str] = []
        exec_ids: list[int] = []
        cats: set[str] = set()
        timestamps = []

        for rec, tr in entries:
            st = str(tr.get("status") or "").lower()
            if st not in {"passed", "failed", "error"}:
                continue
            norm = "passed" if st == "passed" else "failed"
            outcomes.append(norm)
            if rec.execution_id not in exec_ids:
                exec_ids.append(rec.execution_id)
            timestamps.append(rec.created_at)
            if norm == "failed":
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

        total_obs = len(outcomes)
        passed = sum(1 for o in outcomes if o == "passed")
        failed = sum(1 for o in outcomes if o == "failed")
        transitions = sum(1 for i in range(1, total_obs) if outcomes[i] != outcomes[i - 1])
        t_start = min(timestamps) if timestamps else None
        t_end = max(timestamps) if timestamps else None

        if total_obs < min_sample_size:
            candidates.append(
                FlakyTestCandidate(
                    test_identifier=tname,
                    total_completed_observations=total_obs,
                    passed_count=passed,
                    failed_count=failed,
                    outcome_transition_count=transitions,
                    flakiness_indicator=0.0,
                    classification=FlakinessClassification.NOT_ENOUGH_EVIDENCE,
                    failure_pattern_type="insufficient_evidence",
                    supporting_execution_ids=exec_ids,
                    failure_categories=sorted(cats),
                    confidence=round(min(35.0, (total_obs / max(1, min_sample_size)) * 35.0), 2),
                    human_review_required=True,
                    time_range_start=t_start,
                    time_range_end=t_end,
                )
            )
            continue

        # Consistent deterministic failure (always failed, 0 passes) is NOT flaky
        if failed == total_obs or passed == total_obs or transitions == 0:
            pattern_type = "consistent_failure" if failed == total_obs else "consistent_pass"
            candidates.append(
                FlakyTestCandidate(
                    test_identifier=tname,
                    total_completed_observations=total_obs,
                    passed_count=passed,
                    failed_count=failed,
                    outcome_transition_count=transitions,
                    flakiness_indicator=0.0,
                    classification=FlakinessClassification.NO_FLAKINESS_DETECTED,
                    failure_pattern_type=pattern_type,
                    supporting_execution_ids=exec_ids,
                    failure_categories=sorted(cats),
                    confidence=85.0,
                    human_review_required=failed > 0,
                    time_range_start=t_start,
                    time_range_end=t_end,
                )
            )
            continue

        # Intermittent pass/fail transitions with >= min_sample_size
        flakiness_idx = round(transitions / max(1, total_obs - 1), 3)
        if "TIMEOUT" in cats:
            pattern_type = "timeout_related"
        elif "ENVIRONMENT_ERROR" in cats:
            pattern_type = "environment_related"
        else:
            pattern_type = "intermittent_failure"

        conf = round(min(90.0, 55.0 + (total_obs - min_sample_size) * 4.0 + transitions * 3.0), 2)
        candidates.append(
            FlakyTestCandidate(
                test_identifier=tname,
                total_completed_observations=total_obs,
                passed_count=passed,
                failed_count=failed,
                outcome_transition_count=transitions,
                flakiness_indicator=flakiness_idx,
                classification=FlakinessClassification.POTENTIAL_FLAKY,
                failure_pattern_type=pattern_type,
                supporting_execution_ids=exec_ids,
                failure_categories=sorted(cats),
                confidence=conf,
                human_review_required=True,
                time_range_start=t_start,
                time_range_end=t_end,
            )
        )

    candidates.sort(key=lambda c: (-c.flakiness_indicator, -c.outcome_transition_count, c.test_identifier))
    return candidates
