import React from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, Network } from 'lucide-react';
import { Badge } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { MetricCard } from '../../components/common/MetricCard';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { DependencyImpactReport } from '../../types/models';

export interface DependencyImpactPanelProps {
  analysisId: number;
  report: DependencyImpactReport | null;
  loading?: boolean;
}

export const DependencyImpactPanel: React.FC<DependencyImpactPanelProps> = ({
  analysisId,
  report,
  loading = false,
}) => {
  if (loading) {
    return (
      <Card>
        <SkeletonLoader lines={5} />
      </Card>
    );
  }

  if (!report) {
    return (
      <Card>
        <EmptyState
          title="Dependency impact agent output unavailable"
          description="No completed Dependency & Impact Reasoning Agent execution was found for this analysis."
        />
      </Card>
    );
  }

  const { output } = report;
  const isFallback = output.analysis_mode === 'deterministic_fallback';

  return (
    <div className="space-y-4">
      <Card className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <SectionHeader
            title="Dependency & Impact Reasoning Agent"
            subtitle={output.executive_summary}
          />
          <div className="flex items-center gap-2">
            <Badge
              label={isFallback ? 'Deterministic Fallback' : 'AI-Assisted'}
              variant={isFallback ? 'warning' : 'info'}
            />
            <Link
              to={`/analysis/${analysisId}/dependencies`}
              className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-600/20 px-3 py-1.5 text-xs font-medium text-indigo-200 hover:bg-indigo-600/30"
            >
              <Network className="h-3.5 w-3.5" />
              Open Dependency Graph
            </Link>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <MetricCard
            label="Direct Dependents"
            value={output.blast_radius_summary.direct_dependents_count}
          />
          <MetricCard
            label="Transitive Dependents"
            value={output.blast_radius_summary.transitive_dependents_count}
          />
          <MetricCard
            label="Impacted Files"
            value={output.blast_radius_summary.impacted_files_count}
            helperText={`${output.blast_radius_summary.impacted_symbols_count} symbols`}
          />
          <MetricCard
            label="Unresolved Dependencies"
            value={output.blast_radius_summary.unresolved_dependencies_count}
          />
        </div>
      </Card>

      <Card className="space-y-3">
        <SectionHeader
          title={`Prioritized Impacted Components (${output.direct_dependents.length + output.transitive_dependents.length})`}
          subtitle="Comparing deterministic impact scores with agent priority scores."
        />

        {output.direct_dependents.length === 0 && output.transitive_dependents.length === 0 ? (
          <EmptyState
            title="No downstream dependents reported"
            description="The dependency impact agent did not identify downstream dependents."
          />
        ) : (
          <div className="overflow-x-auto rounded-lg border border-slate-800">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-900/90 text-slate-400">
                <tr>
                  <th className="px-3 py-2.5 font-medium">Component</th>
                  <th className="px-3 py-2.5 font-medium">Impact Type</th>
                  <th className="px-3 py-2.5 font-medium">Distinct Paths</th>
                  <th className="px-3 py-2.5 font-medium">Existing Score</th>
                  <th className="px-3 py-2.5 font-medium">Agent Priority</th>
                  <th className="px-3 py-2.5 font-medium">Resolution</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800 bg-slate-950/60 text-slate-200">
                {[...output.direct_dependents, ...output.transitive_dependents].map((comp) => (
                  <tr key={comp.node_id} className="hover:bg-slate-900/60">
                    <td className="px-3 py-2.5">
                      <p className="font-medium text-white">{comp.name}</p>
                      <p className="font-mono text-[11px] text-slate-400">
                        {comp.file_path ?? comp.qualified_name}
                      </p>
                    </td>
                    <td className="px-3 py-2.5">
                      <Badge
                        label={comp.impact_type}
                        variant={comp.impact_type === 'direct' ? 'info' : 'neutral'}
                      />
                    </td>
                    <td className="px-3 py-2.5 font-mono">{comp.distinct_paths_count}</td>
                    <td className="px-3 py-2.5 font-mono">
                      {comp.existing_impact_score != null
                        ? comp.existing_impact_score.toFixed(1)
                        : 'Unavailable'}
                    </td>
                    <td className="px-3 py-2.5 font-mono font-semibold text-indigo-300">
                      {comp.priority_score.toFixed(1)}
                    </td>
                    <td className="px-3 py-2.5">
                      {comp.resolution_status === 'resolved' ? (
                        <Badge label="resolved" variant="success" />
                      ) : (
                        <span className="inline-flex items-center gap-1 text-amber-300">
                          <AlertTriangle className="h-3.5 w-3.5" />
                          {comp.resolution_status} (unconfirmed)
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
};
