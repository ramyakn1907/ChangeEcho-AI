import React from 'react';
import { Card } from '../../components/common/Card';
import { MetricCard } from '../../components/common/MetricCard';
import { SectionHeader } from '../../components/common/PageHeader';
import { StatusIndicator } from '../../components/common/StatusIndicator';
import type { ConsolidatedAnalysisReport } from '../../types/models';

export interface ExecutiveSummaryPanelProps {
  report: ConsolidatedAnalysisReport;
}

export const ExecutiveSummaryPanel: React.FC<ExecutiveSummaryPanelProps> = ({ report }) => {
  const status =
    report.pipelineStatus?.status ?? report.diffAnalysis?.status ?? 'unknown';
  const repoName =
    report.repository?.name ??
    (report.diffAnalysis ? `Repository #${report.diffAnalysis.repository_id}` : 'Unknown');
  const diffStats = report.diffAnalysis?.statistics ?? report.completeAnalysis?.change_statistics;
  const startedAt = report.diffAnalysis?.started_at ?? report.pipelineStatus?.started_at;
  const completedAt = report.diffAnalysis?.completed_at ?? report.pipelineStatus?.completed_at;
  const overallRisk =
    report.riskAssessment?.output.release_readiness.overall_risk_level ?? null;

  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <SectionHeader
          title="Executive Summary"
          subtitle={`${repoName} · Analysis #${report.analysisId}`}
        />
        <StatusIndicator
          label={status}
          variant={
            status === 'completed'
              ? 'success'
              : status === 'failed'
                ? 'error'
                : status === 'running'
                  ? 'info'
                  : 'neutral'
          }
        />
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Changed Files"
          value={diffStats ? diffStats.total_files : null}
          unavailable={!diffStats}
        />
        <MetricCard
          label="Changed Symbols"
          value={diffStats ? diffStats.total_symbol_changes : null}
          unavailable={!diffStats}
        />
        <MetricCard
          label="Overall Risk"
          value={overallRisk}
          unavailable={!overallRisk}
          helperText={
            report.impactAnalysis
              ? `${report.impactAnalysis.total_findings} impact findings`
              : 'Impact unavailable'
          }
        />
        <MetricCard
          label="Evidence Confidence"
          value={
            report.evidenceAssessment
              ? `${report.evidenceAssessment.average_confidence_score.toFixed(1)}%`
              : null
          }
          unavailable={!report.evidenceAssessment}
          helperText={
            report.testDiscoverySummary
              ? `${report.testDiscoverySummary.total_discovered_tests} discovered tests`
              : 'Test discovery not run'
          }
        />
      </div>

      <dl className="grid grid-cols-1 gap-3 border-t border-slate-800 pt-3 text-xs sm:grid-cols-2">
        <div>
          <dt className="uppercase text-slate-400">Started At</dt>
          <dd className="mt-1 text-slate-200">
            {startedAt ? new Date(startedAt).toLocaleString() : 'Unavailable'}
          </dd>
        </div>
        <div>
          <dt className="uppercase text-slate-400">Completed At</dt>
          <dd className="mt-1 text-slate-200">
            {completedAt ? new Date(completedAt).toLocaleString() : 'Unavailable'}
          </dd>
        </div>
      </dl>
    </Card>
  );
};
