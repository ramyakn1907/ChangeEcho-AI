import React from 'react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type {
  ExecutionAnalyticsSummary,
  ExecutionDurationMetric,
  ExecutionTrend,
} from '../../types/models';

export interface ExecutionTrendChartsProps {
  summary: ExecutionAnalyticsSummary | null;
  trend: ExecutionTrend | null;
  durationMetrics?: ExecutionDurationMetric | null;
  loading?: boolean;
}

const TREND_VARIANT: Record<string, BadgeVariant> = {
  INCREASING: 'error',
  DECREASING: 'success',
  STABLE: 'info',
  INSUFFICIENT_DATA: 'neutral',
};

export const ExecutionTrendCharts: React.FC<ExecutionTrendChartsProps> = ({
  summary,
  trend,
  durationMetrics,
  loading = false,
}) => {
  if (loading) {
    return (
      <Card>
        <SkeletonLoader lines={5} />
      </Card>
    );
  }

  if (!summary && !trend) {
    return (
      <Card>
        <EmptyState
          title="Execution trends unavailable"
          description="Select a repository with historical test executions to view pass/fail and duration trends."
        />
      </Card>
    );
  }

  const totalCategorized = summary
    ? summary.passed_executions +
      summary.failed_executions +
      summary.skipped_executions +
      summary.cancelled_executions
    : 0;

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
      <Card className="space-y-4">
        <div className="flex items-center justify-between gap-2">
          <SectionHeader
            title="Outcome Distribution & Failure Trend"
            subtitle={trend?.rationale ?? 'Historical pass, fail, skip, and cancel breakdown.'}
          />
          {trend && (
            <Badge label={trend.trend} variant={TREND_VARIANT[trend.trend] ?? 'neutral'} />
          )}
        </div>

        {summary && totalCategorized > 0 ? (
          <div className="space-y-3">
            <div
              role="img"
              aria-label="Execution outcome distribution bar"
              className="flex h-4 w-full overflow-hidden rounded-full bg-slate-800"
            >
              {[
                { label: 'Passed', value: summary.passed_executions, color: 'bg-emerald-500' },
                { label: 'Failed', value: summary.failed_executions, color: 'bg-rose-500' },
                { label: 'Skipped', value: summary.skipped_executions, color: 'bg-amber-500' },
                { label: 'Cancelled', value: summary.cancelled_executions, color: 'bg-slate-500' },
              ].map((seg) =>
                seg.value > 0 ? (
                  <div
                    key={seg.label}
                    className={seg.color}
                    style={{ width: `${(seg.value / totalCategorized) * 100}%` }}
                    title={`${seg.label}: ${seg.value}`}
                  />
                ) : null,
              )}
            </div>
            <div className="flex flex-wrap gap-4 text-xs text-slate-300">
              <span>Passed: {summary.passed_executions}</span>
              <span>Failed: {summary.failed_executions}</span>
              <span>Skipped: {summary.skipped_executions}</span>
              <span>Cancelled: {summary.cancelled_executions}</span>
            </div>
          </div>
        ) : (
          <EmptyState
            title="No outcome trend points"
            description="Insufficient execution records to render outcome distribution."
          />
        )}

        {trend && trend.bucket_points.length > 0 && (
          <div className="space-y-2 border-t border-slate-800 pt-3">
            <p className="text-xs font-medium uppercase text-slate-400">
              Time-Ordered Buckets ({trend.bucket_points.length})
            </p>
            <div className="flex items-end gap-2 overflow-x-auto pb-1">
              {trend.bucket_points.map((pt, idx) => {
                const rate = typeof pt.failure_rate === 'number' ? pt.failure_rate : null;
                const label = String(pt.label ?? pt.bucket ?? pt.timestamp ?? `#${idx + 1}`);
                return (
                  <div key={label} className="flex min-w-[56px] flex-col items-center gap-1 text-[10px]">
                    <div className="flex h-20 w-8 items-end rounded bg-slate-950 p-0.5">
                      {rate !== null ? (
                        <div
                          className="w-full rounded bg-rose-500/80"
                          style={{ height: `${Math.min(100, Math.max(4, rate))}%` }}
                          title={`${label}: ${rate.toFixed(1)}% failure rate`}
                        />
                      ) : (
                        <div className="w-full text-center text-[9px] text-slate-500">N/A</div>
                      )}
                    </div>
                    <span className="max-w-[64px] truncate text-slate-400">{label}</span>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </Card>

      <Card className="space-y-4">
        <div className="flex items-center justify-between gap-2">
          <SectionHeader
            title="Execution Duration Statistics"
            subtitle="Observed durations excluding missing or incomplete timing records."
          />
          {durationMetrics && (
            <Badge
              label={durationMetrics.duration_trend}
              variant={TREND_VARIANT[durationMetrics.duration_trend] ?? 'neutral'}
            />
          )}
        </div>

        {!durationMetrics || durationMetrics.sample_size === 0 ? (
          <EmptyState
            title="Duration metrics unavailable"
            description="No completed executions with valid duration measurements were found."
          />
        ) : (
          <dl className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-3">
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
              <dt className="uppercase text-slate-400">Mean</dt>
              <dd className="mt-1 font-mono text-sm font-semibold text-white">
                {durationMetrics.mean_duration_seconds != null
                  ? `${durationMetrics.mean_duration_seconds.toFixed(2)}s`
                  : 'Unavailable'}
              </dd>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
              <dt className="uppercase text-slate-400">Median</dt>
              <dd className="mt-1 font-mono text-sm font-semibold text-white">
                {durationMetrics.median_duration_seconds != null
                  ? `${durationMetrics.median_duration_seconds.toFixed(2)}s`
                  : 'Unavailable'}
              </dd>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
              <dt className="uppercase text-slate-400">Min / Max</dt>
              <dd className="mt-1 font-mono text-slate-200">
                {durationMetrics.min_duration_seconds != null &&
                durationMetrics.max_duration_seconds != null
                  ? `${durationMetrics.min_duration_seconds.toFixed(2)}s / ${durationMetrics.max_duration_seconds.toFixed(2)}s`
                  : 'Unavailable'}
              </dd>
            </div>
          </dl>
        )}
      </Card>
    </div>
  );
};
