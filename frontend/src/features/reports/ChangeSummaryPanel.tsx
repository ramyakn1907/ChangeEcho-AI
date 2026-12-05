import React from 'react';
import { Badge } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { MetricCard } from '../../components/common/MetricCard';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState } from '../../components/feedback/FeedbackStates';
import type { ConsolidatedAnalysisReport } from '../../types/models';

export interface ChangeSummaryPanelProps {
  report: ConsolidatedAnalysisReport;
}

export const ChangeSummaryPanel: React.FC<ChangeSummaryPanelProps> = ({ report }) => {
  const stats = report.diffAnalysis?.statistics ?? report.completeAnalysis?.change_statistics;
  const files = report.diffAnalysis?.files ?? report.completeAnalysis?.changed_files ?? [];
  const graphStats = report.completeAnalysis?.graph_statistics;

  if (!stats) {
    return (
      <Card>
        <EmptyState
          title="Change summary unavailable"
          description="No diff statistics were returned for this analysis."
        />
      </Card>
    );
  }

  return (
    <Card className="space-y-4">
      <SectionHeader
        title="Change & Dependency Summary"
        subtitle="File modifications, AST symbol changes, and dependency graph footprint."
      />

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <MetricCard label="Added Files" value={stats.added_files} />
        <MetricCard label="Modified Files" value={stats.modified_files} />
        <MetricCard label="Deleted Files" value={stats.deleted_files} />
        <MetricCard label="Renamed Files" value={stats.renamed_files} />
        <MetricCard
          label="Graph Nodes"
          value={graphStats ? graphStats.total_nodes : null}
          unavailable={!graphStats}
        />
      </div>

      {files.length > 0 && (
        <div className="space-y-2 border-t border-slate-800 pt-3">
          <p className="text-xs font-medium uppercase text-slate-400">
            Key Changed Locations ({Math.min(files.length, 6)} of {files.length})
          </p>
          <ul className="space-y-1.5 text-xs">
            {files.slice(0, 6).map((f) => (
              <li
                key={f.file_path}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2"
              >
                <span className="font-mono text-slate-200">{f.file_path}</span>
                <div className="flex items-center gap-2">
                  <span className="font-mono text-emerald-400">+{f.added_lines}</span>
                  <span className="font-mono text-rose-400">-{f.deleted_lines}</span>
                  <Badge label={f.change_type} variant="info" />
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
};
