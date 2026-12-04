import { apiClient } from './api-client';
import type { ImpactFinding, RiskFinding } from '../types/models';

export const impactService = {
  analyzeImpact: (analysisId: number) =>
    apiClient.post<{ analysis_id: number; findings: ImpactFinding[] }>(
      `/api/v1/analyses/${analysisId}/analyze-impact`,
      {},
    ),

  getImpact: (analysisId: number) =>
    apiClient.get<{ analysis_id: number; findings: ImpactFinding[] }>(
      `/api/v1/analyses/${analysisId}/impact`,
    ),

  analyzeRisk: (analysisId: number) =>
    apiClient.post<Record<string, unknown>>(`/api/v1/analyses/${analysisId}/analyze-risk`, {}),

  getRiskAssessment: (analysisId: number) =>
    apiClient.get<{ output?: { risk_items?: RiskFinding[] } }>(
      `/api/v1/analyses/${analysisId}/risk-assessment`,
    ),
};
