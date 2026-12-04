import { apiClient } from './api-client';
import type {
  ExcludedTest,
  PrioritizedTest,
  PrioritizeTestsRequest,
  RegressionPlan,
  SelectedTest,
} from '../types/models';

export interface GetPrioritizedTestsParams {
  category?: string;
  framework?: string;
  limit?: number;
  offset?: number;
}

export const testPrioritizationService = {
  prioritizeTests: (analysisId: number, payload: PrioritizeTestsRequest = {}) =>
    apiClient.post<RegressionPlan>(`/api/v1/analyses/${analysisId}/prioritize-tests`, payload),

  getPrioritizedTests: (analysisId: number, params?: GetPrioritizedTestsParams) => {
    const search = new URLSearchParams();
    if (params?.category) search.set('category', params.category);
    if (params?.framework) search.set('framework', params.framework);
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    if (params?.offset !== undefined) search.set('offset', String(params.offset));
    const qs = search.toString();
    return apiClient.get<{
      analysis_id: number;
      total: number;
      filtered: number;
      items: PrioritizedTest[];
    }>(`/api/v1/analyses/${analysisId}/prioritized-tests${qs ? `?${qs}` : ''}`);
  },

  listRegressionPlans: (analysisId: number, limit = 50, offset = 0) =>
    apiClient.get<{ analysis_id: number; total: number; items: RegressionPlan[] }>(
      `/api/v1/analyses/${analysisId}/regression-plans?limit=${limit}&offset=${offset}`,
    ),

  getRegressionPlan: (planId: number) =>
    apiClient.get<RegressionPlan>(`/api/v1/regression-plans/${planId}`),

  getSelectedTests: (planId: number, limit = 100, offset = 0) =>
    apiClient.get<{ plan_id: number; total: number; items: SelectedTest[] }>(
      `/api/v1/regression-plans/${planId}/selected-tests?limit=${limit}&offset=${offset}`,
    ),

  getExcludedTests: (planId: number, limit = 100, offset = 0) =>
    apiClient.get<{ plan_id: number; total: number; items: ExcludedTest[] }>(
      `/api/v1/regression-plans/${planId}/excluded-tests?limit=${limit}&offset=${offset}`,
    ),
};
