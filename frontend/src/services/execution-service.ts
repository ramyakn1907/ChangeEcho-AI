import { apiClient } from './api-client';
import type { ExecutionOrchestration, ExecutionResult, TestExecution } from '../types/models';

export const executionService = {
  listForAnalysis: (analysisId: number, limit = 50, offset = 0) =>
    apiClient.get<{ analysis_id: number; total: number; items: TestExecution[] }>(
      `/api/v1/analyses/${analysisId}/test-executions?limit=${limit}&offset=${offset}`,
    ),

  getById: (executionId: number) =>
    apiClient.get<TestExecution>(`/api/v1/test-executions/${executionId}`),

  getResults: (executionId: number) =>
    apiClient.get<{ execution_id: number; results: ExecutionResult[]; logs: unknown[] }>(
      `/api/v1/test-executions/${executionId}/results`,
    ),

  runExecution: (executionId: number) =>
    apiClient.post<TestExecution>(`/api/v1/test-executions/${executionId}/run`, {}),

  cancelExecution: (executionId: number) =>
    apiClient.post<TestExecution>(`/api/v1/test-executions/${executionId}/cancel`, {}),

  listOrchestrations: (analysisId: number) =>
    apiClient.get<{ analysis_id: number; total: number; items: ExecutionOrchestration[] }>(
      `/api/v1/analyses/${analysisId}/orchestrations`,
    ),
};
