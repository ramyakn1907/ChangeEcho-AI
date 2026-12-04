import React from 'react';
import { MetricCard } from '../../components/common/MetricCard';
import type {
  CoverageGap,
  RegressionPlan,
  TestDiscoverySummary,
  TestStrategy,
} from '../../types/models';

export interface TestIntelligenceSummaryProps {
  strategy: TestStrategy | null;
  discoverySummary: TestDiscoverySummary | null;
  coverageGaps: CoverageGap[] | null;
  regressionPlan: RegressionPlan | null;
}

export const TestIntelligenceSummary: React.FC<TestIntelligenceSummaryProps> = ({
  strategy,
  discoverySummary,
  coverageGaps,
  regressionPlan,
}) => {
  const mappedCount =
    discoverySummary != null
      ? discoverySummary.direct_mappings_count + discoverySummary.indirect_mappings_count
      : null;

  const criticalHighCount =
    regressionPlan != null
      ? (regressionPlan.summary.tests_by_priority_category.CRITICAL ?? 0) +
        (regressionPlan.summary.tests_by_priority_category.HIGH ?? 0)
      : null;

  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <MetricCard
        label="Recommended Tests"
        value={strategy ? strategy.strategy_summary.total_recommendations : null}
        unavailable={!strategy}
        helperText={
          strategy
            ? `${strategy.strategy_summary.human_review_required_count} require human review`
            : 'Run Test Strategy Agent'
        }
      />
      <MetricCard
        label="Discovered Tests"
        value={discoverySummary ? discoverySummary.total_discovered_tests : null}
        unavailable={!discoverySummary}
        helperText={
          discoverySummary
            ? `${mappedCount} mapped · ${discoverySummary.unmapped_tests_count} unmapped`
            : 'Run Test Discovery'
        }
      />
      <MetricCard
        label="Coverage Gaps"
        value={coverageGaps ? coverageGaps.length : null}
        unavailable={!coverageGaps}
        helperText={
          discoverySummary
            ? discoverySummary.measured_coverage_available
              ? 'Measured coverage ingested'
              : 'Measured coverage: UNKNOWN'
            : undefined
        }
      />
      <MetricCard
        label="Regression Selected"
        value={regressionPlan ? regressionPlan.summary.total_selected_tests : null}
        unavailable={!regressionPlan}
        helperText={
          regressionPlan
            ? `${criticalHighCount} critical/high priority · ${regressionPlan.summary.total_excluded_tests} excluded`
            : 'Create a regression plan'
        }
      />
    </div>
  );
};
