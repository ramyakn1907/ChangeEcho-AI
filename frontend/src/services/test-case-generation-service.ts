import { apiClient } from './api-client';
import type {
  GeneratedTestCasesResponse,
  TestCaseGenerationRequest,
} from '../types/models';

export interface GetGeneratedTestCasesParams {
  test_category?: string;
  priority?: string;
  human_review_required?: boolean;
  generation_mode?: string;
  limit?: number;
  offset?: number;
}

export const testCaseGenerationService = {
  getGeneratedTestCases: (
    analysisId: number,
    params?: GetGeneratedTestCasesParams,
    signal?: AbortSignal,
  ) => {
    const search = new URLSearchParams();
    if (params?.test_category) search.set('test_category', params.test_category);
    if (params?.priority) search.set('priority', params.priority);
    if (params?.human_review_required !== undefined) {
      search.set('human_review_required', String(params.human_review_required));
    }
    if (params?.generation_mode) search.set('generation_mode', params.generation_mode);
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    if (params?.offset !== undefined) search.set('offset', String(params.offset));
    const qs = search.toString();
    return apiClient.get<GeneratedTestCasesResponse>(
      `/api/v1/analyses/${analysisId}/generated-test-cases${qs ? `?${qs}` : ''}`,
      { signal },
    );
  },

  generateTestCases: (
    analysisId: number,
    options: Omit<TestCaseGenerationRequest, 'analysis_id'> = {},
  ) =>
    apiClient.post<Record<string, unknown>>(
      `/api/v1/analyses/${analysisId}/agents/execute`,
      {
        requests: [
          {
            agent_name: 'test_case_generation',
            task_input: {
              task_type: 'test_case_generation',
              parameters: {
                analysis_id: analysisId,
                include_negative_cases: options.include_negative_cases ?? true,
                include_boundary_cases: options.include_boundary_cases ?? true,
                max_test_cases: options.max_test_cases ?? 60,
              },
            },
          },
        ],
      },
    ),
};
