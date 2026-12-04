import React from 'react';
import { Badge } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { MetricCard } from '../../components/common/MetricCard';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { GraphStatistics } from '../../types/models';

export interface GraphStatisticsPanelProps {
  statistics: GraphStatistics | null;
  loading?: boolean;
}

export const GraphStatisticsPanel: React.FC<GraphStatisticsPanelProps> = ({
  statistics,
  loading = false,
}) => {
  if (loading) {
    return (
      <Card>
        <SkeletonLoader lines={3} />
      </Card>
    );
  }

  if (!statistics) {
    return (
      <Card>
        <EmptyState
          title="Graph statistics unavailable"
          description="Build or load the dependency graph to inspect node and relationship metrics."
        />
      </Card>
    );
  }

  const nodeTypeEntries = Object.entries(statistics.nodes_by_type ?? {});
  const edgeTypeEntries = Object.entries(statistics.edges_by_relationship ?? {});

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Total Nodes"
          value={statistics.total_nodes}
          helperText={`${statistics.files_analyzed} files · ${statistics.modules} modules`}
        />
        <MetricCard
          label="Total Edges"
          value={statistics.total_edges}
          helperText={`${statistics.unresolved_relationships} unresolved`}
        />
        <MetricCard
          label="Circular Dependencies"
          value={statistics.circular_dependency_count}
          helperText={`${statistics.connected_components} connected components`}
        />
        <MetricCard
          label="Graph Density"
          value={Number(statistics.graph_density).toFixed(4)}
          helperText={`${statistics.functions} functions · ${statistics.classes} classes`}
        />
      </div>

      <Card>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div>
            <p className="text-xs font-medium uppercase tracking-wide text-slate-400">
              Nodes by Type
            </p>
            {nodeTypeEntries.length > 0 ? (
              <div className="mt-2 flex flex-wrap gap-2">
                {nodeTypeEntries.map(([type, count]) => (
                  <Badge key={type} label={`${type}: ${count}`} variant="info" />
                ))}
              </div>
            ) : (
              <p className="mt-1.5 text-xs text-slate-500">Unavailable</p>
            )}
          </div>

          <div>
            <p className="text-xs font-medium uppercase tracking-wide text-slate-400">
              Relationships by Type
            </p>
            {edgeTypeEntries.length > 0 ? (
              <div className="mt-2 flex flex-wrap gap-2">
                {edgeTypeEntries.map(([rel, count]) => (
                  <Badge key={rel} label={`${rel}: ${count}`} variant="neutral" />
                ))}
              </div>
            ) : (
              <p className="mt-1.5 text-xs text-slate-500">Unavailable</p>
            )}
          </div>
        </div>
      </Card>
    </div>
  );
};
