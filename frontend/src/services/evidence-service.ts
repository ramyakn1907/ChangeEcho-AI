import { apiClient } from './api-client';
import type { AnalysisReport, EvidenceRecord } from '../types/models';

export const evidenceService = {
  getEvidenceForAnalysis: (analysisId: number) =>
    apiClient.get<{ analysis_id: number; records: EvidenceRecord[] }>(
      `/api/v1/analyses/${analysisId}/evidence`,
    ),

  getExecutionReports: (analysisId: number, limit = 50, offset = 0) =>
    apiClient.get<{ analysis_id: number; total: number; items: AnalysisReport[] }>(
      `/api/v1/analyses/${analysisId}/execution-reports?limit=${limit}&offset=${offset}`,
    ),
};
