import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { EmptyState, ErrorState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import { ApiClientError } from '../../services/api-client';
import { analysisService } from '../../services/analysis-service';
import type { AnalysisSummary } from '../../types/models';

export function analysisStatusVariant(status: string): BadgeVariant {
  switch (status) {
    case 'completed':
      return 'success';
    case 'failed':
      return 'error';
    case 'running':
    case 'pending':
      return 'info';
    case 'partially_completed':
      return 'warning';
    default:
      return 'neutral';
  }
}

function shortCommit(value?: string | null): string {
  if (!value) return '—';
  return /^[0-9a-f]{40,64}$/i.test(value) ? value.slice(0, 10) : value;
}

export interface AnalysisHistoryListProps {
  /** Restrict to one repository; omit to list analyses across all repositories. */
  repositoryId?: number;
  /** Sub-route to open for each analysis, e.g. "impact" → /analysis/{id}/impact. */
  sectionPath?: string;
  limit?: number;
  emptyAction?: React.ReactNode;
  /** Custom link target per analysis; defaults to /analysis/{id}/{sectionPath}. */
  buildHref?: (analysisId: number) => string;
}

export const AnalysisHistoryList: React.FC<AnalysisHistoryListProps> = ({
  repositoryId,
  sectionPath = '',
  limit = 50,
  emptyAction,
  buildHref,
}) => {
  const [items, setItems] = useState<AnalysisSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    analysisService
      .listAnalyses({ repositoryId, limit, signal: controller.signal })
      .then((res) => {
        setItems(res.items);
        setTotal(res.total);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        if (err instanceof ApiClientError && err.status === 499) return;
        setItems([]);
        setError(err instanceof Error ? err.message : 'Unable to load analyses.');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [repositoryId, limit, reloadToken]);

  const retry = useCallback(() => setReloadToken((t) => t + 1), []);

  if (loading) return <SkeletonLoader lines={4} />;
  if (error) return <ErrorState title="Unable to load analyses" message={error} onRetry={retry} />;
  if (items.length === 0) {
    return (
      <EmptyState
        title="No analyses yet"
        description={
          repositoryId !== undefined
            ? "This repository has no analyses. Use 'Analyze Changes' to compare two commits."
            : "No analyses exist yet. Open a repository and click 'Analyze Changes' to create one."
        }
        action={emptyAction}
      />
    );
  }

  const suffix = sectionPath ? `/${sectionPath}` : '';
  return (
    <div className="space-y-2">
      <ul className="divide-y divide-slate-800 rounded-lg border border-slate-800" aria-label="Analyses">
        {items.map((a) => (
          <li key={a.analysis_id}>
            <Link
              to={buildHref ? buildHref(a.analysis_id) : `/analysis/${a.analysis_id}${suffix}`}
              className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm hover:bg-slate-900/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
            >
              <div className="min-w-0">
                <p className="font-medium text-white">
                  Analysis #{a.analysis_id}
                  {repositoryId === undefined && a.repository_name ? (
                    <span className="ml-2 text-xs font-normal text-slate-400">{a.repository_name}</span>
                  ) : null}
                </p>
                <p className="mt-0.5 font-mono text-xs text-slate-400">
                  {shortCommit(a.base_commit)} → {shortCommit(a.target_commit)} · {a.changed_file_count}{' '}
                  changed file{a.changed_file_count === 1 ? '' : 's'}
                </p>
              </div>
              <div className="flex items-center gap-3 text-xs text-slate-400">
                <span>{Math.round(a.progress_percentage)}%</span>
                {a.created_at && <span>{new Date(a.created_at).toLocaleString()}</span>}
                <Badge label={a.status} variant={analysisStatusVariant(a.status)} />
              </div>
            </Link>
          </li>
        ))}
      </ul>
      {total > items.length && (
        <p className="text-xs text-slate-500">
          Showing the {items.length} most recent of {total} analyses.
        </p>
      )}
    </div>
  );
};
