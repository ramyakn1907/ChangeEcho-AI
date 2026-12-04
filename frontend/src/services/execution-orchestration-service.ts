import { apiClient } from './api-client';
import type {
  ExecutionBatch,
  ExecutionCancellationResponse,
  ExecutionOrchestrationRequest,
  ExecutionOrchestrationResponse,
  ExecutionProgress,
} from '../types/models';

export const executionOrchestrationService = {
  orchestratePlan: (planId: number, payload: ExecutionOrchestrationRequest) =>
    apiClient.post<ExecutionOrchestrationResponse>(
      `/api/v1/regression-plans/${planId}/orchestrate`,
      payload,
    ),

  startOrchestration: (orchestrationId: number) =>
    apiClient.post<ExecutionOrchestrationResponse>(
      `/api/v1/orchestrations/${orchestrationId}/start`,
      {},
    ),

  getOrchestration: (orchestrationId: number, signal?: AbortSignal) =>
    apiClient.get<ExecutionOrchestrationResponse>(
      `/api/v1/orchestrations/${orchestrationId}`,
      { signal },
    ),

  getStatus: (orchestrationId: number, signal?: AbortSignal) =>
    apiClient.get<ExecutionProgress>(`/api/v1/orchestrations/${orchestrationId}/status`, {
      signal,
    }),

  getBatches: (orchestrationId: number, limit = 50, offset = 0, signal?: AbortSignal) =>
    apiClient.get<{ orchestration_id: number; total: number; items: ExecutionBatch[] }>(
      `/api/v1/orchestrations/${orchestrationId}/batches?limit=${limit}&offset=${offset}`,
      { signal },
    ),

  cancelOrchestration: (orchestrationId: number, reason?: string) => {
    const qs = reason ? `?reason=${encodeURIComponent(reason)}` : '';
    return apiClient.post<ExecutionCancellationResponse>(
      `/api/v1/orchestrations/${orchestrationId}/cancel${qs}`,
      {},
    );
  },

  retryFailed: (orchestrationId: number) =>
    apiClient.post<ExecutionOrchestrationResponse>(
      `/api/v1/orchestrations/${orchestrationId}/retry-failed`,
      {},
    ),

  listForAnalysis: (analysisId: number, limit = 50, offset = 0, signal?: AbortSignal) =>
    apiClient.get<{
      analysis_id: number;
      total: number;
      items: ExecutionOrchestrationResponse[];
    }>(`/api/v1/analyses/${analysisId}/orchestrations?limit=${limit}&offset=${offset}`, {
      signal,
    }),
};
