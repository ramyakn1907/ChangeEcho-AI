import { apiClient } from './api-client';
import { analysisService } from './analysis-service';
import { evidenceService } from './evidence-service';
import { executionAnalyticsService } from './execution-analytics-service';
import { impactService } from './impact-service';
import { repositoryService } from './repository-service';
import { riskService } from './risk-service';
import { testCaseGenerationService } from './test-case-generation-service';
import { testDiscoveryService } from './test-discovery-service';
import { testExecutionService } from './test-execution-service';
import { testStrategyService } from './test-strategy-service';
import type {
  AgentExecutionRecord,
  ConsolidatedAnalysisReport,
} from '../types/models';

export const reportService = {
  getAgentExecutions: (analysisId: number, signal?: AbortSignal) =>
    apiClient.get<AgentExecutionRecord[]>(`/api/v1/analyses/${analysisId}/agents`, { signal }),

  loadConsolidatedReport: async (
    analysisId: number,
    signal?: AbortSignal,
  ): Promise<ConsolidatedAnalysisReport> => {
    const [
      diffRes,
      statusRes,
      completeRes,
      impactRes,
      riskRes,
      riskAssessRes,
      evidenceRes,
      discoverySummaryRes,
      strategyRes,
      casesRes,
      executionsRes,
      agentsRes,
    ] = await Promise.allSettled([
      analysisService.getChanges(analysisId),
      analysisService.getStatus(analysisId),
      analysisService.getComplete(analysisId),
      impactService.getImpact(analysisId),
      riskService.getRiskReport(analysisId),
      riskService.getRiskAssessment(analysisId),
      evidenceService.getEvidenceQuality(analysisId),
      testDiscoveryService.getSummary(analysisId),
      testStrategyService.getTestStrategy(analysisId),
      testCaseGenerationService.getGeneratedTestCases(analysisId),
      testExecutionService.listForAnalysis(analysisId, undefined, signal),
      reportService.getAgentExecutions(analysisId, signal),
    ]);

    const diffAnalysis = diffRes.status === 'fulfilled' ? diffRes.value : null;
    const pipelineStatus = statusRes.status === 'fulfilled' ? statusRes.value : null;
    const completeAnalysis = completeRes.status === 'fulfilled' ? completeRes.value : null;

    if (!diffAnalysis && !pipelineStatus && !completeAnalysis) {
      throw diffRes.status === 'rejected'
        ? diffRes.reason
        : new Error(`Analysis #${analysisId} was not found.`);
    }

    const repoId =
      diffAnalysis?.repository_id ??
      pipelineStatus?.repository_id ??
      completeAnalysis?.repository_id ??
      null;

    let repository = null;
    let flakyCandidates: ConsolidatedAnalysisReport['flakyCandidates'] = [];
    if (repoId) {
      const [repoResult, flakyResult] = await Promise.allSettled([
        repositoryService.getById(repoId),
        executionAnalyticsService.getFlakyTests(repoId),
      ]);
      repository = repoResult.status === 'fulfilled' ? repoResult.value : null;
      flakyCandidates = flakyResult.status === 'fulfilled' ? flakyResult.value.items : [];
    }

    return {
      analysisId,
      repository,
      diffAnalysis,
      pipelineStatus,
      completeAnalysis,
      impactAnalysis: impactRes.status === 'fulfilled' ? impactRes.value : null,
      riskReport: riskRes.status === 'fulfilled' ? riskRes.value : null,
      riskAssessment: riskAssessRes.status === 'fulfilled' ? riskAssessRes.value : null,
      evidenceAssessment: evidenceRes.status === 'fulfilled' ? evidenceRes.value : null,
      testDiscoverySummary:
        discoverySummaryRes.status === 'fulfilled' ? discoverySummaryRes.value : null,
      testStrategy: strategyRes.status === 'fulfilled' ? strategyRes.value : null,
      generatedTestCases: casesRes.status === 'fulfilled' ? casesRes.value : null,
      executions: executionsRes.status === 'fulfilled' ? executionsRes.value.items : [],
      agentExecutions: agentsRes.status === 'fulfilled' ? agentsRes.value : [],
      flakyCandidates,
    };
  },
};
