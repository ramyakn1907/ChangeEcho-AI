import React from 'react';
import { Eye, Info } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { FlakyTestCandidate } from '../../types/models';

export interface FlakyTestAnalysisPanelProps {
  candidates: FlakyTestCandidate[];
  minObservations: number;
  loading?: boolean;
}

const FLAKY_VARIANT: Record<string, BadgeVariant> = {
  POTENTIAL_FLAKY: 'warning',
  NOT_ENOUGH_EVIDENCE: 'neutral',
  NO_FLAKINESS_DETECTED: 'success',
};

export const FlakyTestAnalysisPanel: React.FC<FlakyTestAnalysisPanelProps> = ({
  candidates,
  minObservations,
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
        title={`Flaky Test Candidates (${candidates.length})`}
        subtitle={`Requires at least ${minObservations} completed observations with outcome transitions.`}
      />

      <div className="flex items-start gap-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-300">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
        <span>
          A potential flaky-test candidate indicates alternating pass/fail observations, not
          necessarily a confirmed product defect. Human review is required.
        </span>
      </div>

      {candidates.length === 0 ? (
        <EmptyState
          title="No flaky test candidates identified"
          description="Either tests have consistent outcomes or fewer than the minimum observations exist."
        />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-800">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900/90 text-slate-400">
              <tr>
                <th className="px-3 py-2.5 font-medium">Test</th>
                <th className="px-3 py-2.5 font-medium">Classification</th>
                <th className="px-3 py-2.5 font-medium">Observations</th>
                <th className="px-3 py-2.5 font-medium">Pass / Fail</th>
                <th className="px-3 py-2.5 font-medium">Transitions</th>
                <th className="px-3 py-2.5 font-medium">Confidence</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800 bg-slate-950/60 text-slate-200">
              {candidates.map((c) => (
                <tr key={c.test_identifier}>
                  <td className="px-3 py-2.5">
                    <p className="font-mono font-medium text-white">{c.test_identifier}</p>
                    {c.supporting_execution_ids.length > 0 && (
                      <p className="font-mono text-[11px] text-slate-400">
                        Executions: {c.supporting_execution_ids.join(', ')}
                      </p>
                    )}
                  </td>
                  <td className="px-3 py-2.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge
                        label={c.classification}
                        variant={FLAKY_VARIANT[c.classification] ?? 'neutral'}
                      />
                      {c.human_review_required && (
                        <Eye className="h-3.5 w-3.5 text-amber-300" aria-label="Human review required" />
                      )}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 font-mono">{c.total_completed_observations}</td>
                  <td className="px-3 py-2.5 font-mono">
                    {c.passed_count} / {c.failed_count}
                  </td>
                  <td className="px-3 py-2.5 font-mono">{c.outcome_transition_count}</td>
                  <td className="px-3 py-2.5 font-mono">{c.confidence.toFixed(0)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
};
