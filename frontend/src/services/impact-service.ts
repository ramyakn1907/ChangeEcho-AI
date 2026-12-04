import { apiClient } from './api-client';
import type {
  DependencyImpactReport,
  ImpactAnalysisResponse,
  ImpactEvidence,
  ImpactFinding,
  ImpactPath,
  ImpactStatistics,
} from '../types/models';

export interface GetImpactParams {
  severity?: string;
  impact_type?: string;
  limit?: number;
  offset?: number;
}

export const impactService = {
  analyzeImpact: (analysisId: number) =>
    apiClient.post<ImpactAnalysisResponse>(`/api/v1/analyses/${analysisId}/analyze-impact`, {}),

  getImpact: (analysisId: number, params?: GetImpactParams) => {
    const search = new URLSearchParams();
    if (params?.severity) search.set('severity', params.severity);
    if (params?.impact_type) search.set('impact_type', params.impact_type);
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    if (params?.offset !== undefined) search.set('offset', String(params.offset));
    const qs = search.toString();
    return apiClient.get<ImpactAnalysisResponse>(
      `/api/v1/analyses/${analysisId}/impact${qs ? `?${qs}` : ''}`,
    );
  },

  getStatistics: (analysisId: number) =>
    apiClient.get<ImpactStatistics>(`/api/v1/analyses/${analysisId}/impact/statistics`),

  getFinding: (analysisId: number, findingId: number) =>
    apiClient.get<ImpactFinding>(`/api/v1/analyses/${analysisId}/impact/${findingId}`),

  getFindingEvidence: (analysisId: number, findingId: number) =>
    apiClient.get<ImpactEvidence[]>(
      `/api/v1/analyses/${analysisId}/impact/${findingId}/evidence`,
    ),

  getFindingPath: (analysisId: number, findingId: number) =>
    apiClient.get<ImpactPath>(`/api/v1/analyses/${analysisId}/impact/${findingId}/path`),

  getDependencyImpact: (analysisId: number, limit = 100, offset = 0) =>
    apiClient.get<DependencyImpactReport>(
      `/api/v1/analyses/${analysisId}/dependency-impact?limit=${limit}&offset=${offset}`,
    ),
};
