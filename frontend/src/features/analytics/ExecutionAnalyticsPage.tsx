import React, { useCallback, useEffect, useState } from 'react';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { PageHeader } from '../../components/common/PageHeader';
import {
  EmptyState,
  ErrorState,
  SkeletonLoader,
} from '../../components/feedback/FeedbackStates';
import { ToastNotification, type ToastMessage } from '../../components/feedback/ToastNotification';
import { executionAnalyticsService } from '../../services/execution-analytics-service';
import { regressionAnalyticsService } from '../../services/regression-analytics-service';
import { repositoryService } from '../../services/repository-service';
import type {
  AnalyticsPeriod,
  ComparePeriodsRequest,
  ExecutionAnalytics,
  ExecutionTrend,
  FlakyTestCandidate,
  RegressionComparison,
  RegressionPattern,
  Repository,
  TestReliabilityMetric,
} from '../../types/models';
import { AnalyticsFilters } from './AnalyticsFilters';
import { ExecutionAnalyticsDashboard } from './ExecutionAnalyticsDashboard';
import { ExecutionTrendCharts } from './ExecutionTrendCharts';
import { FlakyTestAnalysisPanel } from './FlakyTestAnalysisPanel';
import { HistoricalComparisonPanel } from './HistoricalComparisonPanel';
import { RegressionIntelligencePanel } from './RegressionIntelligencePanel';
import { TestReliabilityPanel } from './TestReliabilityPanel';

type AnalyticsTab =
  | 'overview'
  | 'trends'
  | 'flaky'
  | 'regressions'
  | 'reliability'
  | 'comparison';

