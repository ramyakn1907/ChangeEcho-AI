import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, Network, RefreshCw, ShieldAlert, Sparkles } from 'lucide-react';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { PageHeader } from '../../components/common/PageHeader';
import {
  EmptyState,
  ErrorState,
  SkeletonLoader,
} from '../../components/feedback/FeedbackStates';
import { ToastNotification, type ToastMessage } from '../../components/feedback/ToastNotification';
import { evidenceService } from '../../services/evidence-service';
import { impactService } from '../../services/impact-service';
import { riskService } from '../../services/risk-service';
import type {
  DependencyImpactReport,
  EvidenceAssessmentResponse,
  ImpactAnalysisResponse,
  ImpactFinding,
  RiskAssessmentReport,
  RiskReportResponse,
} from '../../types/models';
import { DependencyImpactPanel } from './DependencyImpactPanel';
import { EvidenceQualityPanel } from './EvidenceQualityPanel';
import { ImpactFindingDetailsPanel } from './ImpactFindingDetailsPanel';
import { ImpactFindingsPanel } from './ImpactFindingsPanel';
import { ImpactScorePanel } from './ImpactScorePanel';
import { RiskAnalysisPanel } from './RiskAnalysisPanel';
import { RiskAssessmentPanel } from './RiskAssessmentPanel';

type ImpactTab = 'impact' | 'dependency_impact' | 'risk' | 'evidence';

