import { apiClient } from './api-client';
import type {
  AnalysisReport,
  EvidenceAssessmentResponse,
  EvidenceIssue,
  EvidenceRecord,
} from '../types/models';

export interface GetEvidenceQualityParams {
  min_confidence?: number;
  max_confidence?: number;
  limit?: number;
  offset?: number;
}

export const evidenceService = {
  getEvidenceForAnalysis: (analysisId: number) =>
    apiClient.get<{ analysis_id: number; records: EvidenceRecord[] }>(
      `/api/v1/analyses/${analysisId}/evidence`,
    ),

  getExecutionReports: (analysisId: number, limit = 50, offset = 0) =>
    apiClient.get<{ analysis_id: number; total: number; items: AnalysisReport[] }>(
      `/api/v1/analyses/${analysisId}/execution-reports?limit=${limit}&offset=${offset}`,
    ),

  assessEvidence: (analysisId: number) =>
    apiClient.post<EvidenceAssessmentResponse>(
      `/api/v1/analyses/${analysisId}/assess-evidence`,
      {},
    ),

  getEvidenceQuality: (analysisId: number, params?: GetEvidenceQualityParams) => {
    const search = new URLSearchParams();
    if (params?.min_confidence !== undefined) {
      search.set('min_confidence', String(params.min_confidence));
    }
    if (params?.max_confidence !== undefined) {
      search.set('max_confidence', String(params.max_confidence));
    }
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    if (params?.offset !== undefined) search.set('offset', String(params.offset));
    const qs = search.toString();
    return apiClient.get<EvidenceAssessmentResponse>(
      `/api/v1/analyses/${analysisId}/evidence-quality${qs ? `?${qs}` : ''}`,
    );
  },

  getEvidenceIssues: (analysisId: number) =>
    apiClient.get<EvidenceIssue[]>(`/api/v1/analyses/${analysisId}/evidence-issues`),
};
