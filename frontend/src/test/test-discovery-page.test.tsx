import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { TestDiscoveryPage } from '../features/tests/TestDiscoveryPage';
import { testCaseGenerationService } from '../services/test-case-generation-service';
import { testCodeGenerationService } from '../services/test-code-generation-service';
import { testDiscoveryService } from '../services/test-discovery-service';
import { testPrioritizationService } from '../services/test-prioritization-service';
import { testStrategyService } from '../services/test-strategy-service';
import type {
  CoverageGap,
  DiscoveredTest,
  PrioritizedTest,
  RegressionPlan,
  TestDiscoveryResult,
  TestDiscoverySummary,
  TestSourceMapping,
  TestStrategy,
} from '../types/models';

const sampleStrategy: TestStrategy = {
  analysis_id: 21,
  agent_name: 'test_strategy',
  agent_version: '1.0',
  execution_status: 'success',
  confidence_score: 88,
  analysis_mode: 'deterministic_fallback',
  strategy_summary: {
    total_recommendations: 1,
    recommendations_by_priority: { HIGH: 1 },
    recommendations_by_type: { UNIT: 1 },
    total_scenarios: 1,
    total_coverage_gaps: 1,
    human_review_required_count: 1,
    prioritization_formula: 'deterministic',
  },
  total_recommendations: 1,
  filtered_recommendations: 1,
  recommendations: [
    {
      recommendation_id: 'REC-1',
      title: 'Test checkout tax multiplier',
      description: 'Verify calculate_total handles tax correctly.',
      test_type: 'UNIT',
      priority: 'HIGH',
      priority_score: 86.0,
      priority_explanation: 'High impact and risk.',
      affected_files: ['app/pricing.py'],
      affected_symbols: ['calculate_total'],
      related_impact_finding_ids: [101],
      related_risk_item_ids: ['RISK-1'],
      dependency_paths: [],
      evidence_references: ['EV-1'],
      reason_for_recommendation: 'Tax multiplier changed in pricing.py.',
      expected_validation_outcome: 'Returns price * 1.1',
      human_review_required: true,
    },
  ],
  coverage_gaps: [],
};

const sampleDiscovered: DiscoveredTest[] = [
  {
    test_identifier: 'tests/test_pricing.py::test_discount',
    test_file_path: 'tests/test_pricing.py',
    function_or_class_name: 'test_discount',
    framework: 'pytest',
    language: 'Python',
    test_type: 'UNIT',
    related_source_files: ['app/pricing.py'],
    related_source_symbols: ['apply_discount'],
    discovery_method: 'AST_DISCOVERY',
    evidence_references: [],
    confidence: 95,
    previously_executed: false,
    execution_status: 'never_executed',
  },
  {
    test_identifier: 'tests/test_legacy.py::test_orphan',
    test_file_path: 'tests/test_legacy.py',
    function_or_class_name: 'test_orphan',
    framework: 'unittest',
    language: 'Python',
    test_type: 'UNIT',
    related_source_files: [],
    related_source_symbols: [],
    discovery_method: 'FRAMEWORK_PATTERN',
    evidence_references: [],
    confidence: 50,
    previously_executed: false,
    execution_status: 'never_executed',
  },
];

const sampleMappings: TestSourceMapping[] = [
  {
    mapping_id: 'MAP-1',
    test_identifier: 'tests/test_pricing.py::test_discount',
    test_file_path: 'tests/test_pricing.py',
    source_file: 'app/pricing.py',
    source_symbol: 'apply_discount',
    mapping_method: 'DIRECT_IMPORT',
    confidence_score: 95,
    evidence_references: [],
  },
];

const sampleGaps: CoverageGap[] = [
  {
    gap_id: 'GAP-1',
    category: 'HIGH_RISK_UNTESTED',
    priority: 'HIGH',
    component_file: 'app/checkout.py',
    component_symbol: 'charge',
    description: 'No discovered test covers checkout.charge.',
    recommended_test_type: 'INTEGRATION',
    related_discovered_tests: [],
    related_impact_finding_ids: [101],
    measured_coverage_available: false,
    measured_coverage_percent: null,
    evidence_references: [],
    human_review_required: true,
  },
];

const sampleSummary: TestDiscoverySummary = {
  total_discovered_tests: 2,
  tests_by_framework: { pytest: 1, unittest: 1 },
  tests_by_language: { Python: 2 },
  tests_by_discovery_method: { AST_DISCOVERY: 1, FRAMEWORK_PATTERN: 1 },
  direct_mappings_count: 1,
  indirect_mappings_count: 0,
  unmapped_tests_count: 1,
  changed_components_with_tests: ['app/pricing.py'],
  changed_components_without_tests: ['app/checkout.py'],
  high_risk_components_without_tests: ['app/checkout.py'],
  execution_verification_counts: { never_executed: 2 },
  measured_coverage_available: false,
  coverage_status_note:
    'No measured coverage report was ingested; coverage is UNKNOWN and not reported as 0%.',
  coverage_gap_breakdown: { HIGH_RISK_UNTESTED: 1 },
};

