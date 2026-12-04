import React from 'react';
import { RefreshCw } from 'lucide-react';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import type { AnalyticsPeriod, Repository } from '../../types/models';

export interface AnalyticsFiltersProps {
  repositories: Repository[];
  selectedRepositoryId: number | null;
  onSelectRepository: (repoId: number) => void;
  period: AnalyticsPeriod;
  onChangePeriod: (period: AnalyticsPeriod) => void;
  startDate: string;
  endDate: string;
  onChangeStartDate: (val: string) => void;
  onChangeEndDate: (val: string) => void;
  minObservations: number;
  onChangeMinObservations: (val: number) => void;
  dateError?: string | null;
  loading?: boolean;
  onRefresh: () => void;
}

export const AnalyticsFilters: React.FC<AnalyticsFiltersProps> = ({
  repositories,
  selectedRepositoryId,
  onSelectRepository,
  period,
  onChangePeriod,
  startDate,
  endDate,
  onChangeStartDate,
  onChangeEndDate,
  minObservations,
  onChangeMinObservations,
  dateError,
  loading = false,
  onRefresh,
}) => (
  <Card className="space-y-3">
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
      <div>
        <label htmlFor="analytics-repo" className="block text-xs font-medium text-slate-300">
          Repository
        </label>
        <select
          id="analytics-repo"
          value={selectedRepositoryId ?? ''}
          onChange={(e) => {
            const val = Number(e.target.value);
            if (Number.isFinite(val) && val > 0) onSelectRepository(val);
          }}
          className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
        >
          {repositories.length === 0 ? (
            <option value="">No repositories available</option>
          ) : (
            repositories.map((repo) => (
              <option key={repo.id} value={repo.id}>
                {repo.name}
              </option>
            ))
          )}
        </select>
      </div>

      <div>
        <label htmlFor="analytics-period" className="block text-xs font-medium text-slate-300">
          Time Window
        </label>
        <select
          id="analytics-period"
          value={period}
          onChange={(e) => onChangePeriod(e.target.value as AnalyticsPeriod)}
          className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
        >
          <option value="ALL_TIME">All Time</option>
          <option value="LAST_7_DAYS">Last 7 Days</option>
          <option value="LAST_30_DAYS">Last 30 Days</option>
          <option value="LAST_90_DAYS">Last 90 Days</option>
          <option value="CUSTOM">Custom Range</option>
        </select>
      </div>

      <div>
        <label htmlFor="analytics-min-obs" className="block text-xs font-medium text-slate-300">
          Min Flaky Observations
        </label>
        <input
          id="analytics-min-obs"
          type="number"
          min={2}
          max={100}
          value={minObservations}
          onChange={(e) => onChangeMinObservations(Math.min(100, Math.max(2, Number(e.target.value) || 5)))}
          className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
        />
      </div>

      {period === 'CUSTOM' && (
        <>
          <div>
            <label htmlFor="analytics-start" className="block text-xs font-medium text-slate-300">
              Start Date
            </label>
            <input
              id="analytics-start"
              type="date"
              value={startDate}
              onChange={(e) => onChangeStartDate(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor="analytics-end" className="block text-xs font-medium text-slate-300">
              End Date
            </label>
            <input
              id="analytics-end"
              type="date"
              value={endDate}
              onChange={(e) => onChangeEndDate(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>
        </>
      )}

      <div className="flex items-end">
        <Button variant="secondary" disabled={loading} onClick={onRefresh}>
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh Analytics
        </Button>
      </div>
    </div>

    {dateError && (
      <div
        role="alert"
        className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
      >
        {dateError}
      </div>
    )}
  </Card>
);