export const ExecutionAnalyticsPage: React.FC = () => {
  const [activeTab, setActiveTab] = useState<AnalyticsTab>('overview');
  const [repositories, setRepositories] = useState<Repository[]>([]);
  const [selectedRepoId, setSelectedRepoId] = useState<number | null>(null);
  const [period, setPeriod] = useState<AnalyticsPeriod>('ALL_TIME');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [minObservations, setMinObservations] = useState(5);
  const [dateError, setDateError] = useState<string | null>(null);

  const [analytics, setAnalytics] = useState<ExecutionAnalytics | null>(null);
  const [trends, setTrends] = useState<ExecutionTrend | null>(null);
  const [flakyCandidates, setFlakyCandidates] = useState<FlakyTestCandidate[]>([]);
  const [regressionPatterns, setRegressionPatterns] = useState<RegressionPattern[]>([]);
  const [reliabilityMetrics, setReliabilityMetrics] = useState<TestReliabilityMetric[]>([]);
  const [comparison, setComparison] = useState<RegressionComparison | null>(null);

  const [loading, setLoading] = useState(true);
  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastMessage | null>(null);

  const loadAnalyticsForRepo = useCallback(
    async (repoId: number) => {
      if (period === 'CUSTOM' && startDate && endDate && startDate > endDate) {
        setDateError('Start date must be on or before end date.');
        return;
      }
      setDateError(null);
      setLoading(true);
      setError(null);

      try {
        const params = {
          period,
          start_date: period === 'CUSTOM' && startDate ? `${startDate}T00:00:00Z` : undefined,
          end_date: period === 'CUSTOM' && endDate ? `${endDate}T23:59:59Z` : undefined,
        };

        const [analyticsRes, trendsRes, flakyRes, patternsRes, reliabilityRes] =
          await Promise.allSettled([
            executionAnalyticsService.getForRepository(repoId, params),
            executionAnalyticsService.getTrends(repoId, period),
            executionAnalyticsService.getFlakyTests(repoId, {
              min_observations: minObservations,
            }),
            regressionAnalyticsService.getRegressionPatterns(repoId),
            executionAnalyticsService.getTestReliability(repoId),
          ]);

        if (analyticsRes.status === 'rejected') {
          throw analyticsRes.reason;
        }

        const data = analyticsRes.value;
        setAnalytics(data);
        setTrends(trendsRes.status === 'fulfilled' ? trendsRes.value : (data.failure_trend ?? null));
        setFlakyCandidates(
          flakyRes.status === 'fulfilled'
            ? flakyRes.value.items
            : data.flaky_test_candidates,
        );
        setRegressionPatterns(
          patternsRes.status === 'fulfilled'
            ? patternsRes.value.items
            : (data.regression_patterns ?? []),
        );
        setReliabilityMetrics(
          reliabilityRes.status === 'fulfilled'
            ? reliabilityRes.value.items
            : (data.reliability_metrics ?? []),
        );
        setComparison(data.historical_comparison ?? null);
      } catch (err) {
        setError(
          err instanceof Error ? err.message : 'Unable to load execution analytics.',
        );
        setAnalytics(null);
      } finally {
        setLoading(false);
      }
    },
    [period, startDate, endDate, minObservations],
  );

  useEffect(() => {
    let active = true;
    const init = async () => {
      setLoading(true);
      try {
        const repoList = await repositoryService.list(0, 100);
        if (!active) return;
        setRepositories(repoList.items);
        if (repoList.items[0]) {
          setSelectedRepoId(repoList.items[0].id);
        } else {
          setLoading(false);
        }
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : 'Unable to load repositories.');
        setLoading(false);
      }
    };
    void init();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (selectedRepoId) {
      void loadAnalyticsForRepo(selectedRepoId);
    }
  }, [selectedRepoId, loadAnalyticsForRepo]);

  const handleCompare = async (payload: ComparePeriodsRequest) => {
    if (!selectedRepoId || comparing) return;
    setComparing(true);
    try {
      const res = await regressionAnalyticsService.comparePeriods(selectedRepoId, payload);
      setComparison(res);
      setToast({
        type: 'success',
        message: `Compared ${res.baseline_label} vs ${res.current_label}.`,
      });
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Historical comparison failed.',
      });
    } finally {
      setComparing(false);
    }
  };

  const tabs: Array<{ id: AnalyticsTab; label: string }> = [
    { id: 'overview', label: 'Overview' },
    { id: 'trends', label: 'Execution Trends' },
    { id: 'flaky', label: `Flaky Tests (${flakyCandidates.length})` },
    { id: 'regressions', label: `Regression Intelligence (${regressionPatterns.length})` },
    { id: 'reliability', label: `Test Reliability (${reliabilityMetrics.length})` },
    { id: 'comparison', label: 'Historical Comparison' },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Historical Execution Analytics"
        description="Pass-rate trends, test reliability scores, flaky-test candidates, and regression intelligence."
      />

      <ToastNotification toast={toast} onDismiss={() => setToast(null)} />

      <AnalyticsFilters
        repositories={repositories}
        selectedRepositoryId={selectedRepoId}
        onSelectRepository={setSelectedRepoId}
        period={period}
        onChangePeriod={setPeriod}
        startDate={startDate}
        endDate={endDate}
        onChangeStartDate={setStartDate}
        onChangeEndDate={setEndDate}
        minObservations={minObservations}
        onChangeMinObservations={setMinObservations}
        dateError={dateError}
        loading={loading}
        onRefresh={() => {
          if (selectedRepoId) void loadAnalyticsForRepo(selectedRepoId);
        }}
      />

      {loading ? (
        <Card>
          <SkeletonLoader lines={6} />
        </Card>
      ) : error ? (
        <ErrorState
          title="Failed to load execution analytics"
          message={error}
          onRetry={() => {
            if (selectedRepoId) void loadAnalyticsForRepo(selectedRepoId);
          }}
        />
      ) : !selectedRepoId ? (
        <Card>
          <EmptyState
            title="No repositories registered"
            description="Register and analyze a repository to inspect historical execution analytics."
          />
        </Card>
      ) : (
        <>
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

          {activeTab === 'overview' && (
            <div className="space-y-6">
              <ExecutionAnalyticsDashboard analytics={analytics} />
              <ExecutionTrendCharts
                summary={analytics?.summary ?? null}
                trend={trends}
                durationMetrics={analytics?.duration_metrics ?? null}
              />
            </div>
          )}

          {activeTab === 'trends' && (
            <ExecutionTrendCharts
              summary={analytics?.summary ?? null}
              trend={trends}
              durationMetrics={analytics?.duration_metrics ?? null}
            />
          )}

          {activeTab === 'flaky' && (
            <FlakyTestAnalysisPanel
              candidates={flakyCandidates}
              minObservations={minObservations}
            />
          )}

          {activeTab === 'regressions' && (
            <RegressionIntelligencePanel patterns={regressionPatterns} />
          )}

          {activeTab === 'reliability' && (
            <TestReliabilityPanel metrics={reliabilityMetrics} />
          )}

          {activeTab === 'comparison' && (
            <HistoricalComparisonPanel
              repositoryId={selectedRepoId}
              comparison={comparison}
              comparing={comparing}
              onCompare={(payload) => void handleCompare(payload)}
            />
          )}
        </>
      )}
    </div>
  );
};
