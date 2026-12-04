import React from 'react';
import { RefreshCw, RotateCcw, Square } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { MetricCard } from '../../components/common/MetricCard';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState } from '../../components/feedback/FeedbackStates';
import type { ExecutionOrchestration, TestExecution } from '../../types/models';

export interface ExecutionMonitorPanelProps {
  execution: TestExecution | null;
  orchestration: ExecutionOrchestration | null;
  onRefresh: () => void;
  onCancelExecution: (executionId: number) => void;
  onCancelOrchestration: (orchestrationId: number) => void;
  onRetryOrchestration: (orchestrationId: number) => void;
}

const STATUS_VARIANT: Record<string, BadgeVariant> = {
  completed: 'success',
  COMPLETED: 'success',
  running: 'info',
  RUNNING: 'info',
  queued: 'info',
  pending: 'neutral',
  PENDING: 'neutral',
  failed: 'error',
  FAILED: 'error',
  cancelled: 'neutral',
  CANCELLED: 'neutral',
  timed_out: 'warning',
  PARTIALLY_COMPLETED: 'warning',
};

export const ExecutionMonitorPanel: React.FC<ExecutionMonitorPanelProps> = ({
  execution,
  orchestration,
  onRefresh,
  onCancelExecution,
  onCancelOrchestration,
  onRetryOrchestration,
}) => {
  if (!execution && !orchestration) {
    return (
      <Card>
        <EmptyState
          title="No active or persisted execution selected"
          description="Approve and queue a test execution or start a regression orchestration to monitor progress."
        />
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      {execution && (
        <Card className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <SectionHeader
                title={`Execution #${execution.execution_id}`}
                subtitle={`${execution.selected_code_ids.length} code artifact(s) selected`}
              />
              <Badge
                label={execution.execution_status}
                variant={STATUS_VARIANT[execution.execution_status] ?? 'neutral'}
              />
            </div>
            <div className="flex items-center gap-2">
              <Button variant="secondary" onClick={onRefresh}>
                <RefreshCw className="h-3.5 w-3.5" />
                Refresh
              </Button>
              {['pending', 'queued', 'running'].includes(execution.execution_status) && (
                <Button
                  variant="danger"
                  onClick={() => onCancelExecution(execution.execution_id)}
                >
                  <Square className="h-3.5 w-3.5" />
                  Cancel Execution
                </Button>
              )}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <MetricCard label="Selected" value={execution.selected_code_ids.length} />
            <MetricCard label="Passed" value={execution.summary?.passed ?? 0} />
            <MetricCard label="Failed" value={execution.summary?.failed ?? 0} />
            <MetricCard label="Skipped" value={execution.summary?.skipped ?? 0} />
          </div>

          <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-3">
            <div>
              <dt className="uppercase text-slate-400">Started At</dt>
              <dd className="mt-1 text-slate-200">
                {execution.started_at ? new Date(execution.started_at).toLocaleString() : '—'}
              </dd>
            </div>
            <div>
              <dt className="uppercase text-slate-400">Completed At</dt>
              <dd className="mt-1 text-slate-200">
                {execution.completed_at ? new Date(execution.completed_at).toLocaleString() : '—'}
              </dd>
            </div>
            <div>
              <dt className="uppercase text-slate-400">Exit Code</dt>
              <dd className="mt-1 font-mono text-slate-200">
                {execution.exit_code != null ? execution.exit_code : '—'}
              </dd>
            </div>
          </dl>
        </Card>
      )}

      {orchestration && (
        <Card className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <SectionHeader
                title={`Orchestration #${orchestration.orchestration_id}`}
                subtitle={`Mode: ${orchestration.execution_mode} · Plan #${orchestration.regression_plan_id}`}
              />
              <Badge
                label={orchestration.status}
                variant={STATUS_VARIANT[orchestration.status] ?? 'neutral'}
              />
            </div>
            <div className="flex items-center gap-2">
              {['PENDING', 'VALIDATING', 'RUNNING', 'PAUSED'].includes(orchestration.status) && (
                <Button
                  variant="danger"
                  onClick={() => onCancelOrchestration(orchestration.orchestration_id)}
                >
                  <Square className="h-3.5 w-3.5" />
                  Cancel Orchestration
                </Button>
              )}
              {['FAILED', 'PARTIALLY_COMPLETED'].includes(orchestration.status) && (
                <Button
                  variant="secondary"
                  onClick={() => onRetryOrchestration(orchestration.orchestration_id)}
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  Retry Failed
                </Button>
              )}
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between text-xs text-slate-300">
              <span>
                Progress
                {orchestration.progress.current_batch != null
                  ? ` · Batch #${orchestration.progress.current_batch}`
                  : ''}
              </span>
              <span className="font-medium text-white">
                {Math.round(orchestration.progress.progress_percentage)}%
              </span>
            </div>
            <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-slate-800">
              <div
                className="h-full bg-indigo-500 transition-all"
                style={{
                  width: `${Math.min(100, Math.max(0, orchestration.progress.progress_percentage))}%`,
                }}
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            <MetricCard label="Total" value={orchestration.progress.total_tests} />
            <MetricCard label="Passed" value={orchestration.progress.passed_tests} />
            <MetricCard label="Failed" value={orchestration.progress.failed_tests} />
            <MetricCard label="Skipped" value={orchestration.progress.skipped_tests} />
            <MetricCard label="Pending" value={orchestration.progress.pending_tests} />
          </div>

          {orchestration.batches && orchestration.batches.length > 0 && (
            <div className="space-y-2 border-t border-slate-800 pt-3">
              <p className="text-xs font-medium uppercase text-slate-400">
                Execution Batches ({orchestration.batches.length})
              </p>
              <ul className="space-y-1.5 text-xs">
                {orchestration.batches.map((b) => (
                  <li
                    key={b.batch_id}
                    className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2"
                  >
                    <span className="font-medium text-white">
                      Batch #{b.sequence_number} ({b.execution_ids.length} executions)
                    </span>
                    <div className="flex items-center gap-2">
                      <span className="text-slate-400">
                        {b.success_count} passed · {b.failure_count} failed
                      </span>
                      <Badge label={b.status} variant={STATUS_VARIANT[b.status] ?? 'neutral'} />
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Card>
      )}
    </div>
  );
};
