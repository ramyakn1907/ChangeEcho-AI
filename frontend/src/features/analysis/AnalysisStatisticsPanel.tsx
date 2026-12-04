import React from 'react';
import { Badge } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { MetricCard } from '../../components/common/MetricCard';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { DiffStatistics } from '../../types/models';

export interface AnalysisStatisticsPanelProps {
  statistics: DiffStatistics | null;
  loading?: boolean;
}

export const AnalysisStatisticsPanel: React.FC<AnalysisStatisticsPanelProps> = ({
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

  if (!statistics) {
    return (
      <Card>
        <EmptyState
          title="Analysis statistics unavailable"
          description="No aggregate change statistics were returned by the backend for this analysis."
        />
      </Card>
    );
  }

  const fileSegments = [
    { label: 'Added', count: statistics.added_files, color: 'bg-emerald-500' },
    { label: 'Modified', count: statistics.modified_files, color: 'bg-amber-500' },
    { label: 'Deleted', count: statistics.deleted_files, color: 'bg-rose-500' },
    { label: 'Renamed', count: statistics.renamed_files, color: 'bg-sky-500' },
    { label: 'Unchanged', count: statistics.unchanged_files, color: 'bg-slate-600' },
  ];

  const totalCategorized = fileSegments.reduce((sum, seg) => sum + seg.count, 0);

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard label="Total Files Scanned" value={statistics.total_files} />
        <MetricCard
          label="Added / Modified"
          value={`${statistics.added_files} / ${statistics.modified_files}`}
          helperText={`${statistics.deleted_files} deleted · ${statistics.renamed_files} renamed`}
        />
        <MetricCard
          label="Lines Changed"
          value={`+${statistics.total_additions} / -${statistics.total_deletions}`}
          helperText={`${statistics.unchanged_files} unchanged files`}
        />
        <MetricCard label="Changed Symbols" value={statistics.total_symbol_changes} />
      </div>

      <Card>
        <SectionHeader
          title="File Change Distribution"
          subtitle="Proportional breakdown of scanned files by detected change type."
        />

        {totalCategorized > 0 ? (
          <div className="mt-4 space-y-3">
            <div className="flex h-3 w-full overflow-hidden rounded-full bg-slate-800">
              {fileSegments.map((seg) =>
                seg.count > 0 ? (
                  <div
                    key={seg.label}
                    className={seg.color}
                    style={{ width: `${(seg.count / totalCategorized) * 100}%` }}
                    title={`${seg.label}: ${seg.count}`}
                  />
                ) : null,
              )}
            </div>
            <div className="flex flex-wrap gap-4 text-xs text-slate-300">
              {fileSegments.map((seg) => (
                <div key={seg.label} className="flex items-center gap-1.5">
                  <span className={`h-2.5 w-2.5 rounded-full ${seg.color}`} />
                  <span>
                    {seg.label}: <strong className="text-white">{seg.count}</strong>
                  </span>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <p className="mt-3 text-xs text-slate-400">
            No file change distribution counts recorded.
          </p>
        )}

        <div className="mt-5 border-t border-slate-800 pt-4">
          <p className="text-xs font-medium uppercase tracking-wide text-slate-400">
            Detected Languages
          </p>
          {statistics.languages.length > 0 ? (
            <div className="mt-2 flex flex-wrap gap-2">
              {statistics.languages.map((lang) => (
                <Badge key={lang} label={lang} variant="info" />
              ))}
            </div>
          ) : (
            <p className="mt-1.5 text-xs text-slate-400">No language metadata reported.</p>
          )}
        </div>
      </Card>
    </div>
  );
};
