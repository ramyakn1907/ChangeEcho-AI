import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  CheckCircle2,
  FileArchive,
  GitBranch,
  Play,
  RefreshCw,
  Trash2,
  XCircle,
} from 'lucide-react';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { MetricCard } from '../../components/common/MetricCard';
import { PageHeader } from '../../components/common/PageHeader';
import { StatusIndicator } from '../../components/common/StatusIndicator';
import {
  ConfirmationDialog,
  EmptyState,
  ErrorState,
  SkeletonLoader,
} from '../../components/feedback/FeedbackStates';
import { ToastNotification, type ToastMessage } from '../../components/feedback/ToastNotification';
import { SearchInput } from '../../components/forms/SearchInput';
import { repositoryService } from '../../services/repository-service';
import type { Repository } from '../../types/models';
import { AddGitHubRepoDialog } from './AddGitHubRepoDialog';
import { UploadZipRepoDialog } from './UploadZipRepoDialog';

type SortOption = 'created_desc' | 'created_asc' | 'name_asc' | 'name_desc';

function statusVariant(status: string): 'success' | 'warning' | 'error' | 'neutral' {
  const s = status.toLowerCase();
  if (s === 'completed') return 'success';
  if (s === 'cloning' || s === 'extracting' || s === 'in_progress') return 'warning';
  if (s === 'failed') return 'error';
  return 'neutral';
}

function getFileCount(repo: Repository): number | null {
  const meta = repo.ingestion_metadata;
  if (!meta) return null;
  if (Array.isArray(meta.files)) return meta.files.length;
  return null;
}

