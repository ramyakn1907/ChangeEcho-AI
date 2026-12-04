import { apiClient } from './api-client';
import type {
  CoverageGap,
  DiscoveredTest,
  TestDiscoveryResult,
  TestDiscoverySummary,
  TestSourceMapping,
} from '../types/models';

export interface GetDiscoveredTestsParams {
  framework?: string;
  language?: string;
  discovery_method?: string;
  limit?: number;
  offset?: number;
}

export interface GetCoverageGapsParams {
  category?: string;
  priority?: string;
  limit?: number;
  offset?: number;
}

export const testDiscoveryService = {
  discoverTests: (analysisId: number, workspacePath?: string) => {
    const qs = workspacePath ? `?workspace_path=${encodeURIComponent(workspacePath)}` : '';
    return apiClient.post<TestDiscoveryResult>(
      `/api/v1/analyses/${analysisId}/discover-tests${qs}`,
      {},
    );
  },

  getDiscoveredTests: (analysisId: number, params?: GetDiscoveredTestsParams) => {
    const search = new URLSearchParams();
    if (params?.framework) search.set('framework', params.framework);
    if (params?.language) search.set('language', params.language);
    if (params?.discovery_method) search.set('discovery_method', params.discovery_method);
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    if (params?.offset !== undefined) search.set('offset', String(params.offset));
    const qs = search.toString();
    return apiClient.get<{
      analysis_id: number;
      total: number;
      filtered: number;
      items: DiscoveredTest[];
    }>(`/api/v1/analyses/${analysisId}/discovered-tests${qs ? `?${qs}` : ''}`);
  },

  getTestMappings: (analysisId: number, limit = 100, offset = 0) =>
    apiClient.get<{ analysis_id: number; total: number; items: TestSourceMapping[] }>(
      `/api/v1/analyses/${analysisId}/test-mappings?limit=${limit}&offset=${offset}`,
    ),

  getCoverageGaps: (analysisId: number, params?: GetCoverageGapsParams) => {
    const search = new URLSearchParams();
    if (params?.category) search.set('category', params.category);
    if (params?.priority) search.set('priority', params.priority);
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    if (params?.offset !== undefined) search.set('offset', String(params.offset));
    const qs = search.toString();
    return apiClient.get<{
      analysis_id: number;
      total: number;
      filtered: number;
      items: CoverageGap[];
    }>(`/api/v1/analyses/${analysisId}/coverage-gaps${qs ? `?${qs}` : ''}`);
  },

  getSummary: (analysisId: number) =>
    apiClient.get<TestDiscoverySummary>(`/api/v1/analyses/${analysisId}/test-discovery-summary`),
};
