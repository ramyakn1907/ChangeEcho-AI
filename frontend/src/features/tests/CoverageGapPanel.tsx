import React, { useMemo, useState } from 'react';
import { AlertTriangle, Eye, Info } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { CoverageGap, TestDiscoverySummary } from '../../types/models';

export interface CoverageGapPanelProps {
  gaps: CoverageGap[];
  summary: TestDiscoverySummary | null;
  loading?: boolean;
}

const PRIORITY_VARIANT: Record<string, BadgeVariant> = {
  CRITICAL: 'error',
  HIGH: 'error',
  MEDIUM: 'warning',
  LOW: 'info',
};

export const CoverageGapPanel: React.FC<CoverageGapPanelProps> = ({
  gaps,
  summary,
  loading = false,
}) => {
  const [categoryFilter, setCategoryFilter] = useState('all');
  const [priorityFilter, setPriorityFilter] = useState('all');

  const availableCategories = useMemo(() => {
    const set = new Set<string>();
    gaps.forEach((g) => set.add(g.category));
    return Array.from(set).sort();
  }, [gaps]);

  const filtered = useMemo(
    () =>
      gaps.filter((g) => {
        if (categoryFilter !== 'all' && g.category !== categoryFilter) return false;
        if (priorityFilter !== 'all' && g.priority.toUpperCase() !== priorityFilter) return false;
        return true;
      }),
    [gaps, categoryFilter, priorityFilter],
  );

  if (loading) {
    return (
      <Card>
        <SkeletonLoader lines={5} />
      </Card>
    );
  }

  return (
    <Card className="space-y-4">
      <SectionHeader
        title={`Coverage Gaps (${gaps.length})`}
        subtitle="Changed or impacted components lacking sufficient discovered or verified test coverage."
      />

      <div className="flex items-start gap-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-300">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
        <span>
          {summary?.coverage_status_note ??
            'When no coverage report is ingested, measured coverage is UNKNOWN / unverified and is never reported as 0%.'}
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-2 border-t border-slate-800 pt-3">
        <select
          aria-label="Filter coverage gaps by category"
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
        >
          <option value="all">All Gap Categories</option>
          {availableCategories.map((cat) => (
            <option key={cat} value={cat}>
              {cat}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter coverage gaps by priority"
          value={priorityFilter}
          onChange={(e) => setPriorityFilter(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
        >
          <option value="all">All Priorities</option>
          <option value="CRITICAL">CRITICAL</option>
          <option value="HIGH">HIGH</option>
          <option value="MEDIUM">MEDIUM</option>
          <option value="LOW">LOW</option>
        </select>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title="No coverage gaps found"
          description="No coverage gaps match the current filters or have been detected yet."
        />
      ) : (
        <div className="space-y-3">
          {filtered.map((gap) => (
            <div
              key={gap.gap_id}
              className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 text-xs"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <AlertTriangle className="h-4 w-4 text-amber-400" />
                    <span className="font-mono font-semibold text-white">{gap.component_file}</span>
                    {gap.component_symbol && (
                      <span className="font-mono text-slate-400">· {gap.component_symbol}</span>
                    )}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Badge label={gap.category} variant="warning" />
                  <Badge
                    label={gap.priority}
                    variant={PRIORITY_VARIANT[gap.priority.toUpperCase()] ?? 'neutral'}
                  />
                  <Badge
                    label={
                      gap.measured_coverage_available && gap.measured_coverage_percent != null
                        ? `Measured: ${gap.measured_coverage_percent.toFixed(1)}%`
                        : 'Coverage: UNKNOWN'
                    }
                    variant={gap.measured_coverage_available ? 'info' : 'neutral'}
                  />
                  {gap.human_review_required && (
                    <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/30 bg-amber-500/15 px-2.5 py-0.5 text-xs font-medium text-amber-200">
                      <Eye className="h-3 w-3" />
                      Human Review
                    </span>
                  )}
                </div>
              </div>

              <p className="mt-2 text-slate-200">{gap.description}</p>
              {gap.related_discovered_tests.length > 0 && (
                <p className="mt-1.5 font-mono text-[11px] text-slate-400">
                  Related tests: {gap.related_discovered_tests.join(', ')}
                </p>
              )}
            </div>
          ))}
        </div>
      )}
    </Card>
  );
};
