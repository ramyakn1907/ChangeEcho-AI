import { apiClient } from './api-client';
import { impactService } from './impact-service';
import type {
  AggregatedEvidenceItem,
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

  getAggregatedEvidence: async (
    analysisId: number,
  ): Promise<{
    items: AggregatedEvidenceItem[];
    assessment: EvidenceAssessmentResponse | null;
    issues: EvidenceIssue[];
  }> => {
    const [impactRes, assessmentRes, issuesRes] = await Promise.allSettled([
      impactService.getImpact(analysisId),
      evidenceService.getEvidenceQuality(analysisId),
      evidenceService.getEvidenceIssues(analysisId),
    ]);

    if (impactRes.status === 'rejected') {
      throw impactRes.reason;
    }

    const assessment = assessmentRes.status === 'fulfilled' ? assessmentRes.value : null;
    const issues = issuesRes.status === 'fulfilled' ? issuesRes.value : [];
    const findings = impactRes.value.findings;

    const evidencePerFinding = await Promise.allSettled(
      findings.map((f) => impactService.getFindingEvidence(analysisId, f.id)),
    );

    const items: AggregatedEvidenceItem[] = [];
    findings.forEach((finding, idx) => {
      const evResult = evidencePerFinding[idx];
      const records = evResult.status === 'fulfilled' ? evResult.value : [];
      const quality = assessment?.assessments.find((a) => a.finding_id === finding.id);
      const findingIssues = issues.filter((i) => i.finding_id === finding.id);

      records.forEach((rec, recIdx) => {
        items.push({
          evidence_id: rec.id != null ? `EV-${rec.id}` : `EV-F${finding.id}-${recIdx + 1}`,
          numeric_id: rec.id ?? null,
          analysis_id: analysisId,
          finding_id: finding.id,
          affected_component: finding.affected_component,
          affected_file_path: finding.affected_file_path,
          source_type: rec.source_type,
          source_reference: rec.source_reference,
          content: rec.content,
          confidence: rec.confidence,
          classification: quality?.strength ?? (rec.confidence >= 80 ? 'strong' : rec.confidence >= 60 ? 'moderate' : 'weak'),
          created_at: rec.created_at ?? null,
          metadata: rec.metadata ?? {},
          issues: findingIssues,
        });
      });
    });

    return { items, assessment, issues };
  },
};