export const ImpactAnalysisPage: React.FC = () => {
  const { analysisId } = useParams();
  const id = Number(analysisId);

  const [activeTab, setActiveTab] = useState<ImpactTab>('impact');
  const [impactData, setImpactData] = useState<ImpactAnalysisResponse | null>(null);
  const [depImpactReport, setDepImpactReport] = useState<DependencyImpactReport | null>(null);
  const [riskReport, setRiskReport] = useState<RiskReportResponse | null>(null);
  const [riskAssessmentReport, setRiskAssessmentReport] =
    useState<RiskAssessmentReport | null>(null);
  const [evidenceReport, setEvidenceReport] = useState<EvidenceAssessmentResponse | null>(null);

  const [selectedFindingId, setSelectedFindingId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [runningAction, setRunningAction] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastMessage | null>(null);

  const loadAll = useCallback(async () => {
    if (!Number.isFinite(id) || id <= 0) {
      setError('Invalid analysis ID');
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const [impactRes, depRes, riskRes, riskAssessRes, evidenceRes] = await Promise.allSettled([
        impactService.getImpact(id),
        impactService.getDependencyImpact(id),
        riskService.getRiskReport(id),
        riskService.getRiskAssessment(id),
        evidenceService.getEvidenceQuality(id),
      ]);

      if (impactRes.status === 'rejected') {
        throw impactRes.reason;
      }

      const imp = impactRes.value;
      setImpactData(imp);
      setSelectedFindingId((prev) => {
        if (prev && imp.findings.some((f) => f.id === prev)) return prev;
        return imp.findings[0]?.id ?? null;
      });

      setDepImpactReport(depRes.status === 'fulfilled' ? depRes.value : null);
      setRiskReport(riskRes.status === 'fulfilled' ? riskRes.value : null);
      setRiskAssessmentReport(riskAssessRes.status === 'fulfilled' ? riskAssessRes.value : null);
      setEvidenceReport(evidenceRes.status === 'fulfilled' ? evidenceRes.value : null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load impact analysis.');
      setImpactData(null);
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleAnalyzeImpact = async () => {
    if (!Number.isFinite(id) || id <= 0 || runningAction) return;
    setRunningAction('impact');
    try {
      const res = await impactService.analyzeImpact(id);
      setImpactData(res);
      setSelectedFindingId(res.findings[0]?.id ?? null);
      setToast({
        type: 'success',
        message: `Impact analysis completed (${res.total_findings} findings).`,
      });
      await loadAll();
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : 'Impact analysis failed. Ensure change detection and dependency graph are built first.';
      setToast({ type: 'error', message: msg });
    } finally {
      setRunningAction(null);
    }
  };

  const handleAssessEvidence = async () => {
    if (!Number.isFinite(id) || id <= 0 || runningAction) return;
    setRunningAction('evidence');
    try {
      const res = await evidenceService.assessEvidence(id);
      setEvidenceReport(res);
      setToast({
        type: 'success',
        message: `Evidence quality assessed (${res.total_findings} findings evaluated).`,
      });
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Evidence assessment failed.',
      });
    } finally {
      setRunningAction(null);
    }
  };

  const handleAnalyzeRisk = async () => {
    if (!Number.isFinite(id) || id <= 0 || runningAction) return;
    setRunningAction('risk');
    try {
      const res = await riskService.analyzeRisk(id);
      setRiskReport(res);
      setToast({
        type: 'success',
        message: `Risk analysis completed (${res.total_findings} findings scored).`,
      });
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Risk analysis failed.',
      });
    } finally {
      setRunningAction(null);
    }
  };

  const selectedFinding = useMemo<ImpactFinding | null>(
    () => impactData?.findings.find((f) => f.id === selectedFindingId) ?? null,
    [impactData, selectedFindingId],
  );

  const tabs: Array<{ id: ImpactTab; label: string }> = [
    { id: 'impact', label: `Impact Findings (${impactData?.total_findings ?? 0})` },
    { id: 'dependency_impact', label: 'Dependency Impact Agent' },
    { id: 'risk', label: `Risk Analysis (${riskReport?.total_findings ?? 0})` },
    { id: 'evidence', label: `Evidence Quality (${evidenceReport?.total_issues ?? 0} issues)` },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Impact & Risk Analysis (Analysis #${analysisId ?? ''})`}
        description="Blast-radius propagation, evidence quality assessment, and deterministic + agent risk analysis."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {Number.isFinite(id) && id > 0 && (
              <>
                <Link
                  to={`/analysis/${id}`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Analysis #{id}
                </Link>
                <Link
                  to={`/analysis/${id}/dependencies`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
                >
                  <Network className="h-3.5 w-3.5" />
                  Dependency Graph
                </Link>
              </>
            )}
            <Button
              variant="secondary"
              disabled={loading || runningAction !== null}
              onClick={() => void loadAll()}
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
            <Button
              variant="primary"
              disabled={runningAction !== null}
              onClick={() => void handleAnalyzeImpact()}
            >
              <Sparkles className="h-3.5 w-3.5" />
              {runningAction === 'impact' ? 'Analyzing Impact...' : 'Analyze Impact'}
            </Button>
            <Button
              variant="secondary"
              disabled={runningAction !== null || (impactData?.total_findings ?? 0) === 0}
              onClick={() => void handleAssessEvidence()}
            >
              {runningAction === 'evidence' ? 'Assessing...' : 'Assess Evidence'}
            </Button>
            <Button
              variant="secondary"
              disabled={runningAction !== null || (impactData?.total_findings ?? 0) === 0}
              onClick={() => void handleAnalyzeRisk()}
            >
              <ShieldAlert className="h-3.5 w-3.5" />
              {runningAction === 'risk' ? 'Analyzing Risk...' : 'Analyze Risk'}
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
        <ErrorState title="Failed to load impact analysis" message={error} onRetry={loadAll} />
      ) : impactData ? (
        <>
          {impactData.total_findings === 0 && (
            <Card>
              <EmptyState
                title="No impact findings recorded yet"
                description="Ensure change detection and dependency graph construction are completed for this analysis, then click 'Analyze Impact' above."
                action={
                  <Button
                    variant="primary"
                    disabled={runningAction !== null}
                    onClick={() => void handleAnalyzeImpact()}
                  >
                    <Sparkles className="h-3.5 w-3.5" />
                    Analyze Impact
                  </Button>
                }
              />
            </Card>
          )}

          <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2">
            {tabs.map((tab) => (
              <Button
                key={tab.id}
                variant={activeTab === tab.id ? 'primary' : 'ghost'}
                onClick={() => setActiveTab(tab.id)}
              >
                {tab.label}
              </Button>
            ))}
          </div>

          {activeTab === 'impact' && (
            <div className="space-y-6">
              <ImpactScorePanel statistics={impactData.statistics} />
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
                <div className="lg:col-span-7">
                  <ImpactFindingsPanel
                    findings={impactData.findings}
                    selectedFindingId={selectedFindingId}
                    onSelectFinding={(f) => setSelectedFindingId(f.id)}
                  />
                </div>
                <div className="lg:col-span-5">
                  <ImpactFindingDetailsPanel
                    analysisId={id}
                    findingId={selectedFindingId}
                    fallbackFinding={selectedFinding}
                  />
                </div>
              </div>
            </div>
          )}

          {activeTab === 'dependency_impact' && (
            <DependencyImpactPanel analysisId={id} report={depImpactReport} />
          )}

          {activeTab === 'risk' && (
            <div className="space-y-6">
              <RiskAnalysisPanel report={riskReport} />
              <RiskAssessmentPanel report={riskAssessmentReport} />
            </div>
          )}

          {activeTab === 'evidence' && <EvidenceQualityPanel report={evidenceReport} />}
        </>
      ) : null}
    </div>
  );
};
