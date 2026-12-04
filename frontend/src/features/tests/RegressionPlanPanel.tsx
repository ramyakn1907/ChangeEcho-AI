import React, { useState } from 'react';
import { Info, ListChecks } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState } from '../../components/feedback/FeedbackStates';
import type { PrioritizeTestsRequest, RegressionPlan } from '../../types/models';

export interface RegressionPlanPanelProps {
  plan: RegressionPlan | null;
  creating?: boolean;
  onCreatePlan: (payload: PrioritizeTestsRequest) => void;
}

const PRIORITY_VARIANT: Record<string, BadgeVariant> = {
  CRITICAL: 'error',
  HIGH: 'error',
  MEDIUM: 'warning',
  LOW: 'info',
  NOT_SELECTED: 'neutral',
};

export const RegressionPlanPanel: React.FC<RegressionPlanPanelProps> = ({
  plan,
  creating = false,
  onCreatePlan,
}) => {
  const [selectionMode, setSelectionMode] = useState('IMPACT_BASED');
  const [maxTests, setMaxTests] = useState('');
  const [maxDuration, setMaxDuration] = useState('');
  const [minPriority, setMinPriority] = useState('');
  const [frameworksText, setFrameworksText] = useState('');
  const [includePreviouslyFailing, setIncludePreviouslyFailing] = useState(true);
  const [includeGenerated, setIncludeGenerated] = useState(true);
  const [includeManual, setIncludeManual] = useState(false);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (creating) return;

    const frameworks = frameworksText
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);

    onCreatePlan({
      selection_mode: selectionMode,
      constraints: {
        max_tests: maxTests.trim() ? Number(maxTests) : null,
        max_estimated_duration_seconds: maxDuration.trim() ? Number(maxDuration) : null,
        min_priority_category: minPriority || null,
        include_frameworks: frameworks,
        include_previously_failing: includePreviouslyFailing,
        include_generated: includeGenerated,
        include_manual: includeManual,
      },
    });
  };

  return (
    <div className="space-y-4">
      <Card className="space-y-4">
        <SectionHeader
          title="Regression Plan Builder"
          subtitle="Build an explainable regression plan. Creating a plan does not auto-approve or execute tests."
        />

        <div className="flex items-start gap-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-300">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
          <span>
            Regression plans are planning artifacts only. Explicit execution approval is required
            before running any tests in the Docker sandbox.
          </span>
        </div>

        <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label
              htmlFor="plan-selection-mode"
              className="block text-xs font-medium text-slate-300"
            >
              Selection Mode
            </label>
            <select
              id="plan-selection-mode"
              value={selectionMode}
              onChange={(e) => setSelectionMode(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
            >
              <option value="TARGETED">TARGETED</option>
              <option value="IMPACT_BASED">IMPACT_BASED</option>
              <option value="RISK_BASED">RISK_BASED</option>
              <option value="FULL_REGRESSION">FULL_REGRESSION</option>
              <option value="CUSTOM">CUSTOM</option>
            </select>
          </div>

          <div>
            <label htmlFor="plan-max-tests" className="block text-xs font-medium text-slate-300">
              Max Tests (optional)
            </label>
            <input
              id="plan-max-tests"
              type="number"
              min={1}
              max={5000}
              value={maxTests}
              onChange={(e) => setMaxTests(e.target.value)}
              placeholder="No limit"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="plan-max-duration"
              className="block text-xs font-medium text-slate-300"
            >
              Max Duration (seconds)
            </label>
            <input
              id="plan-max-duration"
              type="number"
              min={1}
              value={maxDuration}
              onChange={(e) => setMaxDuration(e.target.value)}
              placeholder="No limit"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="plan-min-priority"
              className="block text-xs font-medium text-slate-300"
            >
              Minimum Priority
            </label>
            <select
              id="plan-min-priority"
              value={minPriority}
              onChange={(e) => setMinPriority(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
            >
              <option value="">Any Priority</option>
              <option value="CRITICAL">CRITICAL</option>
              <option value="HIGH">HIGH</option>
              <option value="MEDIUM">MEDIUM</option>
              <option value="LOW">LOW</option>
            </select>
          </div>

          <div className="sm:col-span-2">
            <label htmlFor="plan-frameworks" className="block text-xs font-medium text-slate-300">
              Include Frameworks (comma-separated, optional)
            </label>
            <input
              id="plan-frameworks"
              type="text"
              value={frameworksText}
              onChange={(e) => setFrameworksText(e.target.value)}
              placeholder="e.g. pytest, vitest"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div className="flex flex-wrap items-center gap-4 sm:col-span-2">
            <label className="flex items-center gap-1.5 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={includePreviouslyFailing}
                onChange={(e) => setIncludePreviouslyFailing(e.target.checked)}
                className="h-3.5 w-3.5 rounded border-slate-700 bg-slate-950 text-indigo-500"
              />
              Include Previously Failing
            </label>
            <label className="flex items-center gap-1.5 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={includeGenerated}
                onChange={(e) => setIncludeGenerated(e.target.checked)}
                className="h-3.5 w-3.5 rounded border-slate-700 bg-slate-950 text-indigo-500"
              />
              Include Generated
            </label>
            <label className="flex items-center gap-1.5 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={includeManual}
                onChange={(e) => setIncludeManual(e.target.checked)}
                className="h-3.5 w-3.5 rounded border-slate-700 bg-slate-950 text-indigo-500"
              />
              Include Manual
            </label>
          </div>

          <div className="sm:col-span-2 lg:col-span-4">
            <Button type="submit" variant="primary" disabled={creating}>
              <ListChecks className="h-3.5 w-3.5" />
              {creating ? 'Building Regression Plan...' : 'Create Regression Plan'}
            </Button>
          </div>
        </form>
      </Card>

      {!plan ? (
        <Card>
          <EmptyState
            title="No regression plan created yet"
            description="Configure selection mode and constraints above to generate a prioritized regression plan."
          />
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Card className="space-y-3">
            <SectionHeader
              title={`Selected Tests (${plan.plan.selected_tests.length})`}
              subtitle={`Plan #${plan.plan_id} · Mode: ${plan.selection_mode}`}
            />
            {plan.plan.selected_tests.length === 0 ? (
              <EmptyState
                title="No tests selected"
                description="Relax your selection constraints to include candidate tests."
              />
            ) : (
              <ul className="divide-y divide-slate-800 rounded-lg border border-slate-800 bg-slate-950/60 text-xs">
                {plan.plan.selected_tests.map((t) => (
                  <li
                    key={t.test_identifier}
                    className="flex items-center justify-between gap-2 px-3 py-2.5"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-mono font-medium text-white">{t.test_name}</p>
                      <p className="truncate font-mono text-[11px] text-slate-400">
                        {t.test_framework} · Score {t.priority_score.toFixed(1)}
                      </p>
                    </div>
                    <Badge
                      label={t.priority_category}
                      variant={PRIORITY_VARIANT[t.priority_category] ?? 'neutral'}
                    />
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card className="space-y-3">
            <SectionHeader
              title={`Excluded Tests (${plan.plan.excluded_tests.length})`}
              subtitle="Tests excluded due to selection mode or budget constraints."
            />
            {plan.plan.excluded_tests.length === 0 ? (
              <EmptyState
                title="No tests excluded"
                description="All eligible tests were included in this regression plan."
              />
            ) : (
              <ul className="divide-y divide-slate-800 rounded-lg border border-slate-800 bg-slate-950/60 text-xs">
                {plan.plan.excluded_tests.map((t) => (
                  <li key={t.test_identifier} className="space-y-1 px-3 py-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-medium text-white">{t.test_name}</span>
                      <Badge label={t.constraint_applied} variant="neutral" />
                    </div>
                    <p className="text-slate-300">{t.exclusion_reason}</p>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      )}
    </div>
  );
};
