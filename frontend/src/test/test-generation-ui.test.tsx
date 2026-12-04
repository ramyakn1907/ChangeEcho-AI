import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { TestGenerationPage } from '../features/tests/TestGenerationPage';
import { testCaseGenerationService } from '../services/test-case-generation-service';
import { testCodeGenerationService } from '../services/test-code-generation-service';
import { testDiscoveryService } from '../services/test-discovery-service';
import { testPrioritizationService } from '../services/test-prioritization-service';
import { testStrategyService } from '../services/test-strategy-service';
import type {
  GeneratedTestCase,
  GeneratedTestCasesResponse,
  GeneratedTestCodeResponse,
  TestCodeArtifact,
} from '../types/models';

const sampleCase1: GeneratedTestCase = {
  test_case_id: 'TC-101',
  title: 'Verify tax calculation on positive price',
  description: 'Ensures calculate_total applies 10% tax.',
  objective: 'Verify tax multiplier',
  test_category: 'POSITIVE',
  test_type: 'UNIT',
  priority: 'HIGH',
  status: 'validated',
  preconditions: [{ description: 'Pricing module is importable.' }],
  test_steps: [
    {
      step_number: 1,
      action: 'Call calculate_total(100)',
      expected_observation: 'Returns 110.0',
    },
  ],
  expected_results: [{ description: 'Total equals 110.0', assertion_target: 'return value' }],
  related_files: ['app/pricing.py'],
  related_symbols: ['calculate_total'],
  evidence_references: ['EV-1'],
  human_review_required: false,
  generation_mode: 'deterministic_fallback',
};

const sampleCase2: GeneratedTestCase = {
  test_case_id: 'TC-102',
  title: 'Verify negative price raises ValueError',
  description: 'Negative input should be rejected.',
  objective: 'Boundary validation',
  test_category: 'NEGATIVE',
  test_type: 'UNIT',
  priority: 'CRITICAL',
  status: 'needs_review',
  preconditions: [{ description: 'Pricing module is importable.' }],
  test_steps: [{ step_number: 1, action: 'Call calculate_total(-5)' }],
  expected_results: [{ description: 'Raises ValueError' }],
  related_files: ['app/pricing.py'],
  related_symbols: ['calculate_total'],
  human_review_required: true,
  generation_mode: 'ai_assisted',
};

const sampleCasesResp: GeneratedTestCasesResponse = {
  analysis_id: 31,
  agent_name: 'test_case_generation',
  agent_version: '1.0',
  execution_status: 'success',
  confidence_score: 85,
  generation_mode: 'deterministic_fallback',
  summary: {
    total_test_cases: 2,
    cases_by_category: { POSITIVE: 1, NEGATIVE: 1 },
    cases_by_priority: { HIGH: 1, CRITICAL: 1 },
    human_review_required_count: 1,
    insufficient_evidence_count: 0,
    rejected_or_downgraded_count: 0,
  },
  total_test_cases: 2,
  filtered_test_cases: 2,
  test_cases: [sampleCase1, sampleCase2],
};

const sampleArtifact1: TestCodeArtifact = {
  generated_code_id: 'CODE-1',
  test_case_id: 'TC-101',
  language: 'python',
  framework: 'pytest',
  file_name: 'test_pricing_generated.py',
  source_code: 'def test_calculate_total():\n    assert 110 == 110\n',
  syntax_validation_status: 'valid',
  static_validation_status: 'safe',
  validation: {
    syntax_valid: true,
    static_safe: true,
    status: 'needs_review',
    findings: [],
  },
  status: 'needs_review',
  missing_implementation_details: ['Replace placeholder assertion with actual import'],
  generation_mode: 'deterministic_fallback',
  human_review_required: true,
};

const sampleArtifact2: TestCodeArtifact = {
  generated_code_id: 'CODE-2',
  test_case_id: 'TC-102',
  language: 'python',
  framework: 'pytest',
  file_name: 'test_negative_pricing.py',
  source_code: 'import os\ndef test_bad():\n    os.system("ls")\n',
  syntax_validation_status: 'valid',
  static_validation_status: 'unsafe',
  validation: {
    syntax_valid: true,
    static_safe: false,
    status: 'rejected_unsafe',
    findings: [
      {
        validation_status: 'unsafe_operation',
        severity: 'critical',
        line_number: 3,
        explanation: 'Disallowed call to os.system detected.',
        recommended_correction: 'Remove os.system call.',
      },
    ],
  },
  status: 'rejected_unsafe',
  generation_mode: 'ai_assisted',
  human_review_required: true,
};

