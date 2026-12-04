import { apiClient } from './api-client';
import type {
  RiskAssessmentReport,
  RiskFinding,
  RiskReportResponse,
  RiskStatistics,
} from '../types/models';

export interface GetRiskParams {
  severity?: string;
  min_confidence?: number;
  limit?: number;
  offset?: number;
}

export interface GetRiskAssessmentParams {
  severity?: string;
  risk_category?: string;
  confidence?: string;
  human_review_required?: boolean;
  limit?: number;
  offset?: number;
}

export const riskService = {
  analyzeRisk: (analysisId: number) =>
    apiClient.post<RiskReportResponse>(`/api/v1/analyses/${analysisId}/analyze-risk`, {}),

  getRiskReport: (analysisId: number, params?: GetRiskParams) => {
    const search = new URLSearchParams();
    if (params?.severity) search.set('severity', params.severity);
    if (params?.min_confidence !== undefined) {
      search.set('min_confidence', String(params.min_confidence));
    }
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    if (params?.offset !== undefined) search.set('offset', String(params.offset));
    const qs = search.toString();
    return apiClient.get<RiskReportResponse>(
      `/api/v1/analyses/${analysisId}/risk${qs ? `?${qs}` : ''}`,
    );
  },

  getStatistics: (analysisId: number) =>
    apiClient.get<RiskStatistics>(`/api/v1/analyses/${analysisId}/risk/statistics`),

  getFindingRisk: (analysisId: number, findingId: number) =>
    apiClient.get<RiskFinding>(`/api/v1/analyses/${analysisId}/risk/${findingId}`),

  getRiskAssessment: (analysisId: number, params?: GetRiskAssessmentParams) => {
    const search = new URLSearchParams();
    if (params?.severity) search.set('severity', params.severity);
    if (params?.risk_category) search.set('risk_category', params.risk_category);
    if (params?.confidence) search.set('confidence', params.confidence);
    if (params?.human_review_required !== undefined) {
      search.set('human_review_required', String(params.human_review_required));
    }
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    if (params?.offset !== undefined) search.set('offset', String(params.offset));
    const qs = search.toString();
    return apiClient.get<RiskAssessmentReport>(
      `/api/v1/analyses/${analysisId}/risk-assessment${qs ? `?${qs}` : ''}`,
    );
  },
};
