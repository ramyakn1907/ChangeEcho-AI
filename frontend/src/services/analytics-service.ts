import { apiClient } from './api-client';
import type { ExecutionAnalytics } from '../types/models';

export const analyticsService = {
  getForRepository: (repositoryId: number) =>
    apiClient.get<ExecutionAnalytics>(`/api/v1/repositories/${repositoryId}/execution-analytics`),

  getFlakyTests: (repositoryId: number) =>
    apiClient.get<{ repository_id: number; total: number; items: unknown[] }>(
      `/api/v1/repositories/${repositoryId}/flaky-tests`,
    ),

  getRegressionPatterns: (repositoryId: number) =>
    apiClient.get<{ repository_id: number; total: number; items: unknown[] }>(
      `/api/v1/repositories/${repositoryId}/regression-patterns`,
    ),

  getTestReliability: (repositoryId: number) =>
    apiClient.get<{ repository_id: number; total: number; items: unknown[] }>(
      `/api/v1/repositories/${repositoryId}/test-reliability`,
    ),

  getForAnalysis: (analysisId: number) =>
    apiClient.get<{ report_id: number; analytics: ExecutionAnalytics }>(
      `/api/v1/analyses/${analysisId}/execution-analytics`,
    ),
};
