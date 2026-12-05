import { apiClient } from './api-client';
import type {
  AnalysisListResponse,
  AnalysisStatus,
  AnalyzeChangesRequest,
  CompleteAnalysisResponse,
  DiffAnalysisResponse,
  DiffStatistics,
  FileChange,
  HealthStatus,
  PipelineStatusResponse,
  SandboxHealthStatus,
} from '../types/models';

export interface ListAnalysesParams {
  repositoryId?: number;
  status?: AnalysisStatus;
  skip?: number;
  limit?: number;
  signal?: AbortSignal;
}

export const analysisService = {
  /** List persisted analyses (newest first). Use returned IDs; never assume an analysis ID. */
  listAnalyses: ({ repositoryId, status, skip = 0, limit = 20, signal }: ListAnalysesParams = {}) => {
    const search = new URLSearchParams({ skip: String(skip), limit: String(limit) });
    if (repositoryId !== undefined) search.set('repository_id', String(repositoryId));
    if (status) search.set('status', status);
    return apiClient.get<AnalysisListResponse>(`/api/v1/analyses?${search.toString()}`, { signal });
  },

  getHealth: () => apiClient.get<HealthStatus>('/api/v1/health'),

  getSandboxHealth: () => apiClient.get<SandboxHealthStatus>('/api/v1/health/sandbox'),

  analyzeChanges: (repositoryId: number, payload: AnalyzeChangesRequest = {}) =>
    apiClient.post<DiffAnalysisResponse>(
      `/api/v1/repositories/${repositoryId}/analyze-changes`,
      payload,
    ),

  getChanges: (analysisId: number) =>
    apiClient.get<DiffAnalysisResponse>(`/api/v1/analyses/${analysisId}/changes`),

  getDiff: (analysisId: number) =>
    apiClient.get<FileChange[]>(`/api/v1/analyses/${analysisId}/diff`),

  getStatistics: (analysisId: number) =>
    apiClient.get<DiffStatistics>(`/api/v1/analyses/${analysisId}/statistics`),

  getStatus: (analysisId: number, signal?: AbortSignal) => {
    const path = `/api/v1/analyses/${analysisId}/status`;
    return signal
      ? apiClient.get<PipelineStatusResponse>(path, { signal })
      : apiClient.get<PipelineStatusResponse>(path);
  },

  getComplete: (analysisId: number, limit = 100, offset = 0) =>
    apiClient.get<CompleteAnalysisResponse>(
      `/api/v1/analyses/${analysisId}/complete?limit=${limit}&offset=${offset}`,
    ),
};