const samplePrioritized: PrioritizedTest[] = [
  {
    test_identifier: 'tests/test_pricing.py::test_discount',
    test_name: 'test_discount',
    test_file_path: 'tests/test_pricing.py',
    test_framework: 'pytest',
    test_source: 'discovered',
    related_changed_files: ['app/pricing.py'],
    related_changed_symbols: ['apply_discount'],
    related_impact_findings: [101],
    related_risk_findings: [],
    dependency_paths: [],
    evidence_confidence: 95,
    evidence_strength: 'strong',
    is_direct_relationship: true,
    previous_execution_status: 'failed',
    priority_score: 91.5,
    priority_category: 'CRITICAL',
    selection_reasons: [],
    evidence_references: [],
    human_review_required: false,
  },
];

const samplePlan: RegressionPlan = {
  plan_id: 99,
  analysis_id: 21,
  selection_mode: 'IMPACT_BASED',
  prioritization_mode: 'deterministic_fallback',
  human_review_required: true,
  summary: {
    total_eligible_tests: 2,
    total_selected_tests: 1,
    total_excluded_tests: 1,
    tests_by_priority_category: { CRITICAL: 1, NOT_SELECTED: 1 },
    tests_by_framework: { pytest: 1 },
    tests_by_source_type: { discovered: 1 },
    selection_mode: 'IMPACT_BASED',
    selection_confidence_summary: 90,
    tests_associated_with_changed_files: 1,
    tests_associated_with_changed_symbols: 1,
    tests_associated_with_high_risk: 1,
    tests_with_unknown_relevance: 0,
    exclusion_reasons: ['Max tests constraint'],
    human_review_required: true,
  },
  created_at: '2026-12-04T12:00:00Z',
  plan: {
    executive_summary: 'Selected critical pricing test.',
    prioritization_mode: 'deterministic_fallback',
    selection_mode: 'IMPACT_BASED',
    constraints: { max_tests: 1 },
    summary: {
      total_eligible_tests: 2,
      total_selected_tests: 1,
      total_excluded_tests: 1,
      tests_by_priority_category: { CRITICAL: 1, NOT_SELECTED: 1 },
      tests_by_framework: { pytest: 1 },
      tests_by_source_type: { discovered: 1 },
      selection_mode: 'IMPACT_BASED',
      selection_confidence_summary: 90,
      tests_associated_with_changed_files: 1,
      tests_associated_with_changed_symbols: 1,
      tests_associated_with_high_risk: 1,
      tests_with_unknown_relevance: 0,
      exclusion_reasons: ['Max tests constraint'],
      human_review_required: true,
    },
    prioritized_tests: samplePrioritized,
    selected_tests: samplePrioritized,
    excluded_tests: [
      {
        test_identifier: 'tests/test_legacy.py::test_orphan',
        test_name: 'test_orphan',
        test_framework: 'unittest',
        test_source: 'discovered',
        priority_score: 10,
        priority_category: 'NOT_SELECTED',
        exclusion_reason: 'No mapping to changed files.',
        constraint_applied: 'IMPACT_BASED',
      },
    ],
    evidence_references: [],
    human_review_required: true,
    limitations: [],
  },
};

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/analysis/21/tests']}>
      <Routes>
        <Route path="/analysis/:analysisId/tests" element={<TestDiscoveryPage />} />
        <Route path="/analysis/:analysisId/impact" element={<div>Impact Page</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('TestDiscoveryPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(testCaseGenerationService, 'getGeneratedTestCases').mockRejectedValue(
      new Error('none'),
    );
    vi.spyOn(testCodeGenerationService, 'getGeneratedTestCode').mockRejectedValue(
      new Error('none'),
    );
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders strategy, discovery, mappings, unmapped tests, unknown coverage gaps, prioritization, and regression plan', async () => {
    vi.spyOn(testStrategyService, 'getTestStrategy').mockResolvedValue(sampleStrategy);
    vi.spyOn(testDiscoveryService, 'getDiscoveredTests').mockResolvedValue({
      analysis_id: 21,
      total: 2,
      filtered: 2,
      items: sampleDiscovered,
    });
    vi.spyOn(testDiscoveryService, 'getTestMappings').mockResolvedValue({
      analysis_id: 21,
      total: 1,
      items: sampleMappings,
    });
    vi.spyOn(testDiscoveryService, 'getCoverageGaps').mockResolvedValue({
      analysis_id: 21,
      total: 1,
      filtered: 1,
      items: sampleGaps,
    });
    vi.spyOn(testDiscoveryService, 'getSummary').mockResolvedValue(sampleSummary);
    vi.spyOn(testPrioritizationService, 'getPrioritizedTests').mockResolvedValue({
      analysis_id: 21,
      total: 1,
      filtered: 1,
      items: samplePrioritized,
    });
    vi.spyOn(testPrioritizationService, 'listRegressionPlans').mockResolvedValue({
      analysis_id: 21,
      total: 1,
      items: [samplePlan],
    });

    renderPage();

    expect(
      await screen.findByRole('heading', { name: /test intelligence \(analysis #21\)/i }),
    ).toBeInTheDocument();
    expect(screen.getByText('Test checkout tax multiplier')).toBeInTheDocument();

    // Test Discovery + Mappings + Unmapped tests
    fireEvent.click(screen.getByRole('button', { name: /test discovery/i }));
    expect(await screen.findByText('test_discount')).toBeInTheDocument();
    expect(screen.getByText('DIRECT_IMPORT')).toBeInTheDocument();
    expect(screen.getByText(/unmapped discovered tests \(1\)/i)).toBeInTheDocument();

    // Coverage Gaps + Unknown coverage state
    fireEvent.click(screen.getByRole('button', { name: /coverage gaps/i }));
    expect((await screen.findAllByText('HIGH_RISK_UNTESTED')).length).toBeGreaterThan(1);
    expect(screen.getByText('Coverage: UNKNOWN')).toBeInTheDocument();

    // Test Prioritization
    fireEvent.click(screen.getByRole('button', { name: /test prioritization/i }));
    expect(await screen.findByText('91.5')).toBeInTheDocument();
    expect(screen.getAllByText('CRITICAL').length).toBeGreaterThan(1);

    // Regression Plan
    fireEvent.click(screen.getByRole('button', { name: 'Regression Plan' }));
    expect(await screen.findByText(/selected tests \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText(/excluded tests \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText('No mapping to changed files.')).toBeInTheDocument();
  });

  it('triggers Discover Tests and Create Regression Plan actions with error/success feedback', async () => {
    vi.spyOn(testStrategyService, 'getTestStrategy').mockRejectedValue(new Error('not run'));
    vi.spyOn(testDiscoveryService, 'getDiscoveredTests').mockRejectedValue(new Error('not run'));
    vi.spyOn(testDiscoveryService, 'getTestMappings').mockRejectedValue(new Error('not run'));
    vi.spyOn(testDiscoveryService, 'getCoverageGaps').mockRejectedValue(new Error('not run'));
    vi.spyOn(testDiscoveryService, 'getSummary').mockRejectedValue(new Error('not run'));
    vi.spyOn(testPrioritizationService, 'getPrioritizedTests').mockRejectedValue(
      new Error('not run'),
    );
    vi.spyOn(testPrioritizationService, 'listRegressionPlans').mockRejectedValue(
      new Error('not run'),
    );

    const discoverResult: TestDiscoveryResult = {
      report_id: 1,
      analysis_id: 21,
      repository_id: 5,
      discovery_mode: 'deterministic_fallback',
      human_review_required: true,
      summary: sampleSummary,
      created_at: '2026-12-04T12:00:00Z',
      output: {
        executive_summary: 'Discovered 2 tests.',
        discovery_mode: 'deterministic_fallback',
        summary: sampleSummary,
        discovered_tests: sampleDiscovered,
        mappings: sampleMappings,
        coverage_gaps: sampleGaps,
        recommendations: [],
        confidence_score: 85,
        human_review_required: true,
        limitations: [],
      },
    };

    const discoverSpy = vi
      .spyOn(testDiscoveryService, 'discoverTests')
      .mockResolvedValue(discoverResult);
    const planSpy = vi
      .spyOn(testPrioritizationService, 'prioritizeTests')
      .mockResolvedValue(samplePlan);

    renderPage();

    expect(
      await screen.findByText(/test strategy agent output unavailable/i),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /test discovery/i }));
    fireEvent.click(screen.getByRole('button', { name: 'Discover Tests' }));

    await waitFor(() => {
      expect(discoverSpy).toHaveBeenCalledWith(21);
    });
    expect(await screen.findByText('test_discount')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Regression Plan' }));
    fireEvent.click(screen.getByRole('button', { name: 'Create Regression Plan' }));

    await waitFor(() => {
      expect(planSpy).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText(/selected tests \(1\)/i)).toBeInTheDocument();
  });
});
