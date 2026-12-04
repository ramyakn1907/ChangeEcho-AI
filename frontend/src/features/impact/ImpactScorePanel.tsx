import React from 'react';
import { Info } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { MetricCard } from '../../components/common/MetricCard';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { ImpactStatistics } from '../../types/models';

export interface ImpactScorePanelProps {
  statistics: ImpactStatistics | null;
  loading?: boolean;
}

const SEVERITY_ORDER = ['critical', 'high', 'medium', 'low', 'informational'] as const;

const SEVERITY_BAR_COLORS: Record<string, string> = {
  critical: 'bg-rose-500',
  high: 'bg-orange-500',
  medium: 'bg-amber-500',
  low: 'bg-sky-500',
  informational: 'bg-slate-500',
};

const SEVERITY_BADGE_VARIANTS: Record<string, BadgeVariant> = {
  critical: 'error',
  high: 'error',
  medium: 'warning',
  low: 'info',
  informational: 'neutral',
};

export const ImpactScorePanel: React.FC<ImpactScorePanelProps> = ({
  statistics,
  loading = false,
}) => {
  if (loading) {
    return (
      <Card>
        <SkeletonLoader lines={4} />
      </Card>
    );
  }

  if (!statistics || statistics.total_impacted_components === 0) {
    return (
      <Card>
        <EmptyState
          title="No impact score statistics available"
          description="Run impact analysis to compute blast-radius scores and severity distributions."
        />
      </Card>
    );
  }

  const totalSeverityCount = SEVERITY_ORDER.reduce(
    (sum, sev) => sum + (statistics.findings_by_severity[sev] ?? 0),
    0,
  );

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Impacted Components"
          value={statistics.total_impacted_components}
          helperText={`${statistics.direct_impacts} direct · ${statistics.indirect_impacts} indirect`}
        />
        <MetricCard
          label="Average Impact Score"
          value={statistics.average_impact_score.toFixed(1)}
          helperText={`Highest: ${statistics.highest_impact_score.toFixed(1)}`}
        />
        <MetricCard
          label="Max Dependency Depth"
          value={statistics.maximum_dependency_depth}
          helperText={`${statistics.resolved_relationships} resolved · ${statistics.unresolved_relationships} unresolved`}
        />
        <MetricCard
          label="Incomplete Evidence"
          value={statistics.findings_with_incomplete_evidence}
          helperText="Findings with partial or weak evidence"
        />
      </div>

      <Card>
        <SectionHeader
          title="Impact Severity Distribution"
          subtitle="Breakdown of persisted impact findings by backend severity tier."
        />

        {totalSeverityCount > 0 && (
          <div className="mt-4 space-y-3">
            <div className="flex h-3 w-full overflow-hidden rounded-full bg-slate-800">
              {SEVERITY_ORDER.map((sev) => {
                const count = statistics.findings_by_severity[sev] ?? 0;
                if (count === 0) return null;
                return (
                  <div
                    key={sev}
                    className={SEVERITY_BAR_COLORS[sev]}
                    style={{ width: `${(count / totalSeverityCount) * 100}%` }}
                    title={`${sev}: ${count}`}
                  />
                );
              })}
            </div>
            <div className="flex flex-wrap gap-2">
              {SEVERITY_ORDER.map((sev) => (
                <Badge
                  key={sev}
                  label={`${sev}: ${statistics.findings_by_severity[sev] ?? 0}`}
                  variant={SEVERITY_BADGE_VARIANTS[sev]}
                />
              ))}
            </div>
          </div>
        )}

        <div className="mt-4 flex items-start gap-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-300">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
          <span>
            Impact scores (0–100) represent heuristic blast-radius magnitude based on dependency
            distance, symbol centrality, and change type. They are not measured failure
            probabilities.
          </span>
        </div>
      </Card>
    </div>
  );
};
