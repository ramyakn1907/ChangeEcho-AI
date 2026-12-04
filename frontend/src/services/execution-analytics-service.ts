import { apiClient } from './api-client';
import type {
  AnalyticsPeriod,
  AnalyticsReportPersistedResponse,
  ExecutionAnalytics,
  ExecutionTrend,
  FlakyTestCandidate,
  TestReliabilityMetric,
} from '../types/models';

export interface RepositoryAnalyticsParams {
  period?: AnalyticsPeriod;
  start_date?: string;
  end_date?: string;
}

export const executionAnalyticsService = {
  getForRepository: (
    repositoryId: number,
    params?: RepositoryAnalyticsParams,
    signal?: AbortSignal,
  ) => {
    const search = new URLSearchParams();
    if (params?.period) search.set('period', params.period);
    if (params?.start_date) search.set('start_date', params.start_date);
    if (params?.end_date) search.set('end_date', params.end_date);
    const qs = search.toString();
    return apiClient.get<ExecutionAnalytics>(
      `/api/v1/repositories/${repositoryId}/execution-analytics${qs ? `?${qs}` : ''}`,
      { signal },
    );
  },

  getForAnalysis: (analysisId: number, signal?: AbortSignal) =>
    apiClient.get<AnalyticsReportPersistedResponse>(
      `/api/v1/analyses/${analysisId}/execution-analytics`,
      { signal },
    ),

  generateForAnalysis: (analysisId: number, payload: Record<string, unknown> = {}) =>
    apiClient.post<AnalyticsReportPersistedResponse>(
      `/api/v1/analyses/${analysisId}/execution-analytics`,
      payload,
    ),

  getByReportId: (reportId: number, signal?: AbortSignal) =>
    apiClient.get<AnalyticsReportPersistedResponse>(`/api/v1/execution-analytics/${reportId}`, {
      signal,
    }),

  getTrends: (repositoryId: number, period?: AnalyticsPeriod, signal?: AbortSignal) => {
    const qs = period ? `?period=${encodeURIComponent(period)}` : '';
    return apiClient.get<ExecutionTrend>(
      `/api/v1/repositories/${repositoryId}/execution-trends${qs}`,
      { signal },
    );
  },

  getFlakyTests: (
    repositoryId: number,
    params?: { min_observations?: number; limit?: number; offset?: number },
    signal?: AbortSignal,
  ) => {
    const search = new URLSearchParams();
    if (params?.min_observations !== undefined) {
      search.set('min_observations', String(params.min_observations));
    }
    search.set('limit', String(params?.limit ?? 100));
    search.set('offset', String(params?.offset ?? 0));
    return apiClient.get<{
      repository_id: number;
      total: number;
      items: FlakyTestCandidate[];
    }>(`/api/v1/repositories/${repositoryId}/flaky-tests?${search.toString()}`, { signal });
  },

  getTestReliability: (repositoryId: number, limit = 100, offset = 0, signal?: AbortSignal) =>
    apiClient.get<{
      repository_id: number;
      total: number;
      items: TestReliabilityMetric[];
    }>(
      `/api/v1/repositories/${repositoryId}/test-reliability?limit=${limit}&offset=${offset}`,
      { signal },
    ),
};
