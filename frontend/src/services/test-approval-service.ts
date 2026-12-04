import { apiClient } from './api-client';
import type { TestApprovalRequest, TestApprovalResponse } from '../types/models';

export const testApprovalService = {
  submitApprovalRequest: (analysisId: number, payload: TestApprovalRequest) =>
    apiClient.post<TestApprovalResponse>(
      `/api/v1/analyses/${analysisId}/test-executions`,
      payload,
    ),

  getApprovalHistory: (analysisId: number, limit = 50, offset = 0) =>
    apiClient.get<{ analysis_id: number; total: number; items: TestApprovalResponse[] }>(
      `/api/v1/analyses/${analysisId}/test-executions?limit=${limit}&offset=${offset}`,
    ),
};
