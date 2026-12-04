import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '../services/api-client';
import { executionAnalyticsService } from '../services/execution-analytics-service';
import { regressionAnalyticsService } from '../services/regression-analytics-service';

describe('executionAnalyticsService and regressionAnalyticsService', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('calls executionAnalyticsService endpoints with expected paths and query params', async () => {
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({});

    await executionAnalyticsService.getForRepository(3, {
      period: 'CUSTOM',
      start_date: '2026-11-01T00:00:00Z',
      end_date: '2026-12-01T23:59:59Z',
    });
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/repositories/3/execution-analytics?period=CUSTOM&start_date=2026-11-01T00%3A00%3A00Z&end_date=2026-12-01T23%3A59%3A59Z',
      { signal: undefined },
    );

    await executionAnalyticsService.getForAnalysis(14);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/14/execution-analytics', {
      signal: undefined,
    });

    await executionAnalyticsService.generateForAnalysis(14, { period: 'LAST_30_DAYS' });
    expect(postSpy).toHaveBeenCalledWith('/api/v1/analyses/14/execution-analytics', {
      period: 'LAST_30_DAYS',
    });

    await executionAnalyticsService.getTrends(3, 'LAST_7_DAYS');
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/repositories/3/execution-trends?period=LAST_7_DAYS',
      { signal: undefined },
    );

    await executionAnalyticsService.getFlakyTests(3, { min_observations: 6 });
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/repositories/3/flaky-tests?min_observations=6&limit=100&offset=0',
      { signal: undefined },
    );

    await executionAnalyticsService.getTestReliability(3);
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/repositories/3/test-reliability?limit=100&offset=0',
      { signal: undefined },
    );
  });

  it('calls regressionAnalyticsService endpoints for patterns and comparisons', async () => {
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({});

    await regressionAnalyticsService.getRegressionPatterns(3, 50, 10);
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/repositories/3/regression-patterns?limit=50&offset=10',
      { signal: undefined },
    );

    await regressionAnalyticsService.comparePeriods(3, {
      baseline_analysis_id: 10,
      current_analysis_id: 14,
    });
    expect(postSpy).toHaveBeenCalledWith('/api/v1/repositories/3/execution-analytics/compare', {
      baseline_analysis_id: 10,
      current_analysis_id: 14,
    });
  });
});
