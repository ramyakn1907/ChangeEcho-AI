import React, { useMemo, useState } from 'react';
import { Eye, Info } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { TestStrategy } from '../../types/models';

export interface TestStrategyPanelProps {
  strategy: TestStrategy | null;
  loading?: boolean;
}

const PRIORITY_VARIANT: Record<string, BadgeVariant> = {
  CRITICAL: 'error',
  HIGH: 'error',
  MEDIUM: 'warning',
  LOW: 'info',
};

export const TestStrategyPanel: React.FC<TestStrategyPanelProps> = ({
  strategy,
  loading = false,
}) => {
  const [typeFilter, setTypeFilter] = useState('all');
  const [priorityFilter, setPriorityFilter] = useState('all');
  const [humanReviewOnly, setHumanReviewOnly] = useState(false);

  const availableTypes = useMemo(() => {
    const set = new Set<string>();
    strategy?.recommendations.forEach((r) => set.add(r.test_type));
    return Array.from(set).sort();
  }, [strategy]);

  const filtered = useMemo(() => {
    if (!strategy) return [];
    return strategy.recommendations.filter((rec) => {
      if (typeFilter !== 'all' && rec.test_type !== typeFilter) return false;
      if (priorityFilter !== 'all' && rec.priority !== priorityFilter) return false;
      if (humanReviewOnly && !rec.human_review_required) return false;
      return true;
    });
  }, [strategy, typeFilter, priorityFilter, humanReviewOnly]);

  if (loading) {
    return (
      <Card>
        <SkeletonLoader lines={5} />
      </Card>
    );
  }

  if (!strategy) {
    return (
      <Card>
        <EmptyState
          title="Test Strategy Agent output unavailable"
          description="No completed Test Strategy Agent result was found for this analysis."
        />
      </Card>
    );
  }

  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <SectionHeader
          title={`Test Strategy Recommendations (${strategy.total_recommendations})`}
          subtitle="Evidence-backed test recommendations generated from impact and risk findings."
        />
        <Badge
          label={
            strategy.analysis_mode === 'deterministic_fallback'
              ? 'Deterministic Fallback'
              : 'AI-Assisted'
          }
          variant={strategy.analysis_mode === 'deterministic_fallback' ? 'warning' : 'info'}
        />
      </div>

      <div className="flex items-start gap-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-300">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
        <span>
          Priority scores (0–100) are heuristic rankings combining impact, risk, dependency
          distance, and evidence confidence — not measured failure probabilities.
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-2 border-t border-slate-800 pt-3">
        <select
          aria-label="Filter strategy by test type"
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
        >
          <option value="all">All Test Types</option>
          {availableTypes.map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter strategy by priority"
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

        <label className="flex items-center gap-1.5 text-xs text-slate-300">
          <input
            type="checkbox"
            checked={humanReviewOnly}
            onChange={(e) => setHumanReviewOnly(e.target.checked)}
            className="h-3.5 w-3.5 rounded border-slate-700 bg-slate-950 text-indigo-500"
          />
          Human Review Required
        </label>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title="No test recommendations match"
          description="Adjust your test type, priority, or human-review filter."
        />
      ) : (
        <div className="space-y-3">
          {filtered.map((rec) => (
            <div
              key={rec.recommendation_id}
              className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 text-xs"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h4 className="text-sm font-semibold text-white">{rec.title}</h4>
                  <p className="mt-0.5 font-mono text-[11px] text-slate-400">
                    {rec.affected_files.join(', ') || 'No file specified'}
                    {rec.affected_symbols.length > 0
                      ? ` · ${rec.affected_symbols.join(', ')}`
                      : ''}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Badge label={rec.test_type} variant="info" />
                  <Badge
                    label={`${rec.priority} (${rec.priority_score.toFixed(1)})`}
                    variant={PRIORITY_VARIANT[rec.priority] ?? 'neutral'}
                  />
                  {rec.human_review_required && (
                    <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/30 bg-amber-500/15 px-2.5 py-0.5 text-xs font-medium text-amber-200">
                      <Eye className="h-3 w-3" />
                      Human Review Required
                    </span>
                  )}
                </div>
              </div>

              <p className="mt-2 text-slate-200">{rec.reason_for_recommendation}</p>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
};
