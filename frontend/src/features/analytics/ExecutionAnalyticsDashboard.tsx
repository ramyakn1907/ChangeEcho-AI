import React from 'react';
import { Info } from 'lucide-react';
import { Card } from '../../components/common/Card';
import { MetricCard } from '../../components/common/MetricCard';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { ExecutionAnalytics } from '../../types/models';

export interface ExecutionAnalyticsDashboardProps {
  analytics: ExecutionAnalytics | null;
  loading?: boolean;
}

export const ExecutionAnalyticsDashboard: React.FC<ExecutionAnalyticsDashboardProps> = ({
  analytics,
  loading = false,
}) => {
  if (loading) {
    return (
      <Card>
        <SkeletonLoader lines={4} />
      </Card>
    );
  }

  if (!analytics || !analytics.summary.data_available) {
    return (
      <Card>
        <EmptyState
          title="Insufficient historical execution data"
          description={
            analytics?.executive_summary ??
            'No completed test executions exist for the selected repository and time window.'
          }
        />
      </Card>
    );
  }

  const { summary } = analytics;
  const flakyCount = analytics.flaky_test_candidates.filter(
    (c) => c.classification === 'POTENTIAL_FLAKY',
  ).length;
  const regressionCount = analytics.regression_patterns?.length ?? 0;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Total Executions"
          value={summary.total_executions}
          helperText={`${summary.unique_tests_count} unique tests · ${summary.sample_size} observations`}
        />
        <MetricCard
          label="Pass Rate"
          value={summary.pass_rate != null ? `${summary.pass_rate.toFixed(1)}%` : null}
          unavailable={summary.pass_rate == null}
          helperText={`${summary.passed_executions} passed · ${summary.failed_executions} failed · ${summary.skipped_executions} skipped`}
        />
        <MetricCard
          label="Avg Duration"
          value={
            summary.average_duration_seconds != null
              ? `${summary.average_duration_seconds.toFixed(2)}s`
              : null
          }
          unavailable={summary.average_duration_seconds == null}
          helperText={
            summary.median_duration_seconds != null
              ? `Median: ${summary.median_duration_seconds.toFixed(2)}s (n=${summary.duration_sample_size})`
              : 'No duration measurements'
          }
        />
        <MetricCard
          label="Flaky / Regressions"
          value={`${flakyCount} / ${regressionCount}`}
          helperText="Potential flaky candidates / correlated patterns"
        />
      </div>

      {summary.pass_rate_note && (
        <div className="flex items-start gap-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-300">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
          <span>{summary.pass_rate_note}</span>
        </div>
      )}
    </div>
  );
};
