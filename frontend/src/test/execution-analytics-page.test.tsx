import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ExecutionAnalyticsPage } from '../features/analytics/ExecutionAnalyticsPage';
import { executionAnalyticsService } from '../services/execution-analytics-service';
import { regressionAnalyticsService } from '../services/regression-analytics-service';
import { repositoryService } from '../services/repository-service';
import type {
  ExecutionAnalytics,
  FlakyTestCandidate,
  RegressionComparison,
  RegressionPattern,
  Repository,
  TestReliabilityMetric,
} from '../types/models';

const sampleRepo: Repository = {
  id: 3,
  name: 'billing-core',
  source_type: 'github',
  repository_url: 'https://github.com/acme/billing-core',
  default_branch: 'main',
  ingestion_status: 'completed',
  created_at: '2026-11-30T09:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
};

const sampleFlaky: FlakyTestCandidate = {
  test_identifier: 'tests/test_retry.py::test_timeout_race',
  total_completed_observations: 8,
  passed_count: 5,
  failed_count: 3,
  outcome_transition_count: 4,
  flakiness_indicator: 0.57,
  classification: 'POTENTIAL_FLAKY',
  failure_pattern_type: 'alternating_pass_fail',
  supporting_execution_ids: [10, 11, 12],
  failure_categories: ['timeout'],
  confidence: 78,
  human_review_required: true,
};

const samplePattern: RegressionPattern = {
  pattern_id: 'PAT-1',
  pattern_type: 'newly_failing_after_change',
  description: 'test_tax_calc began failing in Analysis #14.',
  affected_tests: ['tests/test_tax.py::test_tax_calc'],
  related_source_components: ['app/pricing.py'],
  historical_execution_ids: [12, 14],
  related_analysis_ids: [14],
  failure_categories: ['assertion_error'],
  evidence_strength: 'moderate',
  confidence: 72,
  human_review_required: true,
  sample_size: 4,
};

const sampleReliability: TestReliabilityMetric = {
  test_identifier: 'tests/test_tax.py::test_tax_calc',
  total_observations: 10,
  passed_count: 9,
  failed_count: 1,
  skipped_count: 0,
  retry_count: 0,
  pass_rate: 90,
  reliability_score: 90,
  reliability_category: 'MOSTLY_RELIABLE',
  confidence_score: 85,
  rationale: '9 of 10 runs passed.',
};

const sampleAnalytics: ExecutionAnalytics = {
  executive_summary: '12 executions analyzed.',
  analytics_mode: 'deterministic_fallback',
  repository_id: 3,
  summary: {
    period: 'ALL_TIME',
    sample_size: 12,
    unique_tests_count: 4,
    total_executions: 12,
    passed_executions: 9,
    failed_executions: 2,
    skipped_executions: 1,
    cancelled_executions: 0,
    pass_rate_denominator: 11,
    pass_rate: 81.8,
    failure_rate: 18.2,
    pass_rate_note: 'Excludes skipped and cancelled executions.',
    average_duration_seconds: null,
    median_duration_seconds: null,
    duration_sample_size: 0,
    data_available: true,
  },
  failure_trend: {
    trend: 'STABLE',
    sample_size: 12,
    bucket_points: [{ label: 'Dec 1', failure_rate: 15 }, { label: 'Dec 2', failure_rate: 20 }],
    rationale: 'Failure rate remained stable.',
  },
  duration_metrics: {
    sample_size: 0,
    duration_trend: 'INSUFFICIENT_DATA',
    slowest_tests: [],
    duration_spike_tests: [],
  },
  flaky_test_candidates: [sampleFlaky],
  regression_patterns: [samplePattern],
  reliability_metrics: [sampleReliability],
  human_review_required: true,
};

