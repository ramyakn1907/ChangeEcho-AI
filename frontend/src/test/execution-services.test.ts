import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '../services/api-client';
import { executionOrchestrationService } from '../services/execution-orchestration-service';
import { testApprovalService } from '../services/test-approval-service';
import { testExecutionService } from '../services/test-execution-service';

describe('testApprovalService, testExecutionService, and executionOrchestrationService', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('calls testApprovalService endpoints with explicit approval payload', async () => {
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({});
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});

    await testApprovalService.submitApprovalRequest(40, {
      generated_code_ids: ['CODE-1'],
      explicit_approval: true,
      approved_by: 'alice',
      review_acknowledged: true,
    });
    expect(postSpy).toHaveBeenCalledWith('/api/v1/analyses/40/test-executions', {
      generated_code_ids: ['CODE-1'],
      explicit_approval: true,
      approved_by: 'alice',
      review_acknowledged: true,
    });

    await testApprovalService.getApprovalHistory(40);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/40/test-executions?limit=50&offset=0');
  });

  it('calls testExecutionService endpoints for readiness, run, cancel, and results', async () => {
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({});

    await testExecutionService.getReadiness();
    expect(getSpy).toHaveBeenCalledWith('/api/v1/health/sandbox', { signal: undefined });

    await testExecutionService.getById(5);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/test-executions/5', { signal: undefined });

    await testExecutionService.runExecution(5);
    expect(postSpy).toHaveBeenCalledWith('/api/v1/test-executions/5/run', {});

    await testExecutionService.cancelExecution(5, 'stop');
    expect(postSpy).toHaveBeenCalledWith('/api/v1/test-executions/5/cancel?reason=stop', {});

    await testExecutionService.getResults(5);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/test-executions/5/results', { signal: undefined });
  });

  it('calls executionOrchestrationService endpoints for orchestrate, start, status, cancel, and retry', async () => {
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({});

    await executionOrchestrationService.orchestratePlan(7, {
      execution_mode: 'PARALLEL',
      test_approvals: [],
    });
    expect(postSpy).toHaveBeenCalledWith('/api/v1/regression-plans/7/orchestrate', {
      execution_mode: 'PARALLEL',
      test_approvals: [],
    });

    await executionOrchestrationService.startOrchestration(12);
    expect(postSpy).toHaveBeenCalledWith('/api/v1/orchestrations/12/start', {});

    await executionOrchestrationService.getStatus(12);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/orchestrations/12/status', { signal: undefined });

    await executionOrchestrationService.cancelOrchestration(12, 'abort');
    expect(postSpy).toHaveBeenCalledWith('/api/v1/orchestrations/12/cancel?reason=abort', {});

    await executionOrchestrationService.retryFailed(12);
    expect(postSpy).toHaveBeenCalledWith('/api/v1/orchestrations/12/retry-failed', {});
  });
});