const sampleCodeResp: GeneratedTestCodeResponse = {
  analysis_id: 31,
  agent_name: 'test_code_generation',
  agent_version: '1.0',
  execution_status: 'success',
  confidence_score: 80,
  generation_mode: 'deterministic_fallback',
  summary: {
    total_artifacts: 2,
    valid_count: 1,
    template_count: 0,
    rejected_unsafe_count: 1,
    human_review_required_count: 2,
  },
  total_artifacts: 2,
  filtered_artifacts: 2,
  artifacts: [sampleArtifact1, sampleArtifact2],
};

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/analysis/31/tests']}>
      <Routes>
        <Route path="/analysis/:analysisId/tests" element={<TestGenerationPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('TestGenerationPage (Test Case & Test Code Generation)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(testStrategyService, 'getTestStrategy').mockRejectedValue(new Error('none'));
    vi.spyOn(testDiscoveryService, 'getDiscoveredTests').mockRejectedValue(new Error('none'));
    vi.spyOn(testDiscoveryService, 'getTestMappings').mockRejectedValue(new Error('none'));
    vi.spyOn(testDiscoveryService, 'getCoverageGaps').mockRejectedValue(new Error('none'));
    vi.spyOn(testDiscoveryService, 'getSummary').mockRejectedValue(new Error('none'));
    vi.spyOn(testPrioritizationService, 'getPrioritizedTests').mockRejectedValue(new Error('none'));
    vi.spyOn(testPrioritizationService, 'listRegressionPlans').mockRejectedValue(new Error('none'));
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders generated test cases, search/filters, preconditions, steps, and generated code with validation + copy', async () => {
    vi.spyOn(testCaseGenerationService, 'getGeneratedTestCases').mockResolvedValue(sampleCasesResp);
    vi.spyOn(testCodeGenerationService, 'getGeneratedTestCode').mockResolvedValue(sampleCodeResp);

    const writeTextMock = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: writeTextMock },
      configurable: true,
    });

    renderPage();

    fireEvent.click(await screen.findByRole('button', { name: /generated test cases \(2\)/i }));
    expect(
      await screen.findByRole('heading', { name: /Verify tax calculation on positive price/ }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Verify negative price raises ValueError/)).toBeInTheDocument();

    // Preconditions & steps for selected TC-101
    expect(screen.getByText('Pricing module is importable.')).toBeInTheDocument();
    expect(screen.getByText(/Step 1: Call calculate_total\(100\)/)).toBeInTheDocument();

    // Filter by search
    fireEvent.change(screen.getByLabelText('Search generated test cases'), {
      target: { value: 'negative' },
    });
    expect(screen.getByText(/Verify negative price raises ValueError/)).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: /TC-101/ }),
    ).not.toBeInTheDocument();

    // Switch to Generated Test Code tab
    fireEvent.click(screen.getByRole('button', { name: /generated test code \(2\)/i }));
    expect(await screen.findByText(/assert 110 == 110/)).toBeInTheDocument();
    expect(screen.getByText('Not Executed')).toBeInTheDocument();

    // Copy action
    fireEvent.click(screen.getByRole('button', { name: /copy code/i }));
    await waitFor(() => {
      expect(writeTextMock).toHaveBeenCalledWith(sampleArtifact1.source_code);
    });

    // Select rejected_unsafe artifact to verify validation findings
    fireEvent.click(screen.getByText('test_negative_pricing.py'));
    expect(
      await screen.findByText(/disallowed call to os\.system detected/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/static safety checks flagged unsafe operations/i),
    ).toBeInTheDocument();
  });

  it('triggers Generate Test Cases with confirmation dialog and handles API error', async () => {
    vi.spyOn(testCaseGenerationService, 'getGeneratedTestCases').mockRejectedValue(
      new Error('none'),
    );
    vi.spyOn(testCodeGenerationService, 'getGeneratedTestCode').mockRejectedValue(
      new Error('none'),
    );
    const genSpy = vi
      .spyOn(testCaseGenerationService, 'generateTestCases')
      .mockRejectedValue(new Error('Test strategy required first'));

    renderPage();

    fireEvent.click(await screen.findByRole('button', { name: /generated test cases \(0\)/i }));
    fireEvent.click(screen.getByRole('button', { name: 'Generate Test Cases' }));

    const dialog = screen.getByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Generate Test Cases' }));

    await waitFor(() => {
      expect(genSpy).toHaveBeenCalledWith(31);
    });
    expect(await screen.findByText(/test strategy required first/i)).toBeInTheDocument();
  });
});
