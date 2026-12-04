import { apiClient } from './api-client';
import type { ChangedFile, HealthStatus, SandboxHealthStatus } from '../types/models';

export const analysisService = {
  getHealth: () => apiClient.get<HealthStatus>('/api/v1/health'),

  getSandboxHealth: () => apiClient.get<SandboxHealthStatus>('/api/v1/health/sandbox'),

  analyzeChanges: (repositoryId: number, baselineRepositoryId?: number) =>
    apiClient.post<{ analysis_id: number; status: string }>(
      `/api/v1/repositories/${repositoryId}/analyze-changes`,
      baselineRepositoryId ? { baseline_repository_id: baselineRepositoryId } : {},
    ),

  getDiff: (analysisId: number) =>
    apiClient.get<{ analysis_id: number; files: ChangedFile[] }>(
      `/api/v1/analyses/${analysisId}/diff`,
    ),

  getOrchestrationStatus: (analysisId: number) =>
    apiClient.get<Record<string, unknown>>(`/api/v1/analyses/${analysisId}/orchestration`),
};
