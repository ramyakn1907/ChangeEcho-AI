import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '../services/api-client';
import { testDiscoveryService } from '../services/test-discovery-service';
import { testPrioritizationService } from '../services/test-prioritization-service';
import { testStrategyService } from '../services/test-strategy-service';

describe('testStrategyService, testDiscoveryService, and testPrioritizationService', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('calls testStrategyService endpoints with expected paths and query params', async () => {
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});

    await testStrategyService.getTestStrategy(15, {
      priority: 'HIGH',
      test_type: 'UNIT',
      human_review_required: true,
    });
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/analyses/15/test-strategy?priority=HIGH&test_type=UNIT&human_review_required=true',
    );

    await testStrategyService.getGeneratedTestCases(15);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/15/generated-test-cases');
  });

  it('calls testDiscoveryService endpoints with expected paths and query params', async () => {
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({});
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});

    await testDiscoveryService.discoverTests(15);
    expect(postSpy).toHaveBeenCalledWith('/api/v1/analyses/15/discover-tests', {});

    await testDiscoveryService.getDiscoveredTests(15, {
      framework: 'pytest',
      discovery_method: 'AST_DISCOVERY',
    });
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/analyses/15/discovered-tests?framework=pytest&discovery_method=AST_DISCOVERY',
    );

    await testDiscoveryService.getTestMappings(15, 50, 5);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/15/test-mappings?limit=50&offset=5');

    await testDiscoveryService.getCoverageGaps(15, {
      category: 'HIGH_RISK_UNTESTED',
      priority: 'HIGH',
    });
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/analyses/15/coverage-gaps?category=HIGH_RISK_UNTESTED&priority=HIGH',
    );

    await testDiscoveryService.getSummary(15);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/15/test-discovery-summary');
  });

  it('calls testPrioritizationService endpoints with expected paths and payloads', async () => {
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({});
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});

    await testPrioritizationService.prioritizeTests(15, {
      selection_mode: 'RISK_BASED',
      constraints: { max_tests: 20 },
    });
    expect(postSpy).toHaveBeenCalledWith('/api/v1/analyses/15/prioritize-tests', {
      selection_mode: 'RISK_BASED',
      constraints: { max_tests: 20 },
    });

    await testPrioritizationService.getPrioritizedTests(15, {
      category: 'CRITICAL',
      framework: 'pytest',
    });
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/analyses/15/prioritized-tests?category=CRITICAL&framework=pytest',
    );

    await testPrioritizationService.listRegressionPlans(15);
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/analyses/15/regression-plans?limit=50&offset=0',
    );

    await testPrioritizationService.getRegressionPlan(3);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/regression-plans/3');

    await testPrioritizationService.getSelectedTests(3);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/regression-plans/3/selected-tests?limit=100&offset=0');

    await testPrioritizationService.getExcludedTests(3);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/regression-plans/3/excluded-tests?limit=100&offset=0');
  });
});
