import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '../services/api-client';
import { testCaseGenerationService } from '../services/test-case-generation-service';
import { testCodeGenerationService } from '../services/test-code-generation-service';

describe('testCaseGenerationService and testCodeGenerationService', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('calls testCaseGenerationService endpoints with expected paths, params, and payloads', async () => {
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({});

    await testCaseGenerationService.getGeneratedTestCases(31, {
      test_category: 'POSITIVE',
      priority: 'HIGH',
      human_review_required: true,
    });
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/analyses/31/generated-test-cases?test_category=POSITIVE&priority=HIGH&human_review_required=true',
      { signal: undefined },
    );

    await testCaseGenerationService.generateTestCases(31, {
      include_negative_cases: true,
      include_boundary_cases: false,
      max_test_cases: 25,
    });
    expect(postSpy).toHaveBeenCalledWith('/api/v1/analyses/31/agents/execute', {
      requests: [
        {
          agent_name: 'test_case_generation',
          task_input: {
            task_type: 'test_case_generation',
            parameters: {
              analysis_id: 31,
              include_negative_cases: true,
              include_boundary_cases: false,
              max_test_cases: 25,
            },
          },
        },
      ],
    });
  });

  it('calls testCodeGenerationService endpoints with expected paths, params, and payloads', async () => {
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({});

    await testCodeGenerationService.getGeneratedTestCode(31, {
      language: 'python',
      framework: 'pytest',
      validation_status: 'needs_review',
    });
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/analyses/31/generated-test-code?language=python&framework=pytest&validation_status=needs_review',
      { signal: undefined },
    );

    await testCodeGenerationService.getGeneratedTestCodeById(31, 'CODE-1');
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/analyses/31/generated-test-code/CODE-1',
      { signal: undefined },
    );

    await testCodeGenerationService.generateTestCode(31, {
      language: 'python',
      framework: 'pytest',
      max_code_artifacts: 15,
    });
    expect(postSpy).toHaveBeenCalledWith('/api/v1/analyses/31/agents/execute', {
      requests: [
        {
          agent_name: 'test_code_generation',
          task_input: {
            task_type: 'test_code_generation',
            parameters: {
              analysis_id: 31,
              language: 'python',
              framework: 'pytest',
              max_code_artifacts: 15,
            },
          },
        },
      ],
    });
  });
});
