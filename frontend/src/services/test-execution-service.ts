import { apiClient } from './api-client';
import type {
  SandboxHealth,
  TestExecutionRequest,
  TestExecutionResponse,
  TestExecutionResultsResponse,
} from '../types/models';

export const testExecutionService = {
  getReadiness: (signal?: AbortSignal) =>
    apiClient.get<SandboxHealth>('/api/v1/health/sandbox', { signal }),

  createExecution: (analysisId: number, payload: TestExecutionRequest) =>
    apiClient.post<TestExecutionResponse>(
      `/api/v1/analyses/${analysisId}/test-executions`,
      payload,
    ),

  listForAnalysis: (
    analysisId: number,
    params?: { status?: string; limit?: number; offset?: number },
    signal?: AbortSignal,
  ) => {
    const search = new URLSearchParams();
    if (params?.status) search.set('status', params.status);
    search.set('limit', String(params?.limit ?? 50));
    search.set('offset', String(params?.offset ?? 0));
    return apiClient.get<{
      analysis_id: number;
      total: number;
      items: TestExecutionResponse[];
    }>(`/api/v1/analyses/${analysisId}/test-executions?${search.toString()}`, { signal });
  },

  getById: (executionId: number, signal?: AbortSignal) =>
    apiClient.get<TestExecutionResponse>(`/api/v1/test-executions/${executionId}`, { signal }),

  runExecution: (executionId: number) =>
    apiClient.post<TestExecutionResponse>(`/api/v1/test-executions/${executionId}/run`, {}),

  cancelExecution: (executionId: number, reason?: string) => {
    const qs = reason ? `?reason=${encodeURIComponent(reason)}` : '';
    return apiClient.post<TestExecutionResponse>(
      `/api/v1/test-executions/${executionId}/cancel${qs}`,
      {},
    );
  },

  getResults: (executionId: number, signal?: AbortSignal) =>
    apiClient.get<TestExecutionResultsResponse>(
      `/api/v1/test-executions/${executionId}/results`,
      { signal },
    ),
};
