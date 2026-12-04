import { apiClient } from './api-client';
import type {
  AnalyzeChangesRequest,
  CompleteAnalysisResponse,
  DiffAnalysisResponse,
  DiffStatistics,
  FileChange,
  HealthStatus,
  PipelineStatusResponse,
  SandboxHealthStatus,
} from '../types/models';

export const analysisService = {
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

  getStatus: (analysisId: number) =>
    apiClient.get<PipelineStatusResponse>(`/api/v1/analyses/${analysisId}/status`),

  getComplete: (analysisId: number, limit = 100, offset = 0) =>
    apiClient.get<CompleteAnalysisResponse>(
      `/api/v1/analyses/${analysisId}/complete?limit=${limit}&offset=${offset}`,
    ),
};