const sampleComparison: RegressionComparison = {
  baseline_label: 'Analysis #10',
  current_label: 'Analysis #14',
  baseline_sample_size: 5,
  current_sample_size: 5,
  baseline_pass_rate: 100,
  current_pass_rate: 80,
  pass_rate_delta: -20,
  newly_failing_tests: ['tests/test_tax.py::test_tax_calc'],
  recovered_tests: [],
  recurring_failures: [],
  new_failure_categories: ['assertion_error'],
  duration_delta_seconds: null,
  newly_detected_flaky_tests: [],
  population_difference_note: 'Both populations share the same 5 tests.',
};

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/analytics']}>
      <Routes>
        <Route path="/analytics" element={<ExecutionAnalyticsPage />} />
        <Route path="/analysis/:analysisId" element={<div>Analysis Detail</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('ExecutionAnalyticsPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders KPIs, unavailable duration, trends, flaky tests, regressions, reliability, and historical comparison', async () => {
    vi.spyOn(repositoryService, 'list').mockResolvedValue({
      items: [sampleRepo],
      total: 1,
      skip: 0,
      limit: 100,
    });
    vi.spyOn(executionAnalyticsService, 'getForRepository').mockResolvedValue(sampleAnalytics);
    vi.spyOn(executionAnalyticsService, 'getTrends').mockResolvedValue(
      sampleAnalytics.failure_trend!,
    );
    vi.spyOn(executionAnalyticsService, 'getFlakyTests').mockResolvedValue({
      repository_id: 3,
      total: 1,
      items: [sampleFlaky],
    });
    vi.spyOn(regressionAnalyticsService, 'getRegressionPatterns').mockResolvedValue({
      repository_id: 3,
      total: 1,
      items: [samplePattern],
    });
    vi.spyOn(executionAnalyticsService, 'getTestReliability').mockResolvedValue({
      repository_id: 3,
      total: 1,
      items: [sampleReliability],
    });
    const compareSpy = vi
      .spyOn(regressionAnalyticsService, 'comparePeriods')
      .mockResolvedValue(sampleComparison);

    renderPage();

    expect(
      await screen.findByRole('heading', { name: 'Historical Execution Analytics' }),
    ).toBeInTheDocument();
    expect(await screen.findByText('81.8%')).toBeInTheDocument();
    // Missing duration remains Unavailable, not 0s
    expect(screen.getByText('Unavailable')).toBeInTheDocument();
    expect(screen.getByText('Duration metrics unavailable')).toBeInTheDocument();

    // Flaky Tests tab
    fireEvent.click(screen.getByRole('button', { name: /flaky tests \(1\)/i }));
    expect(
      await screen.findByText('tests/test_retry.py::test_timeout_race'),
    ).toBeInTheDocument();
    expect(screen.getByText('POTENTIAL_FLAKY')).toBeInTheDocument();

    // Regression Intelligence tab
    fireEvent.click(screen.getByRole('button', { name: /regression intelligence \(1\)/i }));
    expect(await screen.findByText('newly_failing_after_change')).toBeInTheDocument();
    expect(screen.getByText('Analysis #14')).toBeInTheDocument();

    // Test Reliability tab
    fireEvent.click(screen.getByRole('button', { name: /test reliability \(1\)/i }));
    expect(await screen.findByText('MOSTLY_RELIABLE')).toBeInTheDocument();

    // Historical Comparison tab
    fireEvent.click(screen.getByRole('button', { name: 'Historical Comparison' }));
    fireEvent.change(screen.getByLabelText('Baseline Analysis ID (optional)'), {
      target: { value: '10' },
    });
    fireEvent.change(screen.getByLabelText('Current Analysis ID (optional)'), {
      target: { value: '14' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Compare Historical Runs' }));

    await waitFor(() => {
      expect(compareSpy).toHaveBeenCalledWith(3, {
        baseline_analysis_id: 10,
        current_analysis_id: 14,
        baseline_start_date: null,
        current_start_date: null,
      });
    });
    expect(await screen.findByText('-20.0%')).toBeInTheDocument();
  });

  it('handles empty historical data and API errors cleanly', async () => {
    vi.spyOn(repositoryService, 'list').mockResolvedValue({
      items: [sampleRepo],
      total: 1,
      skip: 0,
      limit: 100,
    });
    vi.spyOn(executionAnalyticsService, 'getForRepository').mockRejectedValue(
      new Error('Analytics service unavailable'),
    );

    renderPage();

    expect(await screen.findByText(/analytics service unavailable/i)).toBeInTheDocument();
  });
});
