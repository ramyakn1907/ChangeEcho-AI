"""Intelligent regression test selection and budget/constraint enforcement service."""

from __future__ import annotations

from app.schemas.test_prioritization import (
    ExcludedTest,
    PrioritizedTest,
    PriorityCategory,
    RegressionSelection,
    SelectionMode,
    TestSelectionConstraints,
    TestSourceType,
)

_PRIORITY_RANK = {
    PriorityCategory.CRITICAL: 4,
    PriorityCategory.HIGH: 3,
    PriorityCategory.MEDIUM: 2,
    PriorityCategory.LOW: 1,
    PriorityCategory.NOT_SELECTED: 0,
}


def _exclude(test: PrioritizedTest, reason: str, constraint: str) -> ExcludedTest:
    return ExcludedTest(
        test_identifier=test.test_identifier,
        test_name=test.test_name,
        test_framework=test.test_framework,
        test_source=test.test_source,
        priority_score=test.priority_score,
        priority_category=test.priority_category,
        exclusion_reason=reason,
        constraint_applied=constraint,
    )


def select_regression_tests(
    prioritized_tests: list[PrioritizedTest],
    *,
    selection_mode: SelectionMode = SelectionMode.IMPACT_BASED,
    constraints: TestSelectionConstraints | None = None,
) -> RegressionSelection:
    """Apply selection mode, deduplication, and execution budget constraints."""
    cfg = constraints or TestSelectionConstraints()
    eligible: list[PrioritizedTest] = []
    excluded: list[ExcludedTest] = []
    seen_ids: set[str] = set()

    include_fw = {f.strip().lower() for f in cfg.include_frameworks if f.strip()}
    exclude_fw = {f.strip().lower() for f in cfg.exclude_frameworks if f.strip()}
    include_paths = [p.strip().lower() for p in cfg.include_paths if p.strip()]
    exclude_paths = [p.strip().lower() for p in cfg.exclude_paths if p.strip()]

    for test in prioritized_tests:
        if test.test_identifier in seen_ids:
            continue
        seen_ids.add(test.test_identifier)

        # Source constraints
        if test.test_source == TestSourceType.MANUAL and not cfg.include_manual:
            excluded.append(
                _exclude(test, "Manual test suggestions require include_manual=True.", "include_manual")
            )
            continue
        if test.test_source == TestSourceType.GENERATED and not cfg.include_generated:
            excluded.append(
                _exclude(test, "Generated tests excluded by include_generated=False.", "include_generated")
            )
            continue

        # Framework filters
        fw_lower = test.test_framework.lower()
        if include_fw and fw_lower not in include_fw:
            excluded.append(
                _exclude(test, f"Framework '{test.test_framework}' not in include_frameworks.", "include_frameworks")
            )
            continue
        if fw_lower in exclude_fw:
            excluded.append(
                _exclude(test, f"Framework '{test.test_framework}' excluded by exclude_frameworks.", "exclude_frameworks")
            )
            continue

        # Path filters
        path_lower = (test.test_file_path or "").lower()
        if include_paths and not any(p in path_lower for p in include_paths):
            excluded.append(
                _exclude(test, f"Path '{test.test_file_path}' did not match include_paths.", "include_paths")
            )
            continue
        if exclude_paths and any(p in path_lower for p in exclude_paths):
            excluded.append(
                _exclude(test, f"Path '{test.test_file_path}' matched exclude_paths.", "exclude_paths")
            )
            continue

        # Selection mode rules
        if selection_mode == SelectionMode.TARGETED:
            if not test.is_direct_relationship:
                excluded.append(
                    _exclude(
                        test,
                        "TARGETED mode selects only tests with direct changed-file or changed-symbol mappings.",
                        "selection_mode:TARGETED",
                    )
                )
                continue
        elif selection_mode == SelectionMode.IMPACT_BASED:
            if test.priority_category == PriorityCategory.NOT_SELECTED:
                excluded.append(
                    _exclude(
                        test,
                        "IMPACT_BASED mode excludes tests with no defensible change or dependency relationship.",
                        "selection_mode:IMPACT_BASED",
                    )
                )
                continue
        elif selection_mode == SelectionMode.RISK_BASED:
            is_risk_linked = bool(test.related_risk_findings) or test.priority_category in {
                PriorityCategory.CRITICAL,
                PriorityCategory.HIGH,
            }
            if not is_risk_linked:
                excluded.append(
                    _exclude(
                        test,
                        "RISK_BASED mode selects only tests linked to risk findings or HIGH/CRITICAL priority.",
                        "selection_mode:RISK_BASED",
                    )
                )
                continue
        elif selection_mode == SelectionMode.CUSTOM:
            if test.priority_category == PriorityCategory.NOT_SELECTED and (
                cfg.min_priority_category is None
                or cfg.min_priority_category != PriorityCategory.NOT_SELECTED
            ):
                excluded.append(
                    _exclude(
                        test,
                        "CUSTOM mode excludes unmapped tests unless min_priority_category=NOT_SELECTED.",
                        "selection_mode:CUSTOM",
                    )
                )
                continue
        # FULL_REGRESSION accepts all eligible tests, including NOT_SELECTED / UNKNOWN relevance

        # Minimum priority category filter (bypass only for relevant previously failing tests when requested)
        if cfg.min_priority_category is not None:
            is_failing_exception = (
                cfg.include_previously_failing
                and test.previous_execution_status == "failed"
                and test.priority_category != PriorityCategory.NOT_SELECTED
            )
            if not is_failing_exception and _PRIORITY_RANK[test.priority_category] < _PRIORITY_RANK[cfg.min_priority_category]:
                excluded.append(
                    _exclude(
                        test,
                        f"Priority '{test.priority_category.value}' is below min_priority_category='{cfg.min_priority_category.value}'.",
                        "min_priority_category",
                    )
                )
                continue

        eligible.append(test)

    # Sort deterministically before applying execution budget limits
    eligible.sort(key=lambda t: (-t.priority_score, -t.evidence_confidence, t.test_identifier))

    selected: list[PrioritizedTest] = []
    known_duration_sum = 0.0
    any_known_duration = False

    for test in eligible:
        if cfg.max_tests is not None and len(selected) >= cfg.max_tests:
            excluded.append(
                _exclude(
                    test,
                    f"Excluded by max_tests={cfg.max_tests} execution budget.",
                    "max_tests",
                )
            )
            continue

        if (
            cfg.max_estimated_duration_seconds is not None
            and test.estimated_duration_seconds is not None
            and (known_duration_sum + test.estimated_duration_seconds) > cfg.max_estimated_duration_seconds
        ):
            excluded.append(
                _exclude(
                    test,
                    f"Adding {test.estimated_duration_seconds:.2f}s would exceed max_estimated_duration_seconds={cfg.max_estimated_duration_seconds:.2f}s.",
                    "max_estimated_duration_seconds",
                )
            )
            continue

        if test.estimated_duration_seconds is not None:
            known_duration_sum += test.estimated_duration_seconds
            any_known_duration = True
        selected.append(test)

    return RegressionSelection(
        selection_mode=selection_mode,
        constraints=cfg,
        selected_tests=selected,
        excluded_tests=excluded,
        estimated_total_duration_seconds=round(known_duration_sum, 4) if any_known_duration else None,
    )
