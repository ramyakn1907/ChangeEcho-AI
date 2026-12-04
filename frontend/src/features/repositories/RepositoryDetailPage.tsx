import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Play, RefreshCw, Sparkles, Trash2 } from 'lucide-react';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { PageHeader, SectionHeader } from '../../components/common/PageHeader';
import { StatusIndicator } from '../../components/common/StatusIndicator';
import {
  ConfirmationDialog,
  EmptyState,
  ErrorState,
  SkeletonLoader,
} from '../../components/feedback/FeedbackStates';
import { ToastNotification, type ToastMessage } from '../../components/feedback/ToastNotification';
import { analysisService } from '../../services/analysis-service';
import { repositoryService } from '../../services/repository-service';
import type { DiscoveredFile, GitHubMetadata, Repository } from '../../types/models';
import { RepositoryFileBrowser } from './RepositoryFileBrowser';

type DetailTab = 'overview' | 'files' | 'analyses';

export const RepositoryDetailPage: React.FC = () => {
  const { repositoryId } = useParams();
  const navigate = useNavigate();
  const [activeTab, setActiveTab] = useState<DetailTab>('overview');
  const [repo, setRepo] = useState<Repository | null>(null);
  const [metadata, setMetadata] = useState<Record<string, unknown> | GitHubMetadata | null>(null);
  const [files, setFiles] = useState<DiscoveredFile[]>([]);
  const [filesError, setFilesError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [ingesting, setIngesting] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastMessage | null>(null);

  const id = Number(repositoryId);

  const loadDetails = useCallback(async () => {
    if (!Number.isFinite(id) || id <= 0) {
      setError('Invalid repository ID');
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);
    setFilesError(null);
    try {
      const repoData = await repositoryService.getById(id);
      setRepo(repoData);

      if (repoData.source_type === 'github') {
        try {
          const [metaRes, filesRes] = await Promise.all([
            repositoryService.getMetadata(id),
            repositoryService.getFiles(id),
          ]);
          setMetadata(metaRes);
          setFiles(filesRes.files);
        } catch (subErr) {
          const msg = subErr instanceof Error ? subErr.message : 'Repository not yet ingested.';
          setMetadata((repoData.ingestion_metadata?.metadata as Record<string, unknown>) ?? null);
          setFiles((repoData.ingestion_metadata?.files as DiscoveredFile[]) ?? []);
          if (repoData.ingestion_status === 'completed') {
            setFilesError(msg);
          }
        }
      } else {
        setMetadata((repoData.ingestion_metadata?.metadata as Record<string, unknown>) ?? null);
        setFiles((repoData.ingestion_metadata?.files as DiscoveredFile[]) ?? []);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load repository');
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void loadDetails();
  }, [loadDetails]);

  const handleIngest = async () => {
    if (!repo || ingesting) return;
    setIngesting(true);
    try {
      const res = await repositoryService.ingest(repo.id);
      setToast({
        type: 'success',
        message: `Ingestion completed (${res.discovered_files_count} files discovered).`,
      });
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Ingestion failed.',
      });
    } finally {
      setIngesting(false);
      await loadDetails();
    }
  };

  const handleAnalyzeChanges = async () => {
    if (!repo || analyzing) return;
    setAnalyzing(true);
    try {
      const res = await analysisService.analyzeChanges(repo.id);
      navigate(`/analysis/${res.analysis_id}`);
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Unable to start change analysis.',
      });
    } finally {
      setAnalyzing(false);
    }
  };

  const handleDelete = async () => {
    if (!repo) return;
    setConfirmDelete(false);
    try {
      await repositoryService.delete(repo.id);
      navigate('/repositories');
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Delete failed.',
      });
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title={repo ? repo.name : `Repository #${repositoryId ?? ''}`}
        description="Repository metadata, discovered files, and change analysis actions."
        actions={
          repo && (
            <>
              <Button onClick={() => void loadDetails()} disabled={loading}>
                <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
                Refresh
              </Button>
              {repo.source_type === 'github' && (
                <Button variant="primary" disabled={ingesting} onClick={() => void handleIngest()}>
                  <Play className="h-3.5 w-3.5" />
                  {ingesting
                    ? 'Ingesting...'
                    : repo.ingestion_status === 'failed'
                      ? 'Retry Ingestion'
                      : 'Ingest'}
                </Button>
              )}
              <Button
                variant="secondary"
                disabled={analyzing || repo.ingestion_status !== 'completed'}
                onClick={() => void handleAnalyzeChanges()}
              >
                <Sparkles className="h-3.5 w-3.5" />
                {analyzing ? 'Analyzing...' : 'Analyze Changes'}
              </Button>
              <Button variant="danger" onClick={() => setConfirmDelete(true)}>
                <Trash2 className="h-3.5 w-3.5" />
                Delete
              </Button>
            </>
          )
        }
      />

      <ToastNotification toast={toast} onDismiss={() => setToast(null)} />
      {error && <ErrorState message={error} onRetry={() => void loadDetails()} />}

      <div className="flex gap-2 border-b border-slate-800 pb-2">
        {(
          [
            { id: 'overview', label: 'Overview' },
            { id: 'files', label: `Files (${files.length})` },
            { id: 'analyses', label: 'Analysis History' },
          ] as const
        ).map((tab) => (
          <Button
            key={tab.id}
            variant={activeTab === tab.id ? 'primary' : 'ghost'}
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </Button>
        ))}
      </div>

      {loading ? (
        <Card>
          <SkeletonLoader lines={5} />
        </Card>
      ) : repo ? (
        <>
          {activeTab === 'overview' && (
            <Card>
              <SectionHeader title="Repository Details" />
              <dl className="mt-4 grid grid-cols-1 gap-4 text-sm sm:grid-cols-2 lg:grid-cols-3">
                <div>
                  <dt className="text-xs uppercase text-slate-400">Source Type</dt>
                  <dd className="mt-1 font-medium uppercase text-white">{repo.source_type}</dd>
                </div>
                <div>
                  <dt className="text-xs uppercase text-slate-400">Ingestion Status</dt>
                  <dd className="mt-1">
                    <StatusIndicator
                      label={ingesting ? 'in_progress' : repo.ingestion_status}
                      variant={repo.ingestion_status === 'completed' ? 'success' : repo.ingestion_status === 'failed' ? 'error' : 'neutral'}
                    />
                  </dd>
                </div>
                <div>
                  <dt className="text-xs uppercase text-slate-400">Total Files</dt>
                  <dd className="mt-1 font-medium text-white">{files.length}</dd>
                </div>
                <div>
                  <dt className="text-xs uppercase text-slate-400">Source URL</dt>
                  <dd className="mt-1 break-all text-slate-200">{repo.repository_url || 'N/A'}</dd>
                </div>
                <div>
                  <dt className="text-xs uppercase text-slate-400">Created At</dt>
                  <dd className="mt-1 text-slate-200">
                    {new Date(repo.created_at).toLocaleString()}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs uppercase text-slate-400">Last Ingestion</dt>
                  <dd className="mt-1 text-slate-200">
                    {repo.last_ingested_at ? new Date(repo.last_ingested_at).toLocaleString() : 'Never'}
                  </dd>
                </div>
              </dl>

              {repo.ingestion_error && (
                <div className="mt-4 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200">
                  Last ingestion error: {repo.ingestion_error}
                </div>
              )}

              {metadata && (
                <div className="mt-6 border-t border-slate-800 pt-4">
                  <SectionHeader title="Extracted Metadata" />
                  <pre className="mt-2 overflow-x-auto rounded-lg bg-slate-950 p-3 text-xs text-slate-300">
                    {JSON.stringify(metadata, null, 2)}
                  </pre>
                </div>
              )}
            </Card>
          )}

          {activeTab === 'files' && (
            <Card>
              <RepositoryFileBrowser files={files} error={filesError} />
            </Card>
          )}

          {activeTab === 'analyses' && (
            <Card>
              <EmptyState
                title="Repository analysis history unavailable"
                description="The backend does not expose a repository-scoped analysis history list endpoint. Use 'Analyze Changes' above to start a new analysis run."
              />
            </Card>
          )}
        </>
      ) : null}

      <ConfirmationDialog
        open={confirmDelete}
        title="Delete Repository"
        description={`This destructive action will permanently delete '${repo?.name ?? ''}' and all associated records.`}
        confirmLabel="Delete Repository"
        onCancel={() => setConfirmDelete(false)}
        onConfirm={() => void handleDelete()}
      />
    </div>
  );
};
