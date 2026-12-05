import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertOctagon,
  FlaskConical,
  GitBranch,
  Layers,
  PlayCircle,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { MetricCard } from '../../components/common/MetricCard';
import { PageHeader, SectionHeader } from '../../components/common/PageHeader';
import { StatusIndicator } from '../../components/common/StatusIndicator';
import { EmptyState, ErrorState } from '../../components/feedback/FeedbackStates';
import { analysisService } from '../../services/analysis-service';
import { analyticsService } from '../../services/analytics-service';
import { repositoryService } from '../../services/repository-service';
import type { HealthStatus, Repository } from '../../types/models';

export const OverviewPage: React.FC = () => {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [repositories, setRepositories] = useState<Repository[]>([]);
  const [totalRepos, setTotalRepos] = useState<number | null>(null);
  const [flakyCount, setFlakyCount] = useState<number | null>(null);
  const [totalAnalyses, setTotalAnalyses] = useState<number | null>(null);
  const [activeAnalyses, setActiveAnalyses] = useState<number | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [healthRes, repoRes] = await Promise.all([
        analysisService.getHealth(),
        repositoryService.list(0, 20),
      ]);
      setHealth(healthRes);
      setRepositories(repoRes.items);
      setTotalRepos(repoRes.total);

      const [allRes, runningRes] = await Promise.allSettled([
        analysisService.listAnalyses({ limit: 1 }),
        analysisService.listAnalyses({ status: 'running', limit: 1 }),
      ]);
      setTotalAnalyses(allRes.status === 'fulfilled' ? allRes.value.total : null);
      setActiveAnalyses(runningRes.status === 'fulfilled' ? runningRes.value.total : null);

      if (repoRes.items.length > 0) {
        try {
          const flakyRes = await analyticsService.getFlakyTests(repoRes.items[0].id);
          setFlakyCount(flakyRes.total);
        } catch {
          setFlakyCount(null);
        }
      } else {
        setFlakyCount(null);
      }
    } catch (err) {
      setHealth(null);
      setTotalRepos(null);
      setFlakyCount(null);
      setTotalAnalyses(null);
      setActiveAnalyses(null);
      setError(err instanceof Error ? err.message : 'Unable to reach backend API');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Overview"
        description="ChangeEcho AI system health, repository inventory, and real-time analysis readiness."
        actions={
          <Button onClick={() => void loadDashboard()} disabled={loading}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
        }
      />

      {error && (
        <ErrorState
          title="Backend connection error"
          message={`${error} — Make sure the FastAPI backend is running.`}
          onRetry={() => void loadDashboard()}
        />
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Total Repositories"
          value={totalRepos}
          loading={loading}
          unavailable={!loading && totalRepos === null}
          helperText="From GET /api/v1/repositories/"
          icon={<GitBranch className="h-4 w-4" />}
        />
        <MetricCard
          label="Total Analyses"
          value={totalAnalyses}
          loading={loading}
          unavailable={!loading && totalAnalyses === null}
          helperText="From GET /api/v1/analyses"
          icon={<Layers className="h-4 w-4" />}
        />
        <MetricCard
          label="Active Analyses"
          value={activeAnalyses}
          loading={loading}
          unavailable={!loading && activeAnalyses === null}
          helperText="Analyses with status 'running'"
          icon={<Activity className="h-4 w-4" />}
        />
        <MetricCard
          label="Critical Findings"
          value={null}
          loading={loading}
          unavailable={!loading}
          helperText="Scoped per analysis run"
          icon={<ShieldAlert className="h-4 w-4" />}
        />
        <MetricCard
          label="Generated Test Cases"
          value={null}
          loading={loading}
          unavailable={!loading}
          helperText="Scoped per analysis run"
          icon={<FlaskConical className="h-4 w-4" />}
        />
        <MetricCard
          label="Test Executions"
          value={null}
          loading={loading}
          unavailable={!loading}
          helperText="Scoped per analysis run"
          icon={<PlayCircle className="h-4 w-4" />}
        />
        <MetricCard
          label="Potential Flaky Tests"
          value={flakyCount}
          loading={loading}
          unavailable={!loading && flakyCount === null}
          helperText={
            repositories.length > 0
              ? `Repository #${repositories[0].id} analytics`
              : 'Requires at least 1 repository'
          }
          icon={<AlertOctagon className="h-4 w-4" />}
        />
      </div>

      <Card>
        <div className="flex items-start justify-between gap-4">
          <SectionHeader
            title="Backend Service Status"
            subtitle="Live FastAPI health check and active configuration metadata"
          />
          <StatusIndicator
            label={health?.environment ? `env: ${health.environment}` : 'env: local'}
            variant="neutral"
          />
        </div>

        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-400">API Service</p>
            <p className="mt-2 text-lg font-semibold text-white">
              {loading ? 'Checking...' : health?.service ?? 'Unavailable'}
            </p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-400">Database</p>
            <p className="mt-2 text-lg font-semibold text-white">
              {loading ? 'Checking...' : health?.database ?? 'Unavailable'}
            </p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-400">LLM Provider</p>
            <p className="mt-2 text-lg font-semibold text-white">
              {loading ? 'Checking...' : health?.llm_provider ?? 'Unavailable'}
            </p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-slate-400">Architecture</p>
            <p className="mt-2 text-lg font-semibold text-indigo-300">FastAPI + React</p>
          </div>
        </div>
      </Card>

      <Card>
        <SectionHeader
          title="Registered Repositories"
          subtitle="Recent repositories tracked in ChangeEcho AI"
        />
        <div className="mt-4">
          {!loading && !error && repositories.length === 0 ? (
            <EmptyState
              title="No repositories registered yet"
              description="Ingest a GitHub repository or upload a ZIP snapshot to begin change impact analysis."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-800 text-xs uppercase text-slate-400">
                    <th className="py-2 pr-4">ID</th>
                    <th className="py-2 pr-4">Name</th>
                    <th className="py-2 pr-4">Source</th>
                    <th className="py-2">Ingestion Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {repositories.map((repo) => (
                    <tr key={repo.id} className="text-slate-200">
                      <td className="py-2.5 pr-4 font-mono text-xs text-slate-400">#{repo.id}</td>
                      <td className="py-2.5 pr-4 font-medium">{repo.name}</td>
                      <td className="py-2.5 pr-4 text-xs uppercase text-slate-400">
                        {repo.source_type}
                      </td>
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
        </div>
      </Card>
    </div>
  );
};
