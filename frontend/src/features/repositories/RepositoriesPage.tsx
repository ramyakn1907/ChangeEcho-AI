import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Card } from '../../components/common/Card';
import { PageHeader } from '../../components/common/PageHeader';
import { StatusIndicator } from '../../components/common/StatusIndicator';
import { EmptyState, ErrorState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import { SearchInput } from '../../components/forms/SearchInput';
import { repositoryService } from '../../services/repository-service';
import type { Repository } from '../../types/models';

export const RepositoriesPage: React.FC = () => {
  const [items, setItems] = useState<Repository[]>([]);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    repositoryService
      .list(0, 100)
      .then((res) => {
        if (active) setItems(res.items);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : 'Failed to load repositories');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const filtered = items.filter((r) => r.name.toLowerCase().includes(search.toLowerCase()));

  return (
    <div className="space-y-6">
      <PageHeader
        title="Repositories"
        description="Manage ingested GitHub and ZIP repositories."
        actions={
          <SearchInput
            value={search}
            onChange={setSearch}
            placeholder="Filter repositories..."
            ariaLabel="Filter repositories"
          />
        }
      />

      {error && <ErrorState message={error} />}

      <Card>
        {loading ? (
          <SkeletonLoader lines={4} />
        ) : filtered.length === 0 ? (
          <EmptyState
            title="No matching repositories"
            description="Register a repository via the API or adjust your search filter."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-800 text-xs uppercase text-slate-400">
                  <th className="py-2 pr-4">Name</th>
                  <th className="py-2 pr-4">Source</th>
                  <th className="py-2 pr-4">Branch</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {filtered.map((repo) => (
                  <tr key={repo.id}>
                    <td className="py-2.5 pr-4 font-medium">
                      <Link
                        to={`/repositories/${repo.id}`}
                        className="text-indigo-300 hover:underline"
                      >
                        {repo.name}
                      </Link>
                    </td>
                    <td className="py-2.5 pr-4 text-xs uppercase text-slate-400">
                      {repo.source_type}
                    </td>
                    <td className="py-2.5 pr-4 text-xs text-slate-300">{repo.default_branch}</td>
                    <td className="py-2.5">
                      <StatusIndicator
                        label={repo.ingestion_status}
                        variant={repo.ingestion_status === 'completed' ? 'success' : 'neutral'}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
};
