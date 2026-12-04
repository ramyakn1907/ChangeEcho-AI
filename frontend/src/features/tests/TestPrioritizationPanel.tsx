import React, { useMemo, useState } from 'react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { PrioritizedTest } from '../../types/models';

export interface TestPrioritizationPanelProps {
  tests: PrioritizedTest[];
  loading?: boolean;
}

const CATEGORY_VARIANT: Record<string, BadgeVariant> = {
  CRITICAL: 'error',
  HIGH: 'error',
  MEDIUM: 'warning',
  LOW: 'info',
  NOT_SELECTED: 'neutral',
};

export const TestPrioritizationPanel: React.FC<TestPrioritizationPanelProps> = ({
  tests,
  loading = false,
}) => {
  const [categoryFilter, setCategoryFilter] = useState('all');
  const [frameworkFilter, setFrameworkFilter] = useState('all');
  const [sourceFilter, setSourceFilter] = useState('all');
  const [previouslyFailingOnly, setPreviouslyFailingOnly] = useState(false);

  const availableFrameworks = useMemo(() => {
    const set = new Set<string>();
    tests.forEach((t) => set.add(t.test_framework));
    return Array.from(set).sort();
  }, [tests]);

  const filtered = useMemo(
    () =>
      tests.filter((t) => {
        if (categoryFilter !== 'all' && t.priority_category !== categoryFilter) return false;
        if (frameworkFilter !== 'all' && t.test_framework !== frameworkFilter) return false;
        if (sourceFilter !== 'all' && t.test_source !== sourceFilter) return false;
        if (previouslyFailingOnly && t.previous_execution_status !== 'failed') return false;
        return true;
      }),
    [tests, categoryFilter, frameworkFilter, sourceFilter, previouslyFailingOnly],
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
        title={`Prioritized Tests (${tests.length})`}
        subtitle="Backend-computed priority scores and selection reasons. Scores are never recalculated in the frontend."
      />

      <div className="flex flex-wrap items-center gap-2 border-t border-slate-800 pt-3">
        <select
          aria-label="Filter prioritized tests by priority category"
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
        >
          <option value="all">All Priorities</option>
          <option value="CRITICAL">CRITICAL</option>
          <option value="HIGH">HIGH</option>
          <option value="MEDIUM">MEDIUM</option>
          <option value="LOW">LOW</option>
          <option value="NOT_SELECTED">NOT_SELECTED</option>
        </select>

        <select
          aria-label="Filter prioritized tests by framework"
          value={frameworkFilter}
          onChange={(e) => setFrameworkFilter(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
        >
          <option value="all">All Frameworks</option>
          {availableFrameworks.map((fw) => (
            <option key={fw} value={fw}>
              {fw}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter prioritized tests by source"
          value={sourceFilter}
          onChange={(e) => setSourceFilter(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
        >
          <option value="all">Generated &amp; Existing</option>
          <option value="discovered">Existing (discovered)</option>
          <option value="generated">Generated</option>
          <option value="manual">Manual</option>
        </select>

        <label className="flex items-center gap-1.5 text-xs text-slate-300">
          <input
            type="checkbox"
            checked={previouslyFailingOnly}
            onChange={(e) => setPreviouslyFailingOnly(e.target.checked)}
            className="h-3.5 w-3.5 rounded border-slate-700 bg-slate-950 text-indigo-500"
          />
          Previously Failing Only
        </label>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title="No prioritized tests available"
          description="Create a regression plan or adjust your priority and framework filters."
        />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-800">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900/90 text-slate-400">
              <tr>
                <th className="px-3 py-2.5 font-medium">Test</th>
                <th className="px-3 py-2.5 font-medium">Source</th>
                <th className="px-3 py-2.5 font-medium">Changed Files</th>
                <th className="px-3 py-2.5 font-medium">Score</th>
                <th className="px-3 py-2.5 font-medium">Priority</th>
                <th className="px-3 py-2.5 font-medium">Previous Run</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800 bg-slate-950/60 text-slate-200">
              {filtered.map((t) => (
                <tr key={t.test_identifier}>
                  <td className="px-3 py-2.5">
                    <p className="font-mono font-medium text-white">{t.test_name}</p>
                    {t.test_file_path && (
                      <p className="font-mono text-[11px] text-slate-400">{t.test_file_path}</p>
                    )}
                  </td>
                  <td className="px-3 py-2.5">
                    <Badge label={`${t.test_source} · ${t.test_framework}`} variant="info" />
                  </td>
                  <td className="px-3 py-2.5 font-mono text-[11px] text-slate-300">
                    {t.related_changed_files.join(', ') || '—'}
                  </td>
                  <td className="px-3 py-2.5 font-mono font-semibold text-white">
                    {t.priority_score.toFixed(1)}
                  </td>
                  <td className="px-3 py-2.5">
                    <Badge
                      label={t.priority_category}
                      variant={CATEGORY_VARIANT[t.priority_category] ?? 'neutral'}
                    />
                  </td>
                  <td className="px-3 py-2.5">
                    <Badge
                      label={t.previous_execution_status ?? 'none'}
                      variant={t.previous_execution_status === 'failed' ? 'error' : 'neutral'}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
};
