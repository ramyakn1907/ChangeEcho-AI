import React, { useState } from 'react';
import { Play, ShieldAlert } from 'lucide-react';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { ConfirmationDialog } from '../../components/feedback/FeedbackStates';
import type {
  ExecutionOrchestrationRequest,
  RegressionPlan,
  SandboxHealth,
  TestCodeArtifact,
  TestExecution,
} from '../../types/models';

export interface ExecutionConfigurationPanelProps {
  readiness: SandboxHealth | null;
  activeExecution: TestExecution | null;
  regressionPlans: RegressionPlan[];
  artifacts: TestCodeArtifact[];
  submitting?: boolean;
  onRunSingleExecution: (executionId: number) => void;
  onCreateOrchestration: (planId: number, payload: ExecutionOrchestrationRequest) => void;
}

export const ExecutionConfigurationPanel: React.FC<ExecutionConfigurationPanelProps> = ({
  readiness,
  activeExecution,
  regressionPlans,
  artifacts,
  submitting = false,
  onRunSingleExecution,
  onCreateOrchestration,
}) => {
  const [selectedPlanId, setSelectedPlanId] = useState<string>(
    regressionPlans[0] ? String(regressionPlans[0].plan_id) : '',
  );
  const [executionMode, setExecutionMode] = useState<'SEQUENTIAL' | 'PARALLEL' | 'BATCHED'>(
    'SEQUENTIAL',
  );
  const [maxConcurrency, setMaxConcurrency] = useState('2');
  const [batchSize, setBatchSize] = useState('5');
  const [timeoutSeconds, setTimeoutSeconds] = useState('60');
  const [retryPolicy, setRetryPolicy] = useState<'NONE' | 'RETRY_FAILED' | 'RETRY_TRANSIENT_ONLY'>(
    'NONE',
  );
  const [maxRetries, setMaxRetries] = useState('0');
  const [stopOnFirstFailure, setStopOnFirstFailure] = useState(false);
  const [confirmRunOpen, setConfirmRunOpen] = useState(false);

  const sandboxReady = readiness?.ready === true;
  const canRunQueued =
    sandboxReady &&
    activeExecution !== null &&
    activeExecution.explicit_approval &&
    activeExecution.execution_status === 'queued' &&
    !submitting;

  const selectedPlan =
    regressionPlans.find((p) => String(p.plan_id) === selectedPlanId) ?? regressionPlans[0] ?? null;

  const handleOrchestrate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedPlan || submitting || !sandboxReady) return;

    const approvals = selectedPlan.plan.selected_tests
      .map((t) => {
        const matchingArtifact = artifacts.find(
          (a) => a.test_case_id === t.test_identifier || a.generated_code_id === t.test_identifier,
        );
        return {
          test_identifier: t.test_identifier,
          code_identifier: matchingArtifact?.generated_code_id ?? t.test_identifier,
          explicit_approval: true,
          review_acknowledged: true,
        };
      });

    onCreateOrchestration(selectedPlan.plan_id, {
      execution_mode: executionMode,
      concurrency: {
        max_concurrency: Math.min(8, Math.max(1, Number(maxConcurrency) || 2)),
        batch_size: Math.min(50, Math.max(1, Number(batchSize) || 5)),
        concurrent_within_batch: executionMode === 'PARALLEL',
        per_test_timeout_seconds: Math.min(300, Math.max(5, Number(timeoutSeconds) || 60)),
        max_total_execution_seconds: 600,
      },
      retry_policy: {
        policy: retryPolicy,
        max_retries: Math.min(3, Math.max(0, Number(maxRetries) || 0)),
      },
      stop_on_first_failure: stopOnFirstFailure,
      test_approvals: approvals,
    });
  };

  return (
    <div className="space-y-6">
      {!sandboxReady && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-200"
        >
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <span>
            Execution actions are disabled because Docker sandbox readiness is{' '}
            <strong>{readiness ? 'Not Ready' : 'Unknown'}</strong>.
          </span>
        </div>
      )}

      <Card className="space-y-4">
        <SectionHeader
          title="Direct Approved Execution"
          subtitle="Run an explicitly approved, queued TestExecution inside the Docker sandbox."
        />
        {activeExecution ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs">
            <div>
              <p className="font-semibold text-white">
                Execution #{activeExecution.execution_id} ({activeExecution.execution_status})
              </p>
              <p className="text-slate-400">
                Selected artifacts: {activeExecution.selected_code_ids.join(', ')}
              </p>
            </div>
            <Button
              variant="primary"
              disabled={!canRunQueued}
              onClick={() => setConfirmRunOpen(true)}
            >
              <Play className="h-3.5 w-3.5" />
              Run in Docker Sandbox
            </Button>
          </div>
        ) : (
          <p className="text-xs text-slate-400">
            Approve and queue test code artifacts in the Approval tab first.
          </p>
        )}
      </Card>

      <Card className="space-y-4">
        <SectionHeader
          title="Batched / Parallel Execution Orchestration"
          subtitle="Configure sequential, parallel, or batched execution for a regression plan."
        />

        <form
          onSubmit={handleOrchestrate}
          className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3"
        >
          <div>
            <label htmlFor="orch-plan" className="block text-xs font-medium text-slate-300">
              Regression Plan
            </label>
            <select
              id="orch-plan"
              value={selectedPlan ? String(selectedPlan.plan_id) : ''}
              onChange={(e) => setSelectedPlanId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
            >
              {regressionPlans.length === 0 ? (
                <option value="">No regression plans available</option>
              ) : (
                regressionPlans.map((p) => (
                  <option key={p.plan_id} value={String(p.plan_id)}>
                    Plan #{p.plan_id} ({p.summary.total_selected_tests} tests)
                  </option>
                ))
              )}
            </select>
          </div>

          <div>
            <label htmlFor="orch-mode" className="block text-xs font-medium text-slate-300">
              Execution Mode
            </label>
            <select
              id="orch-mode"
              value={executionMode}
              onChange={(e) =>
                setExecutionMode(e.target.value as 'SEQUENTIAL' | 'PARALLEL' | 'BATCHED')
              }
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
            >
              <option value="SEQUENTIAL">SEQUENTIAL</option>
              <option value="PARALLEL">PARALLEL</option>
              <option value="BATCHED">BATCHED</option>
            </select>
          </div>

          <div>
            <label htmlFor="orch-concurrency" className="block text-xs font-medium text-slate-300">
              Max Concurrency (1–8)
            </label>
            <input
              id="orch-concurrency"
              type="number"
              min={1}
              max={8}
              value={maxConcurrency}
              onChange={(e) => setMaxConcurrency(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="orch-batch-size" className="block text-xs font-medium text-slate-300">
              Batch Size (1–50)
            </label>
            <input
              id="orch-batch-size"
              type="number"
              min={1}
              max={50}
              value={batchSize}
              onChange={(e) => setBatchSize(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="orch-timeout" className="block text-xs font-medium text-slate-300">
              Per-Test Timeout (5–300s)
            </label>
            <input
              id="orch-timeout"
              type="number"
              min={5}
              max={300}
              value={timeoutSeconds}
              onChange={(e) => setTimeoutSeconds(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="orch-retry-policy" className="block text-xs font-medium text-slate-300">
              Retry Policy
            </label>
            <select
              id="orch-retry-policy"
              value={retryPolicy}
              onChange={(e) =>
                setRetryPolicy(e.target.value as 'NONE' | 'RETRY_FAILED' | 'RETRY_TRANSIENT_ONLY')
              }
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
            >
              <option value="NONE">NONE</option>
              <option value="RETRY_FAILED">RETRY_FAILED</option>
              <option value="RETRY_TRANSIENT_ONLY">RETRY_TRANSIENT_ONLY</option>
            </select>
          </div>

          <div>
            <label htmlFor="orch-max-retries" className="block text-xs font-medium text-slate-300">
              Max Retries (0–3)
            </label>
            <input
              id="orch-max-retries"
              type="number"
              min={0}
              max={3}
              value={maxRetries}
              onChange={(e) => setMaxRetries(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div className="flex items-end">
            <label className="flex items-center gap-2 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={stopOnFirstFailure}
                onChange={(e) => setStopOnFirstFailure(e.target.checked)}
                className="h-3.5 w-3.5 rounded border-slate-700 bg-slate-950 text-indigo-500"
              />
              Stop on first failure
            </label>
          </div>

          <div className="sm:col-span-2 lg:col-span-3">
            <Button
              type="submit"
              variant="primary"
              disabled={!sandboxReady || !selectedPlan || submitting}
            >
              <Play className="h-3.5 w-3.5" />
              {submitting ? 'Creating Orchestration...' : 'Create & Start Orchestration'}
            </Button>
          </div>
        </form>
      </Card>

      <ConfirmationDialog
        open={confirmRunOpen}
        title="Start Docker Sandbox Execution"
        description={`Execute approved TestExecution #${activeExecution?.execution_id ?? ''} inside the isolated Docker sandbox?`}
        confirmLabel="Start Execution"
        onCancel={() => setConfirmRunOpen(false)}
        onConfirm={() => {
          setConfirmRunOpen(false);
          if (activeExecution) onRunSingleExecution(activeExecution.execution_id);
        }}
      />
    </div>
  );
};
