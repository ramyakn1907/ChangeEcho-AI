import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '../services/api-client';
import { evidenceService } from '../services/evidence-service';
import { impactService } from '../services/impact-service';
import { riskService } from '../services/risk-service';

describe('impactService, riskService, and evidenceService', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('calls impactService endpoints with expected paths and query params', async () => {
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({});
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});

    await impactService.analyzeImpact(12);
    expect(postSpy).toHaveBeenCalledWith('/api/v1/analyses/12/analyze-impact', {});

    await impactService.getImpact(12, { severity: 'high', impact_type: 'direct', limit: 25, offset: 0 });
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/analyses/12/impact?severity=high&impact_type=direct&limit=25&offset=0',
    );

    await impactService.getStatistics(12);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/12/impact/statistics');

    await impactService.getFinding(12, 5);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/12/impact/5');

    await impactService.getFindingEvidence(12, 5);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/12/impact/5/evidence');

    await impactService.getFindingPath(12, 5);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/12/impact/5/path');

    await impactService.getDependencyImpact(12, 50, 10);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/12/dependency-impact?limit=50&offset=10');
  });

  it('calls riskService endpoints with expected paths and query params', async () => {
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({});
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});

    await riskService.analyzeRisk(12);
    expect(postSpy).toHaveBeenCalledWith('/api/v1/analyses/12/analyze-risk', {});

    await riskService.getRiskReport(12, { severity: 'critical', min_confidence: 60 });
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/analyses/12/risk?severity=critical&min_confidence=60',
    );

    await riskService.getStatistics(12);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/12/risk/statistics');

    await riskService.getFindingRisk(12, 5);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/12/risk/5');

    await riskService.getRiskAssessment(12, {
      severity: 'high',
      risk_category: 'REGRESSION',
      human_review_required: true,
    });
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/analyses/12/risk-assessment?severity=high&risk_category=REGRESSION&human_review_required=true',
    );
  });

  it('calls evidenceService endpoints with expected paths and query params', async () => {
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({});
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});

    await evidenceService.assessEvidence(12);
    expect(postSpy).toHaveBeenCalledWith('/api/v1/analyses/12/assess-evidence', {});

    await evidenceService.getEvidenceQuality(12, { min_confidence: 20, max_confidence: 80 });
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/analyses/12/evidence-quality?min_confidence=20&max_confidence=80',
    );

    await evidenceService.getEvidenceIssues(12);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/12/evidence-issues');
  });
});
