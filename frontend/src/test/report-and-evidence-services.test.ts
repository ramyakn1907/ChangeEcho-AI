import { beforeEach, describe, expect, it, vi } from 'vitest';
import { analysisService } from '../services/analysis-service';
import { evidenceService } from '../services/evidence-service';
import { executionAnalyticsService } from '../services/execution-analytics-service';
import { impactService } from '../services/impact-service';
import { reportService } from '../services/report-service';
import { repositoryService } from '../services/repository-service';
import { riskService } from '../services/risk-service';
import { testCaseGenerationService } from '../services/test-case-generation-service';
import { testDiscoveryService } from '../services/test-discovery-service';
import { testExecutionService } from '../services/test-execution-service';
import { testStrategyService } from '../services/test-strategy-service';

describe('reportService and evidenceService', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('aggregates consolidated report using verified backend services', async () => {
    vi.spyOn(analysisService, 'getChanges').mockResolvedValue({
      analysis_id: 10,
      repository_id: 2,
      status: 'completed',
      statistics: {
        total_files: 2,
        added_files: 1,
        modified_files: 1,
        deleted_files: 0,
        renamed_files: 0,
        unchanged_files: 0,
        total_additions: 10,
        total_deletions: 2,
        total_symbol_changes: 1,
        languages: ['Python'],
      },
      files: [],
      warnings: [],
    });
    vi.spyOn(analysisService, 'getStatus').mockRejectedValue(new Error('not run'));
    vi.spyOn(analysisService, 'getComplete').mockRejectedValue(new Error('not run'));
    vi.spyOn(impactService, 'getImpact').mockRejectedValue(new Error('not run'));
    vi.spyOn(riskService, 'getRiskReport').mockRejectedValue(new Error('not run'));
    vi.spyOn(riskService, 'getRiskAssessment').mockRejectedValue(new Error('not run'));
    vi.spyOn(evidenceService, 'getEvidenceQuality').mockRejectedValue(new Error('not run'));
    vi.spyOn(testDiscoveryService, 'getSummary').mockRejectedValue(new Error('not run'));
    vi.spyOn(testStrategyService, 'getTestStrategy').mockRejectedValue(new Error('not run'));
    vi.spyOn(testCaseGenerationService, 'getGeneratedTestCases').mockRejectedValue(
      new Error('not run'),
    );
    vi.spyOn(testExecutionService, 'listForAnalysis').mockRejectedValue(new Error('not run'));
    vi.spyOn(reportService, 'getAgentExecutions').mockResolvedValue([]);
    vi.spyOn(repositoryService, 'getById').mockResolvedValue({
      id: 2,
      name: 'demo-repo',
      source_type: 'github',
      default_branch: 'main',
      ingestion_status: 'completed',
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
    });
    vi.spyOn(executionAnalyticsService, 'getFlakyTests').mockResolvedValue({
      repository_id: 2,
      total: 0,
      items: [],
    });

    const report = await reportService.loadConsolidatedReport(10);

    expect(report.analysisId).toBe(10);
    expect(report.repository?.name).toBe('demo-repo');
    expect(report.diffAnalysis?.statistics.total_files).toBe(2);
    expect(report.impactAnalysis).toBeNull();
  });

  it('aggregates evidence items per finding from impact and evidence endpoints', async () => {
    vi.spyOn(impactService, 'getImpact').mockResolvedValue({
      analysis_id: 10,
      total_findings: 1,
      statistics: {
        total_impacted_components: 1,
        direct_impacts: 1,
        indirect_impacts: 0,
        findings_by_severity: { high: 1 },
        findings_by_file: {},
        findings_by_symbol_type: {},
        average_impact_score: 80,
        highest_impact_score: 80,
        maximum_dependency_depth: 1,
        resolved_relationships: 1,
        unresolved_relationships: 0,
        findings_with_incomplete_evidence: 0,
      },
      findings: [
        {
          id: 55,
          analysis_id: 10,
          affected_component: 'pricing.calc',
          affected_file_path: 'app/pricing.py',
          impact_score: 80,
          severity: 'high',
          impact_type: 'direct',
          dependency_distance: 1,
          confidence: 90,
          explanation: 'Direct call',
          impact_path: {
            path_nodes: [],
            relationship_types: [],
            source_file_paths: [],
            depth: 1,
            changed_symbol: {},
          },
          metadata: {},
        },
      ],
      warnings: [],
    });
    vi.spyOn(evidenceService, 'getEvidenceQuality').mockResolvedValue({
      analysis_id: 10,
      total_findings: 1,
      average_confidence_score: 90,
      evidence_quality_distribution: { strong: 1 },
      total_issues: 0,
      low_confidence_finding_ids: [],
      assessments: [
        {
          finding_id: 55,
          affected_component: 'pricing.calc',
          strength: 'strong',
          confidence_score: 90,
          total_records: 1,
          unique_records: 1,
          duplicate_records: 0,
          summary: 'Strong',
          issues: [],
        },
      ],
      issues: [],
    });
    vi.spyOn(evidenceService, 'getEvidenceIssues').mockResolvedValue([]);
    vi.spyOn(impactService, 'getFindingEvidence').mockResolvedValue([
      {
        id: 7,
        source_type: 'GIT_SOURCE_CODE',
        source_reference: 'app/pricing.py:12',
        content: 'def calc(): return 1',
        confidence: 90,
        metadata: {},
      },
    ]);

    const res = await evidenceService.getAggregatedEvidence(10);

    expect(res.items).toHaveLength(1);
    expect(res.items[0].evidence_id).toBe('EV-7');
    expect(res.items[0].classification).toBe('strong');
    expect(res.items[0].source_type).toBe('GIT_SOURCE_CODE');
  });
});
