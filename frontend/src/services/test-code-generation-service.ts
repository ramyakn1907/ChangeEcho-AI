import { apiClient } from './api-client';
import type {
  GeneratedTestCodeResponse,
  TestCodeArtifact,
  TestCodeGenerationRequest,
} from '../types/models';

export interface GetGeneratedTestCodeParams {
  language?: string;
  framework?: string;
  validation_status?: string;
  generation_mode?: string;
  human_review_required?: boolean;
  limit?: number;
  offset?: number;
}

export const testCodeGenerationService = {
  getGeneratedTestCode: (
    analysisId: number,
    params?: GetGeneratedTestCodeParams,
    signal?: AbortSignal,
  ) => {
    const search = new URLSearchParams();
    if (params?.language) search.set('language', params.language);
    if (params?.framework) search.set('framework', params.framework);
    if (params?.validation_status) search.set('validation_status', params.validation_status);
    if (params?.generation_mode) search.set('generation_mode', params.generation_mode);
    if (params?.human_review_required !== undefined) {
      search.set('human_review_required', String(params.human_review_required));
    }
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    if (params?.offset !== undefined) search.set('offset', String(params.offset));
    const qs = search.toString();
    return apiClient.get<GeneratedTestCodeResponse>(
      `/api/v1/analyses/${analysisId}/generated-test-code${qs ? `?${qs}` : ''}`,
      { signal },
    );
  },

  getGeneratedTestCodeById: (analysisId: number, codeId: string, signal?: AbortSignal) =>
    apiClient.get<TestCodeArtifact>(
      `/api/v1/analyses/${analysisId}/generated-test-code/${encodeURIComponent(codeId)}`,
      { signal },
    ),

  generateTestCode: (
    analysisId: number,
    options: Omit<TestCodeGenerationRequest, 'analysis_id'> = {},
  ) =>
    apiClient.post<Record<string, unknown>>(
      `/api/v1/analyses/${analysisId}/agents/execute`,
      {
        requests: [
          {
            agent_name: 'test_code_generation',
            task_input: {
              task_type: 'test_code_generation',
              parameters: {
                analysis_id: analysisId,
                language: options.language ?? 'python',
                framework: options.framework ?? 'pytest',
                max_code_artifacts: options.max_code_artifacts ?? 40,
              },
            },
          },
        ],
      },
    ),
};
