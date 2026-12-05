import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { AlertTriangle, ArrowLeft, RefreshCw } from 'lucide-react';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { PageHeader } from '../../components/common/PageHeader';
import { StatusIndicator } from '../../components/common/StatusIndicator';
import { ErrorState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import { analysisService } from '../../services/analysis-service';
import { repositoryService } from '../../services/repository-service';
import type {
  DiffAnalysisResponse,
  FileChange,
  PipelineStatusResponse,
  Repository,
} from '../../types/models';
import { AnalysisStatisticsPanel } from './AnalysisStatisticsPanel';
import { ChangedFilesPanel } from './ChangedFilesPanel';
import { ChangedSymbolsPanel } from './ChangedSymbolsPanel';
import { DiffViewer } from './DiffViewer';

export type AnalysisSection = 'overview' | 'files' | 'diff' | 'symbols';

export interface AnalysisDetailPageProps {
  section?: AnalysisSection;
}

export const AnalysisDetailPage: React.FC<AnalysisDetailPageProps> = ({
  section = 'overview',
}) => {
  const { analysisId } = useParams();
  const navigate = useNavigate();
  const id = Number(analysisId);

  const [analysis, setAnalysis] = useState<DiffAnalysisResponse | null>(null);
  const [pipelineStatus, setPipelineStatus] = useState<PipelineStatusResponse | null>(null);
  const [repository, setRepository] = useState<Repository | null>(null);
  const [selectedFilePath, setSelectedFilePath] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAnalysis = useCallback(async () => {
    if (!Number.isFinite(id) || id <= 0) {
      setError('Invalid analysis ID');
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const [changesData, statusResult] = await Promise.allSettled([
        analysisService.getChanges(id),
        analysisService.getStatus(id),
      ]);

      if (changesData.status === 'rejected') {
        throw changesData.reason;
      }

      const diffData = changesData.value;
      setAnalysis(diffData);
      setPipelineStatus(statusResult.status === 'fulfilled' ? statusResult.value : null);

      setSelectedFilePath((prev) => {
        if (prev && diffData.files.some((f) => f.file_path === prev)) {
          return prev;
        }
        return diffData.files[0]?.file_path ?? null;
      });

      try {
        const repoData = await repositoryService.getById(diffData.repository_id);
        setRepository(repoData);
      } catch {
        setRepository(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load analysis details.');
      setAnalysis(null);
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void loadAnalysis();
  }, [loadAnalysis]);

  const selectedFile = useMemo<FileChange | null>(() => {
    if (!analysis || analysis.files.length === 0) return null;
    if (selectedFilePath) {
      return analysis.files.find((f) => f.file_path === selectedFilePath) ?? analysis.files[0];
    }
    return analysis.files[0];
  }, [analysis, selectedFilePath]);

  const totalSymbols = useMemo(
    () =>
      analysis?.files.reduce((sum, file) => sum + (file.symbols?.length ?? 0), 0) ?? 0,
    [analysis],
  );

  const handleSelectFile = (file: FileChange) => {
    setSelectedFilePath(file.file_path);
    if (section !== 'diff') {
      navigate(`/analysis/${id}/diff`);
    }
  };

  const navItems: Array<{ key: AnalysisSection; label: string; to: string }> = [
    { key: 'overview', label: 'Overview', to: `/analysis/${id}` },
    {
      key: 'files',
      label: `Changed Files (${analysis?.files.length ?? 0})`,
      to: `/analysis/${id}/files`,
    },
    { key: 'diff', label: 'Diff Viewer', to: `/analysis/${id}/diff` },
    {
      key: 'symbols',
      label: `Changed Symbols (${totalSymbols})`,
      to: `/analysis/${id}/symbols`,
    },
  ];

  const repoDisplayName =
    repository?.name ?? (analysis ? `Repository #${analysis.repository_id}` : 'Repository');

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Analysis #${analysisId ?? ''}`}
        description={
          analysis
            ? `Change detection results for ${repoDisplayName}`
            : 'Inspect detected file changes, unified diffs, AST symbols, and statistics.'
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {analysis && (
              <>
                <Link
                  to={`/repositories/${analysis.repository_id}`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Back to {repoDisplayName}
                </Link>
                <Link
                  to={`/analysis/${analysis.analysis_id}/dependencies`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-600/20 px-3 py-1.5 text-xs font-medium text-indigo-200 hover:bg-indigo-600/30"
                >
                  Dependency Graph
                </Link>
                <Link
                  to={`/analysis/${analysis.analysis_id}/impact`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-600/20 px-3 py-1.5 text-xs font-medium text-amber-200 hover:bg-amber-600/30"
                >
                  Impact &amp; Risk
                </Link>
                <Link
                  to={`/analysis/${analysis.analysis_id}/tests`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-600/20 px-3 py-1.5 text-xs font-medium text-emerald-200 hover:bg-emerald-600/30"
                >
                  Test Intelligence
                </Link>
                <Link
                  to={`/analysis/${analysis.analysis_id}/executions`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-600/20 px-3 py-1.5 text-xs font-medium text-sky-200 hover:bg-sky-600/30"
                >
                  Test Execution
                </Link>
                <Link
                  to={`/analysis/${analysis.analysis_id}/report`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-purple-500/40 bg-purple-600/20 px-3 py-1.5 text-xs font-medium text-purple-200 hover:bg-purple-600/30"
                >
                  Report
                </Link>
              </>
            )}
            <Button variant="secondary" onClick={() => void loadAnalysis()} disabled={loading}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
          </div>
        }
      />

      {loading ? (
        <Card>
          <SkeletonLoader lines={6} />
        </Card>
      ) : error ? (
        <ErrorState title="Failed to load analysis" message={error} onRetry={loadAnalysis} />
      ) : analysis ? (
        <>
          <Card>
            <div className="grid grid-cols-1 gap-4 text-sm sm:grid-cols-2 lg:grid-cols-5">
              <div>
                <p className="text-xs uppercase text-slate-400">Repository</p>
                <p className="mt-1 font-medium text-white">{repoDisplayName}</p>
              </div>
              <div>
                <p className="text-xs uppercase text-slate-400">Status</p>
                <div className="mt-1">
                  <StatusIndicator
                    label={analysis.status}
                    variant={
                      analysis.status === 'completed'
                        ? 'success'
                        : analysis.status === 'failed'
                          ? 'error'
                          : analysis.status === 'running'
                            ? 'info'
                            : 'neutral'
                    }
                  />
                </div>
              </div>
              <div>
                <p className="text-xs uppercase text-slate-400">Commits / Baseline</p>
                <p className="mt-1 font-mono text-xs text-slate-200">
                  {analysis.base_commit ?? '—'} → {analysis.target_commit ?? '—'}
                </p>
              </div>
              <div>
                <p className="text-xs uppercase text-slate-400">Started At</p>
                <p className="mt-1 text-xs text-slate-200">
                  {analysis.started_at ? new Date(analysis.started_at).toLocaleString() : '—'}
                </p>
              </div>
              <div>
                <p className="text-xs uppercase text-slate-400">Completed At</p>
                <p className="mt-1 text-xs text-slate-200">
                  {analysis.completed_at
                    ? new Date(analysis.completed_at).toLocaleString()
                    : '—'}
                </p>
              </div>
            </div>

            {pipelineStatus && typeof pipelineStatus.progress_percentage === 'number' && (
              <div className="mt-4 border-t border-slate-800 pt-4">
                <div className="flex items-center justify-between text-xs text-slate-300">
                  <span>
                    Pipeline Progress
                    {pipelineStatus.current_stage ? ` · ${pipelineStatus.current_stage}` : ''}
                  </span>
                  <span className="font-medium text-white">
                    {Math.round(pipelineStatus.progress_percentage)}%
                  </span>
                </div>
                <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-slate-800">
                  <div
                    className="h-full bg-indigo-500 transition-all"
                    style={{
                      width: `${Math.min(100, Math.max(0, pipelineStatus.progress_percentage))}%`,
                    }}
                  />
                </div>
              </div>
            )}
          </Card>

          {analysis.warnings.length > 0 && (
            <Card>
              <div className="space-y-2">
                {analysis.warnings.map((w, idx) => (
                  <div
                    key={`${w.file_path}-${idx}`}
                    className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200"
                  >
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                    <span>
                      <strong className="font-mono">{w.file_path}:</strong> {w.message}
                    </span>
                  </div>
                ))}
              </div>
            </Card>
          )}

          <nav aria-label="Analysis sections" className="flex flex-wrap gap-2 border-b border-slate-800 pb-2">
            {navItems.map((item) => (
              <Button
                key={item.key}
                variant={section === item.key ? 'primary' : 'ghost'}
                onClick={() => navigate(item.to)}
              >
                {item.label}
              </Button>
            ))}
          </nav>

          {section === 'overview' && (
            <div className="space-y-6">
              <AnalysisStatisticsPanel statistics={analysis.statistics} />
              <ChangedFilesPanel
                files={analysis.files}
                selectedFilePath={selectedFile?.file_path}
                onSelectFile={handleSelectFile}
              />
            </div>
          )}

          {section === 'files' && (
            <ChangedFilesPanel
              files={analysis.files}
              selectedFilePath={selectedFile?.file_path}
              onSelectFile={handleSelectFile}
            />
          )}

          {section === 'diff' && (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
              <div className="lg:col-span-5">
                <ChangedFilesPanel
                  files={analysis.files}
                  selectedFilePath={selectedFile?.file_path}
                  onSelectFile={(file) => setSelectedFilePath(file.file_path)}
                  pageSize={12}
                />
              </div>
              <div className="lg:col-span-7">
                <DiffViewer file={selectedFile} />
              </div>
            </div>
          )}

          {section === 'symbols' && <ChangedSymbolsPanel files={analysis.files} />}
        </>
      ) : null}
    </div>
  );
};
