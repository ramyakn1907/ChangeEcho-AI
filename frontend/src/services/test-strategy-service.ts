import { apiClient } from './api-client';
import type { GeneratedTestCase, TestStrategy } from '../types/models';

export interface GetTestStrategyParams {
  priority?: string;
  test_type?: string;
  human_review_required?: boolean;
  gap_status?: string;
  limit?: number;
  offset?: number;
}

export const testStrategyService = {
  getTestStrategy: (analysisId: number, params?: GetTestStrategyParams) => {
    const search = new URLSearchParams();
    if (params?.priority) search.set('priority', params.priority);
    if (params?.test_type) search.set('test_type', params.test_type);
    if (params?.human_review_required !== undefined) {
      search.set('human_review_required', String(params.human_review_required));
    }
    if (params?.gap_status) search.set('gap_status', params.gap_status);
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    if (params?.offset !== undefined) search.set('offset', String(params.offset));
    const qs = search.toString();
    return apiClient.get<TestStrategy>(
      `/api/v1/analyses/${analysisId}/test-strategy${qs ? `?${qs}` : ''}`,
    );
  },

  getGeneratedTestCases: (analysisId: number) =>
    apiClient.get<{ total_test_cases: number; test_cases: GeneratedTestCase[] }>(
      `/api/v1/analyses/${analysisId}/generated-test-cases`,
    ),
};
