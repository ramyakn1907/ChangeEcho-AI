import React, { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { Card } from '../../components/common/Card';
import { PageHeader } from '../../components/common/PageHeader';
import { StatusIndicator } from '../../components/common/StatusIndicator';
import { ErrorState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import { repositoryService } from '../../services/repository-service';
import type { Repository } from '../../types/models';

export const RepositoryDetailPage: React.FC = () => {
  const { repositoryId } = useParams();
  const [repo, setRepo] = useState<Repository | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const id = Number(repositoryId);
    if (!Number.isFinite(id) || id <= 0) {
      setError('Invalid repository ID');
      setLoading(false);
      return;
    }
    repositoryService
      .getById(id)
      .then(setRepo)
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to load repository'))
      .finally(() => setLoading(false));
  }, [repositoryId]);

  return (
    <div className="space-y-6">
      <PageHeader
        title={repo ? repo.name : `Repository #${repositoryId ?? ''}`}
        description="Repository metadata and ingestion status."
      />
      {error && <ErrorState message={error} />}
      <Card>
        {loading ? (
          <SkeletonLoader lines={4} />
        ) : repo ? (
          <dl className="grid grid-cols-1 gap-4 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-xs uppercase text-slate-400">Source Type</dt>
              <dd className="mt-1 font-medium text-white">{repo.source_type}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase text-slate-400">Ingestion Status</dt>
              <dd className="mt-1">
                <StatusIndicator label={repo.ingestion_status} variant="neutral" />
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase text-slate-400">Default Branch</dt>
              <dd className="mt-1 text-slate-200">{repo.default_branch}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase text-slate-400">Repository URL</dt>
              <dd className="mt-1 text-slate-200">{repo.repository_url || 'N/A'}</dd>
            </div>
          </dl>
        ) : null}
      </Card>
    </div>
  );
};
