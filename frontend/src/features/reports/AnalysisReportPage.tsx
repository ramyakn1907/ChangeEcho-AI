import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, Download, Printer, RefreshCw } from 'lucide-react';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { PageHeader } from '../../components/common/PageHeader';
import { ErrorState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import { ToastNotification, type ToastMessage } from '../../components/feedback/ToastNotification';
import { reportService } from '../../services/report-service';
import type { ConsolidatedAnalysisReport } from '../../types/models';
import { AgentInsightsPanel } from './AgentInsightsPanel';
import { ChangeSummaryPanel } from './ChangeSummaryPanel';
import { ExecutiveSummaryPanel } from './ExecutiveSummaryPanel';
import { buildSafePrintableHtml, exportReportAsJson } from './reportExport';
import { ReportEvidencePanel } from './ReportEvidencePanel';
import { ReportMetadataPanel } from './ReportMetadataPanel';
import { RiskSummaryPanel } from './RiskSummaryPanel';
import { TestQualitySummaryPanel } from './TestQualitySummaryPanel';

export const AnalysisReportPage: React.FC = () => {
  const { analysisId } = useParams();
  const id = Number(analysisId);

  const [report, setReport] = useState<ConsolidatedAnalysisReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastMessage | null>(null);

  const loadReport = useCallback(async () => {
    if (!Number.isFinite(id) || id <= 0) {
      setError('Invalid analysis ID');
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const data = await reportService.loadConsolidatedReport(id);
      setReport(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load analysis report.');
      setReport(null);
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void loadReport();
  }, [loadReport]);

  const handleExportJson = () => {
    if (!report) return;
    exportReportAsJson(report);
    setToast({ type: 'success', message: `Exported Analysis #${report.analysisId} report as JSON.` });
  };

  const handleExportPrintableHtml = () => {
    if (!report) return;
    const html = buildSafePrintableHtml(report);
    const blob = new Blob([html], { type: 'text/html;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `changeecho-analysis-${report.analysisId}-report.html`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
    setToast({
      type: 'success',
      message: `Exported printable HTML report for Analysis #${report.analysisId}.`,
    });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Analysis Report #${analysisId ?? ''}`}
        description="Consolidated executive summary, change footprint, impact & risk, test quality, and evidence."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {Number.isFinite(id) && id > 0 && (
              <Link
                to={`/analysis/${id}`}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                Analysis #{id}
              </Link>
            )}
            <Button variant="secondary" disabled={loading} onClick={() => void loadReport()}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
            <Button variant="secondary" disabled={!report} onClick={handleExportJson}>
              <Download className="h-3.5 w-3.5" />
              Export JSON
            </Button>
            <Button variant="primary" disabled={!report} onClick={handleExportPrintableHtml}>
              <Printer className="h-3.5 w-3.5" />
              Export Printable HTML
            </Button>
          </div>
        }
      />

      <ToastNotification toast={toast} onDismiss={() => setToast(null)} />

      {loading ? (
        <Card>
          <SkeletonLoader lines={6} />
        </Card>
      ) : error ? (
        <ErrorState title="Failed to load analysis report" message={error} onRetry={loadReport} />
      ) : report ? (
        <div className="space-y-6">
          <ExecutiveSummaryPanel report={report} />
          <ChangeSummaryPanel report={report} />
          <RiskSummaryPanel report={report} />
          <TestQualitySummaryPanel report={report} />
          <AgentInsightsPanel agentExecutions={report.agentExecutions} />
          <ReportEvidencePanel report={report} />
          <ReportMetadataPanel report={report} />
        </div>
      ) : null}
    </div>
  );
};
