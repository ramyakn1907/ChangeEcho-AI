import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, FlaskConical, RefreshCw } from 'lucide-react';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { PageHeader } from '../../components/common/PageHeader';
import { ErrorState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import { ToastNotification, type ToastMessage } from '../../components/feedback/ToastNotification';
import { executionOrchestrationService } from '../../services/execution-orchestration-service';
import { testApprovalService } from '../../services/test-approval-service';
import { testCodeGenerationService } from '../../services/test-code-generation-service';
import { testExecutionService } from '../../services/test-execution-service';
import { testPrioritizationService } from '../../services/test-prioritization-service';
import type {
  ExecutionOrchestration,
  ExecutionOrchestrationRequest,
  RegressionPlan,
  SandboxHealth,
  TestApprovalRequest,
  TestCodeArtifact,
  TestExecution,
  TestExecutionResultsResponse,
} from '../../types/models';
import { ExecutionConfigurationPanel } from './ExecutionConfigurationPanel';
import { ExecutionLogsPanel } from './ExecutionLogsPanel';
import { ExecutionMonitorPanel } from './ExecutionMonitorPanel';
import { ExecutionReadinessPanel } from './ExecutionReadinessPanel';
import { ExecutionResultsPanel } from './ExecutionResultsPanel';
import { TestApprovalPanel } from './TestApprovalPanel';

type ExecutionTab = 'approval' | 'readiness' | 'configuration' | 'monitor' | 'logs' | 'results';

const TERMINAL_EXEC_STATUSES = new Set([
  'completed',
  'failed',
  'cancelled',
  'rejected',
  'timed_out',
]);
const TERMINAL_ORCH_STATUSES = new Set([
  'COMPLETED',
  'PARTIALLY_COMPLETED',
  'FAILED',
  'CANCELLED',
]);

export const TestExecutionPage: React.FC = () => {
  const { analysisId } = useParams();
  const id = Number(analysisId);

  const [activeTab, setActiveTab] = useState<ExecutionTab>('approval');
  const [readiness, setReadiness] = useState<SandboxHealth | null>(null);
  const [readinessError, setReadinessError] = useState<string | null>(null);
  const [checkingReadiness, setCheckingReadiness] = useState(false);

  const [artifacts, setArtifacts] = useState<TestCodeArtifact[]>([]);
  const [regressionPlans, setRegressionPlans] = useState<RegressionPlan[]>([]);
  const [executions, setExecutions] = useState<TestExecution[]>([]);
  const [orchestrations, setOrchestrations] = useState<ExecutionOrchestration[]>([]);
  const [activeResults, setActiveResults] = useState<TestExecutionResultsResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastMessage | null>(null);

  const activeExecution = executions[0] ?? null;
  const activeOrchestration = orchestrations[0] ?? null;

  const checkReadiness = useCallback(async () => {
    setCheckingReadiness(true);
    setReadinessError(null);
    try {
      const health = await testExecutionService.getReadiness();
      setReadiness(health);
    } catch (err) {
      setReadiness(null);
      setReadinessError(
        err instanceof Error ? err.message : 'Unable to check Docker sandbox readiness.',
      );
    } finally {
      setCheckingReadiness(false);
    }
  }, []);

  const loadAll = useCallback(async () => {
    if (!Number.isFinite(id) || id <= 0) {
      setError('Invalid analysis ID');
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const [healthRes, codeRes, plansRes, execRes, orchRes] = await Promise.allSettled([
        testExecutionService.getReadiness(),
        testCodeGenerationService.getGeneratedTestCode(id),
        testPrioritizationService.listRegressionPlans(id),
        testExecutionService.listForAnalysis(id),
        executionOrchestrationService.listForAnalysis(id),
      ]);

      if (healthRes.status === 'fulfilled') {
        setReadiness(healthRes.value);
        setReadinessError(null);
      } else {
        setReadiness(null);
        setReadinessError(
          healthRes.reason instanceof Error
            ? healthRes.reason.message
            : 'Unable to check sandbox readiness.',
        );
      }

      setArtifacts(codeRes.status === 'fulfilled' ? codeRes.value.artifacts : []);
      setRegressionPlans(plansRes.status === 'fulfilled' ? plansRes.value.items : []);

      const execList = execRes.status === 'fulfilled' ? execRes.value.items : [];
      setExecutions(execList);
      setOrchestrations(orchRes.status === 'fulfilled' ? orchRes.value.items : []);

      if (execList[0]) {
        try {
          const resultsData = await testExecutionService.getResults(execList[0].execution_id);
          setActiveResults(resultsData);
        } catch {
          setActiveResults(null);
        }
      } else {
        setActiveResults(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load execution workspace.');
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    const execActive =
      activeExecution !== null && !TERMINAL_EXEC_STATUSES.has(activeExecution.execution_status);
    const orchActive =
      activeOrchestration !== null && !TERMINAL_ORCH_STATUSES.has(activeOrchestration.status);

    if (!execActive && !orchActive) return;

    const timer = setInterval(() => {
      void loadAll();
    }, 3000);
    return () => clearInterval(timer);
  }, [activeExecution, activeOrchestration, loadAll]);

  const handleApproveAndQueue = async (payload: TestApprovalRequest) => {
    if (!Number.isFinite(id) || id <= 0 || submitting) return;
    setSubmitting(true);
    try {
      const created = await testApprovalService.submitApprovalRequest(id, payload);
      setExecutions((prev) => [created, ...prev]);
      setToast({
        type: 'success',
        message: `Execution #${created.execution_id} approved and queued.`,
      });
      setActiveTab('configuration');
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Approval submission failed.',
      });
    } finally {
      setSubmitting(false);
    }
  };

  const handleRunSingleExecution = async (executionId: number) => {
    if (submitting) return;
    setSubmitting(true);
    try {
      const started = await testExecutionService.runExecution(executionId);
      setExecutions((prev) =>
        prev.map((e) => (e.execution_id === executionId ? started : e)),
      );
      setToast({
        type: 'success',
        message: `Execution #${executionId} started in Docker sandbox.`,
      });
      setActiveTab('monitor');
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Unable to start execution.',
      });
    } finally {
      setSubmitting(false);
    }
  };

  const handleCreateOrchestration = async (
    planId: number,
    payload: ExecutionOrchestrationRequest,
  ) => {
    if (submitting) return;
    setSubmitting(true);
    try {
      const orch = await executionOrchestrationService.orchestratePlan(planId, payload);
      const started = await executionOrchestrationService.startOrchestration(orch.orchestration_id);
      setOrchestrations((prev) => [started, ...prev]);
      setToast({
        type: 'success',
        message: `Orchestration #${started.orchestration_id} started.`,
      });
      setActiveTab('monitor');
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Orchestration failed.',
      });
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancelExecution = async (executionId: number) => {
    try {
      const cancelled = await testExecutionService.cancelExecution(
        executionId,
        'Cancelled by user from UI',
      );
      setExecutions((prev) =>
        prev.map((e) => (e.execution_id === executionId ? cancelled : e)),
      );
      setToast({
        type: 'success',
        message: `Execution #${executionId} cancelled.`,
      });
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Failed to cancel execution.',
      });
    }
  };

  const handleCancelOrchestration = async (orchestrationId: number) => {
    try {
      const res = await executionOrchestrationService.cancelOrchestration(
        orchestrationId,
        'Cancelled by user from UI',
      );
      setToast({ type: 'success', message: res.message });
      await loadAll();
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Failed to cancel orchestration.',
      });
    }
  };

  const handleRetryOrchestration = async (orchestrationId: number) => {
    try {
      await executionOrchestrationService.retryFailed(orchestrationId);
      setToast({
        type: 'success',
        message: `Retry initiated for orchestration #${orchestrationId}.`,
      });
      await loadAll();
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Retry failed.',
      });
    }
  };

  const tabs: Array<{ id: ExecutionTab; label: string }> = [
    { id: 'approval', label: 'Approval' },
    { id: 'readiness', label: 'Execution Readiness' },
    { id: 'configuration', label: 'Configuration' },
    { id: 'monitor', label: 'Execution Monitor' },
    { id: 'logs', label: `Logs (${activeResults?.logs.length ?? 0})` },
    { id: 'results', label: `Results (${activeResults?.results.length ?? 0})` },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Test Execution & Approval (Analysis #${analysisId ?? ''})`}
        description="Explicit human approval, Docker sandbox readiness, batched orchestration, and execution monitoring."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {Number.isFinite(id) && id > 0 && (
              <>
                <Link
                  to={`/analysis/${id}`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Analysis #{id}
                </Link>
                <Link
                  to={`/analysis/${id}/tests`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
                >
                  <FlaskConical className="h-3.5 w-3.5" />
                  Test Intelligence
                </Link>
              </>
            )}
            <Button variant="secondary" disabled={loading} onClick={() => void loadAll()}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
          </div>
        }
      />

      <ToastNotification toast={toast} onDismiss={() => setToast(null)} />

      {loading ? (
        <Card>
          <SkeletonLoader lines={6} />
        </Card>
      ) : error ? (
        <ErrorState title="Failed to load execution workspace" message={error} onRetry={loadAll} />
      ) : (
        <>
          <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2">
            {tabs.map((tab) => (
              <Button
                key={tab.id}
                variant={activeTab === tab.id ? 'primary' : 'ghost'}
                onClick={() => setActiveTab(tab.id)}
              >
                {tab.label}
              </Button>
            ))}
          </div>

          {activeTab === 'approval' && (
            <TestApprovalPanel
              artifacts={artifacts}
              executions={executions}
              submitting={submitting}
              onApproveAndQueue={(payload) => void handleApproveAndQueue(payload)}
              onCancelExecution={(execId) => void handleCancelExecution(execId)}
            />
          )}

          {activeTab === 'readiness' && (
            <ExecutionReadinessPanel
              readiness={readiness}
              loading={checkingReadiness}
              error={readinessError}
              onRefresh={() => void checkReadiness()}
            />
          )}

          {activeTab === 'configuration' && (
            <ExecutionConfigurationPanel
              readiness={readiness}
              activeExecution={activeExecution}
              regressionPlans={regressionPlans}
              artifacts={artifacts}
              submitting={submitting}
              onRunSingleExecution={(execId) => void handleRunSingleExecution(execId)}
              onCreateOrchestration={(planId, payload) =>
                void handleCreateOrchestration(planId, payload)
              }
            />
          )}

          {activeTab === 'monitor' && (
            <ExecutionMonitorPanel
              execution={activeExecution}
              orchestration={activeOrchestration}
              onRefresh={() => void loadAll()}
              onCancelExecution={(execId) => void handleCancelExecution(execId)}
              onCancelOrchestration={(orchId) => void handleCancelOrchestration(orchId)}
              onRetryOrchestration={(orchId) => void handleRetryOrchestration(orchId)}
            />
          )}

          {activeTab === 'logs' && (
            <ExecutionLogsPanel
              logs={activeResults?.logs ?? []}
              stdout={activeResults?.stdout}
              stderr={activeResults?.stderr}
            />
          )}

          {activeTab === 'results' && (
            <ExecutionResultsPanel
              results={activeResults?.results ?? []}
              errorDetails={activeResults?.error_details}
            />
          )}
        </>
      )}
    </div>
  );
};