export const RepositoriesPage: React.FC = () => {
  const navigate = useNavigate();
  const [items, setItems] = useState<Repository[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [sourceFilter, setSourceFilter] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [sortBy, setSortBy] = useState<SortOption>('created_desc');
  const [showGitHubDialog, setShowGitHubDialog] = useState(false);
  const [showZipDialog, setShowZipDialog] = useState(false);
  const [ingestingIds, setIngestingIds] = useState<Set<number>>(new Set());
  const [deleteTarget, setDeleteTarget] = useState<Repository | null>(null);
  const [toast, setToast] = useState<ToastMessage | null>(null);

  const loadRepositories = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await repositoryService.list(0, 200);
      setItems(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load repositories');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadRepositories();
  }, [loadRepositories]);

  const counts = useMemo(() => {
    const github = items.filter((r) => r.source_type === 'github').length;
    const zip = items.filter((r) => r.source_type === 'zip').length;
    const completed = items.filter((r) => r.ingestion_status === 'completed').length;
    const failed = items.filter((r) => r.ingestion_status === 'failed').length;
    return { total: items.length, github, zip, completed, failed };
  }, [items]);

  const filteredAndSorted = useMemo(() => {
    const list = items.filter((r) => {
      const matchSearch =
        r.name.toLowerCase().includes(search.toLowerCase()) ||
        (r.repository_url || '').toLowerCase().includes(search.toLowerCase());
      const matchSource = sourceFilter === 'ALL' || r.source_type === sourceFilter;
      const matchStatus = statusFilter === 'ALL' || r.ingestion_status === statusFilter;
      return matchSearch && matchSource && matchStatus;
    });

    list.sort((a, b) => {
      if (sortBy === 'name_asc') return a.name.localeCompare(b.name);
      if (sortBy === 'name_desc') return b.name.localeCompare(a.name);
      if (sortBy === 'created_asc') return a.created_at.localeCompare(b.created_at);
      return b.created_at.localeCompare(a.created_at);
    });
    return list;
  }, [items, search, sourceFilter, statusFilter, sortBy]);

  const handleIngest = async (repo: Repository) => {
    if (ingestingIds.has(repo.id)) return;
    setIngestingIds((prev) => new Set(prev).add(repo.id));
    try {
      await repositoryService.ingest(repo.id);
      setToast({
        type: 'success',
        message: `Ingestion completed for '${repo.name}'.`,
        actionLabel: 'Open Details',
        onAction: () => navigate(`/repositories/${repo.id}`),
      });
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : `Ingestion failed for '${repo.name}'.`,
      });
    } finally {
      setIngestingIds((prev) => {
        const next = new Set(prev);
        next.delete(repo.id);
        return next;
      });
      void loadRepositories();
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    const target = deleteTarget;
    setDeleteTarget(null);
    try {
      await repositoryService.delete(target.id);
      setToast({
        type: 'success',
        message: `Repository '${target.name}' deleted.`,
      });
      await loadRepositories();
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : `Failed to delete '${target.name}'.`,
      });
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Repositories"
        description="Register GitHub repositories, upload ZIP archives, trigger ingestion, and inspect files."
        actions={
          <>
            <Button onClick={() => void loadRepositories()} disabled={loading}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
            <Button variant="secondary" onClick={() => setShowZipDialog(true)}>
              <FileArchive className="h-3.5 w-3.5" />
              Upload ZIP
            </Button>
            <Button variant="primary" onClick={() => setShowGitHubDialog(true)}>
              <GitBranch className="h-3.5 w-3.5" />
              Add GitHub Repository
            </Button>
          </>
        }
      />

      <ToastNotification toast={toast} onDismiss={() => setToast(null)} />

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
        <MetricCard label="Total Repositories" value={counts.total} loading={loading} />
        <MetricCard
          label="GitHub"
          value={counts.github}
          loading={loading}
          icon={<GitBranch className="h-4 w-4" />}
        />
        <MetricCard
          label="ZIP Archives"
          value={counts.zip}
          loading={loading}
          icon={<FileArchive className="h-4 w-4" />}
        />
        <MetricCard
          label="Ingested"
          value={counts.completed}
          loading={loading}
          icon={<CheckCircle2 className="h-4 w-4 text-emerald-400" />}
        />
        <MetricCard
          label="Failed"
          value={counts.failed}
          loading={loading}
          icon={<XCircle className="h-4 w-4 text-rose-400" />}
        />
      </div>

      {error && <ErrorState message={error} onRetry={() => void loadRepositories()} />}

      <Card>
        <div className="mb-4 flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <SearchInput
            value={search}
            onChange={setSearch}
            placeholder="Search repositories..."
            ariaLabel="Search repositories"
            className="w-full lg:w-72"
          />
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Filter by source type"
              value={sourceFilter}
              onChange={(e) => setSourceFilter(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200"
            >
              <option value="ALL">All sources</option>
              <option value="github">GitHub</option>
              <option value="zip">ZIP</option>
            </select>
            <select
              aria-label="Filter by ingestion status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200"
            >
              <option value="ALL">All statuses</option>
              <option value="pending">Pending</option>
              <option value="cloning">Cloning</option>
              <option value="completed">Completed</option>
              <option value="failed">Failed</option>
            </select>
            <select
              aria-label="Sort repositories"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as SortOption)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200"
            >
              <option value="created_desc">Newest first</option>
              <option value="created_asc">Oldest first</option>
              <option value="name_asc">Name (A-Z)</option>
              <option value="name_desc">Name (Z-A)</option>
            </select>
          </div>
        </div>

        {loading ? (
          <SkeletonLoader lines={5} />
        ) : filteredAndSorted.length === 0 ? (
          <EmptyState
            title="No repositories found"
            description="Register a GitHub repository or upload a ZIP snapshot to get started."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-800 text-xs uppercase text-slate-400">
                  <th className="py-2 pr-4">Repository</th>
                  <th className="py-2 pr-4">Source</th>
                  <th className="py-2 pr-4">Status</th>
                  <th className="py-2 pr-4">Files</th>
                  <th className="py-2 pr-4">Last Ingested</th>
                  <th className="py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {filteredAndSorted.map((repo) => {
                  const isIngesting =
                    ingestingIds.has(repo.id) ||
                    repo.ingestion_status === 'cloning' ||
                    repo.ingestion_status === 'extracting';
                  const fileCount = getFileCount(repo);

                  return (
                    <tr key={repo.id} className="align-top text-slate-200">
                      <td className="py-3 pr-4">
                        <Link
                          to={`/repositories/${repo.id}`}
                          className="font-medium text-indigo-300 hover:underline"
                        >
                          {repo.name}
                        </Link>
                        {repo.repository_url && (
                          <p className="mt-0.5 max-w-xs truncate text-xs text-slate-400">
                            {repo.repository_url}
                          </p>
                        )}
                        {repo.ingestion_error && (
                          <p className="mt-1 text-xs text-rose-300">{repo.ingestion_error}</p>
                        )}
                      </td>
                      <td className="py-3 pr-4 text-xs uppercase text-slate-400">
                        {repo.source_type}
                      </td>
                      <td className="py-3 pr-4">
                        <StatusIndicator
                          label={isIngesting ? 'in_progress' : repo.ingestion_status}
                          variant={statusVariant(isIngesting ? 'cloning' : repo.ingestion_status)}
                        />
                      </td>
                      <td className="py-3 pr-4 text-xs text-slate-300">
                        {fileCount !== null ? fileCount : '—'}
                      </td>
                      <td className="py-3 pr-4 text-xs text-slate-400">
                        {repo.last_ingested_at
                          ? new Date(repo.last_ingested_at).toLocaleString()
                          : 'Never'}
                      </td>
                      <td className="py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          {repo.source_type === 'github' && (
                            <Button
                              size="sm"
                              disabled={isIngesting}
                              onClick={() => void handleIngest(repo)}
                            >
                              <Play className="h-3 w-3" />
                              {isIngesting
                                ? 'Ingesting...'
                                : repo.ingestion_status === 'failed'
                                  ? 'Retry'
                                  : 'Ingest'}
                            </Button>
                          )}
                          <Button
                            size="sm"
                            variant="danger"
                            aria-label={`Delete ${repo.name}`}
                            onClick={() => setDeleteTarget(repo)}
                          >
                            <Trash2 className="h-3 w-3" />
                          </Button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <AddGitHubRepoDialog
        open={showGitHubDialog}
        onClose={() => setShowGitHubDialog(false)}
        onSuccess={(created) => {
          setShowGitHubDialog(false);
          setToast({
            type: 'success',
            message: `GitHub repository '${created.name}' registered.`,
            actionLabel: 'Open Details',
            onAction: () => navigate(`/repositories/${created.id}`),
          });
          void loadRepositories();
        }}
      />

      <UploadZipRepoDialog
        open={showZipDialog}
        onClose={() => setShowZipDialog(false)}
        onSuccess={(res) => {
          setShowZipDialog(false);
          setToast({
            type: 'success',
            message: `ZIP repository '${res.name}' uploaded (${res.discovered_files_count} files).`,
            actionLabel: 'Open Details',
            onAction: () => navigate(`/repositories/${res.repository_id}`),
          });
          void loadRepositories();
        }}
      />

      <ConfirmationDialog
        open={deleteTarget !== null}
        title="Delete Repository"
        description={`This destructive action will permanently delete '${deleteTarget?.name ?? ''}' and its associated analyses.`}
        confirmLabel="Delete Repository"
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => void handleConfirmDelete()}
      />
    </div>
  );
};
