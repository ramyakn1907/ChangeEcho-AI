import React from 'react';
import { RefreshCw } from 'lucide-react';
import { Badge } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState } from '../../components/feedback/FeedbackStates';
import type { CircularDependency } from '../../types/models';

export interface GraphCyclesPanelProps {
  cycles: CircularDependency[];
  onSelectNode: (nodeId: string) => void;
}

export const GraphCyclesPanel: React.FC<GraphCyclesPanelProps> = ({ cycles, onSelectNode }) => (
  <Card>
    <SectionHeader
      title={`Circular Dependencies (${cycles.length})`}
      subtitle="Strongly connected import cycles detected by NetworkX."
    />

    {cycles.length === 0 ? (
      <div className="mt-4">
        <EmptyState
          title="No circular dependencies detected"
          description="The analyzed dependency graph does not contain any import cycles."
        />
      </div>
    ) : (
      <div className="mt-4 space-y-3">
        {cycles.map((cycle, index) => (
          <div
            key={`${cycle.node_ids.join('->')}-${index}`}
            className="rounded-lg border border-rose-500/30 bg-rose-500/5 p-3"
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-semibold text-rose-200">
                <RefreshCw className="h-3.5 w-3.5 text-rose-400" />
                <span>Cycle #{index + 1}</span>
              </div>
              <Badge label={`Length: ${cycle.cycle_length}`} variant="error" />
            </div>

            <div className="mt-2.5 flex flex-wrap items-center gap-2">
              {(cycle.nodes.length > 0
                ? cycle.nodes
                : cycle.node_ids.map((id) => ({ node_id: id, name: id, file_path: null }))
              ).map((node) => (
                <button
                  key={node.node_id}
                  type="button"
                  onClick={() => onSelectNode(node.node_id)}
                  className="rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1 text-left text-xs text-slate-200 hover:border-indigo-400 hover:text-white"
                  title={node.file_path ?? node.node_id}
                >
                  <span className="font-medium">{node.name}</span>
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
    )}
  </Card>
);
