import React, { useState } from 'react';
import { ArrowLeftRight, Info } from 'lucide-react';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { MetricCard } from '../../components/common/MetricCard';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState } from '../../components/feedback/FeedbackStates';
import type { ComparePeriodsRequest, RegressionComparison } from '../../types/models';

export interface HistoricalComparisonPanelProps {
  repositoryId: number | null;
  comparison: RegressionComparison | null;
  comparing?: boolean;
  onCompare: (payload: ComparePeriodsRequest) => void;
}

export const HistoricalComparisonPanel: React.FC<HistoricalComparisonPanelProps> = ({
  repositoryId,
  comparison,
  comparing = false,
  onCompare,
}) => {
  const [baselineAnalysisId, setBaselineAnalysisId] = useState('');
  const [currentAnalysisId, setCurrentAnalysisId] = useState('');
  const [baselineStart, setBaselineStart] = useState('');
  const [currentStart, setCurrentStart] = useState('');

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!repositoryId || comparing) return;

    onCompare({
      baseline_analysis_id: baselineAnalysisId.trim() ? Number(baselineAnalysisId) : null,
      current_analysis_id: currentAnalysisId.trim() ? Number(currentAnalysisId) : null,
      baseline_start_date: baselineStart.trim() ? `${baselineStart}T00:00:00Z` : null,
      current_start_date: currentStart.trim() ? `${currentStart}T00:00:00Z` : null,
    });
  };

  return (
    <div className="space-y-4">
      <Card className="space-y-4">
        <SectionHeader
          title="Historical Execution Comparison"
          subtitle="Compare compatible analyses or time windows within the selected repository."
        />

        <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label htmlFor="cmp-base-analysis" className="block text-xs font-medium text-slate-300">
              Baseline Analysis ID (optional)
            </label>
            <input
              id="cmp-base-analysis"
              type="number"
              min={1}
              value={baselineAnalysisId}
              onChange={(e) => setBaselineAnalysisId(e.target.value)}
              placeholder="e.g. 1"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor="cmp-curr-analysis" className="block text-xs font-medium text-slate-300">
              Current Analysis ID (optional)
            </label>
            <input
              id="cmp-curr-analysis"
              type="number"
              min={1}
              value={currentAnalysisId}
              onChange={(e) => setCurrentAnalysisId(e.target.value)}
              placeholder="e.g. 2"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor="cmp-base-date" className="block text-xs font-medium text-slate-300">
              Baseline Start Date (optional)
            </label>
            <input
              id="cmp-base-date"
              type="date"
              value={baselineStart}
              onChange={(e) => setBaselineStart(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor="cmp-curr-date" className="block text-xs font-medium text-slate-300">
              Current Start Date (optional)
            </label>
            <input
              id="cmp-curr-date"
              type="date"
              value={currentStart}
              onChange={(e) => setCurrentStart(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div className="sm:col-span-2 lg:col-span-4">
            <Button type="submit" variant="primary" disabled={!repositoryId || comparing}>
              <ArrowLeftRight className="h-3.5 w-3.5" />
              {comparing ? 'Comparing...' : 'Compare Historical Runs'}
            </Button>
          </div>
        </form>
      </Card>

      {!comparison ? (
        <Card>
          <EmptyState
            title="No historical comparison loaded"
            description="Select baseline and current analysis IDs or dates above to compare pass rates, durations, and regressions."
          />
        </Card>
      ) : (
        <Card className="space-y-4">
          <SectionHeader
            title={`${comparison.baseline_label} vs ${comparison.current_label}`}
            subtitle={`Baseline samples: ${comparison.baseline_sample_size} · Current samples: ${comparison.current_sample_size}`}
          />

          {comparison.population_difference_note && (
            <div className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
              <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
              <span>{comparison.population_difference_note}</span>
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <MetricCard
              label="Baseline Pass Rate"
              value={
                comparison.baseline_pass_rate != null
                  ? `${comparison.baseline_pass_rate.toFixed(1)}%`
                  : null
              }
              unavailable={comparison.baseline_pass_rate == null}
            />
            <MetricCard
              label="Current Pass Rate"
              value={
                comparison.current_pass_rate != null
                  ? `${comparison.current_pass_rate.toFixed(1)}%`
                  : null
              }
              unavailable={comparison.current_pass_rate == null}
            />
            <MetricCard
              label="Pass Rate Delta"
              value={
                comparison.pass_rate_delta != null
                  ? `${comparison.pass_rate_delta > 0 ? '+' : ''}${comparison.pass_rate_delta.toFixed(1)}%`
                  : null
              }
              unavailable={comparison.pass_rate_delta == null}
            />
            <MetricCard
              label="Duration Delta"
              value={
                comparison.duration_delta_seconds != null
                  ? `${comparison.duration_delta_seconds > 0 ? '+' : ''}${comparison.duration_delta_seconds.toFixed(2)}s`
                  : null
              }
              unavailable={comparison.duration_delta_seconds == null}
            />
          </div>

          <div className="grid grid-cols-1 gap-4 text-xs md:grid-cols-3">
            <div className="rounded-lg border border-rose-500/30 bg-rose-500/5 p-3">
              <p className="font-semibold text-rose-200">
                Newly Failing Tests ({comparison.newly_failing_tests.length})
              </p>
              <p className="mt-1 font-mono text-slate-300">
                {comparison.newly_failing_tests.join(', ') || 'None'}
              </p>
            </div>
            <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3">
              <p className="font-semibold text-emerald-200">
                Recovered Tests ({comparison.recovered_tests.length})
              </p>
              <p className="mt-1 font-mono text-slate-300">
                {comparison.recovered_tests.join(', ') || 'None'}
              </p>
            </div>
            <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3">
              <p className="font-semibold text-amber-200">
                Recurring Failures ({comparison.recurring_failures.length})
              </p>
              <p className="mt-1 font-mono text-slate-300">
                {comparison.recurring_failures.join(', ') || 'None'}
              </p>
            </div>
          </div>
        </Card>
      )}
    </div>
  );
};
