import { apiClient } from './api-client';
import type { GeneratedTestCase, GeneratedTestCode } from '../types/models';

export const testService = {
  discoverTests: (analysisId: number) =>
    apiClient.post<Record<string, unknown>>(`/api/v1/analyses/${analysisId}/discover-tests`, {}),

  getDiscoveredTests: (analysisId: number) =>
    apiClient.get<{ total: number; items: unknown[] }>(
      `/api/v1/analyses/${analysisId}/discovered-tests`,
    ),

  getCoverageGaps: (analysisId: number) =>
    apiClient.get<{ total: number; items: unknown[] }>(
      `/api/v1/analyses/${analysisId}/coverage-gaps`,
    ),

  getPrioritizedTests: (analysisId: number) =>
    apiClient.get<{ total: number; items: unknown[] }>(
      `/api/v1/analyses/${analysisId}/prioritized-tests`,
    ),

  getGeneratedTestCases: (analysisId: number) =>
    apiClient.get<{ total_test_cases: number; test_cases: GeneratedTestCase[] }>(
      `/api/v1/analyses/${analysisId}/generated-test-cases`,
    ),

  getGeneratedTestCode: (analysisId: number) =>
    apiClient.get<{ total_artifacts: number; artifacts: GeneratedTestCode[] }>(
      `/api/v1/analyses/${analysisId}/generated-test-code`,
    ),
};
