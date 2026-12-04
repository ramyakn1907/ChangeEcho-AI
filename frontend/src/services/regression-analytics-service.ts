import { apiClient } from './api-client';
import type {
  ComparePeriodsRequest,
  RegressionComparison,
  RegressionPattern,
} from '../types/models';

export const regressionAnalyticsService = {
  getRegressionPatterns: (
    repositoryId: number,
    limit = 100,
    offset = 0,
    signal?: AbortSignal,
  ) =>
    apiClient.get<{
      repository_id: number;
      total: number;
      items: RegressionPattern[];
    }>(
      `/api/v1/repositories/${repositoryId}/regression-patterns?limit=${limit}&offset=${offset}`,
      { signal },
    ),

  comparePeriods: (repositoryId: number, payload: ComparePeriodsRequest) =>
    apiClient.post<RegressionComparison>(
      `/api/v1/repositories/${repositoryId}/execution-analytics/compare`,
      payload,
    ),
};
