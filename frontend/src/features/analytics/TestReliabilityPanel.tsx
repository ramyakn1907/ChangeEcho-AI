import React from 'react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { TestReliabilityMetric } from '../../types/models';

export interface TestReliabilityPanelProps {
  metrics: TestReliabilityMetric[];
  loading?: boolean;
}

const RELIABILITY_VARIANT: Record<string, BadgeVariant> = {
  RELIABLE: 'success',
  MOSTLY_RELIABLE: 'info',
  UNSTABLE: 'error',
  INSUFFICIENT_DATA: 'neutral',
};

export const TestReliabilityPanel: React.FC<TestReliabilityPanelProps> = ({
  metrics,
  loading = false,
}) => {
  if (loading) {
    return (
      <Card>
        <SkeletonLoader lines={4} />
      </Card>
    );
  }

  return (
    <Card className="space-y-4">
      <SectionHeader
        title={`Test Reliability Metrics (${metrics.length})`}
        subtitle="Backend-computed reliability scores and stability classifications per unique test."
      />

      {metrics.length === 0 ? (
        <EmptyState
          title="No reliability metrics available"
          description="Insufficient test observations exist to compute per-test reliability."
        />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-800">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900/90 text-slate-400">
              <tr>
                <th className="px-3 py-2.5 font-medium">Test</th>
                <th className="px-3 py-2.5 font-medium">Category</th>
                <th className="px-3 py-2.5 font-medium">Reliability Score</th>
                <th className="px-3 py-2.5 font-medium">Pass Rate</th>
                <th className="px-3 py-2.5 font-medium">Observations</th>
                <th className="px-3 py-2.5 font-medium">Confidence</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800 bg-slate-950/60 text-slate-200">
              {metrics.map((m) => (
                <tr key={m.test_identifier}>
                  <td className="px-3 py-2.5">
                    <p className="font-mono font-medium text-white">{m.test_identifier}</p>
                    {m.rationale && <p className="text-[11px] text-slate-400">{m.rationale}</p>}
                  </td>
                  <td className="px-3 py-2.5">
                    <Badge
                      label={m.reliability_category}
                      variant={RELIABILITY_VARIANT[m.reliability_category] ?? 'neutral'}
                    />
                  </td>
                  <td className="px-3 py-2.5 font-mono font-semibold text-white">
                    {m.reliability_score != null ? `${m.reliability_score.toFixed(1)}` : 'Unavailable'}
                  </td>
                  <td className="px-3 py-2.5 font-mono">
                    {m.pass_rate != null ? `${m.pass_rate.toFixed(1)}%` : 'Unavailable'}
                  </td>
                  <td className="px-3 py-2.5 font-mono">
                    {m.total_observations} ({m.passed_count}P / {m.failed_count}F / {m.skipped_count}S)
                  </td>
                  <td className="px-3 py-2.5 font-mono">{m.confidence_score.toFixed(0)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
};
