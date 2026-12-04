import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { TestExecutionPage } from '../features/execution/TestExecutionPage';
import { executionOrchestrationService } from '../services/execution-orchestration-service';
import { testApprovalService } from '../services/test-approval-service';
import { testCodeGenerationService } from '../services/test-code-generation-service';
import { testExecutionService } from '../services/test-execution-service';
import { testPrioritizationService } from '../services/test-prioritization-service';
import type {
  SandboxHealth,
  TestCodeArtifact,
  TestExecution,
  TestExecutionResultsResponse,
} from '../types/models';

const readyHealth: SandboxHealth = {
  ready: true,
  sandbox_enabled: true,
  config_valid: true,
  docker_available: true,
  image_available: true,
  image_name: 'changeecho-pytest-sandbox:latest',
  detail: 'Docker sandbox is ready.',
};

const notReadyHealth: SandboxHealth = {
  ready: false,
  sandbox_enabled: true,
  config_valid: true,
  docker_available: false,
  image_available: false,
  image_name: 'changeecho-pytest-sandbox:latest',
  detail: 'Docker daemon is not reachable.',
};

const sampleArtifact: TestCodeArtifact = {
  generated_code_id: 'CODE-1',
  test_case_id: 'TC-1',
  language: 'python',
  framework: 'pytest',
  file_name: 'test_pricing.py',
  source_code: 'def test_ok():\n    assert True\n',
  status: 'needs_review',
  generation_mode: 'deterministic_fallback',
  human_review_required: true,
};

const queuedExecution: TestExecution = {
  execution_id: 50,
  analysis_id: 40,
  selected_code_ids: ['CODE-1'],
  explicit_approval: true,
  approved_by: 'alice',
  execution_status: 'queued',
  created_at: '2026-12-04T12:00:00Z',
  execution_enabled: true,
};

const completedExecution: TestExecution = {
  ...queuedExecution,
  execution_status: 'completed',
  started_at: '2026-12-04T12:01:00Z',
  completed_at: '2026-12-04T12:01:05Z',
  exit_code: 1,
  summary: {
    total_selected: 1,
    total_tests: 2,
    passed: 1,
    failed: 1,
    skipped: 0,
    errors: 0,
    execution_enabled: true,
    sandbox_mode: 'docker',
    note: 'Executed in Docker sandbox',
  },
};

const sampleResults: TestExecutionResultsResponse = {
  execution_id: 50,
  analysis_id: 40,
  execution_status: 'completed',
  summary: completedExecution.summary!,
  results: [
    {
      id: 1,
      test_name: 'test_ok',
      status: 'passed',
      duration: 0.12,
    },
    {
      id: 2,
      test_name: 'test_tax',
      status: 'failed',
      error_message: 'AssertionError: expected 110 got 100',
      sanitized_traceback: 'Traceback (most recent call last): ...',
      duration: 0.05,
    },
  ],
  logs: [
    {
      timestamp: '2026-12-04T12:01:00Z',
      level: 'INFO',
      stage: 'sandbox',
      message: 'Container started',
    },
  ],
  stdout: '1 passed, 1 failed',
  stderr: null,
  output_truncated: false,
  timed_out: false,
};

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/analysis/40/executions']}>
      <Routes>
        <Route path="/analysis/:analysisId/executions" element={<TestExecutionPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('TestExecutionPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('requires explicit approval + review acknowledgement, enforces Docker not-ready state, and renders logs/results', async () => {
    vi.spyOn(testExecutionService, 'getReadiness').mockResolvedValue(notReadyHealth);
    vi.spyOn(testCodeGenerationService, 'getGeneratedTestCode').mockResolvedValue({
      analysis_id: 40,
      agent_name: 'test_code_generation',
      agent_version: '1.0',
      execution_status: 'success',
      confidence_score: 80,
      generation_mode: 'deterministic_fallback',
      summary: {
        total_artifacts: 1,
        valid_count: 1,
        template_count: 0,
        rejected_unsafe_count: 0,
        human_review_required_count: 1,
      },
      total_artifacts: 1,
      filtered_artifacts: 1,
      artifacts: [sampleArtifact],
    });
    vi.spyOn(testPrioritizationService, 'listRegressionPlans').mockResolvedValue({
      analysis_id: 40,
      total: 0,
      items: [],
    });
    vi.spyOn(testExecutionService, 'listForAnalysis').mockResolvedValue({
      analysis_id: 40,
      total: 1,
      items: [completedExecution],
    });
    vi.spyOn(executionOrchestrationService, 'listForAnalysis').mockResolvedValue({
      analysis_id: 40,
      total: 0,
      items: [],
    });
    vi.spyOn(testExecutionService, 'getResults').mockResolvedValue(sampleResults);

    const approveSpy = vi
      .spyOn(testApprovalService, 'submitApprovalRequest')
      .mockResolvedValue(queuedExecution);

    renderPage();

    expect(
      await screen.findByRole('heading', { name: /test execution & approval \(analysis #40\)/i }),
    ).toBeInTheDocument();

    // Validation requires explicit approval + review acknowledgement
    fireEvent.click(screen.getByRole('button', { name: 'Approve & Queue Execution' }));
    expect(
      await screen.findByText(/select at least one generated test code artifact/i),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole('checkbox', { name: /test_pricing\.py/i }));
    fireEvent.click(
      screen.getByRole('checkbox', { name: /i explicitly approve executing/i }),
    );
    fireEvent.click(
      screen.getByRole('checkbox', { name: /i acknowledge that human review/i }),
    );
    fireEvent.click(screen.getByRole('button', { name: 'Approve & Queue Execution' }));

    const dialog = screen.getByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Confirm Approval & Queue' }));

    await waitFor(() => {
      expect(approveSpy).toHaveBeenCalledWith(40, {
        generated_code_ids: ['CODE-1'],
        explicit_approval: true,
        approved_by: null,
        approval_notes: null,
        review_acknowledged: true,
      });
    });

    // Configuration tab shows disabled execution when Docker is Not Ready
    expect(
      await screen.findByText(/execution actions are disabled because docker sandbox readiness/i),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Run in Docker Sandbox' })).toBeDisabled();

    // Execution Readiness tab
    fireEvent.click(screen.getByRole('button', { name: 'Execution Readiness' }));
    expect(await screen.findByText('Not Ready')).toBeInTheDocument();
    expect(screen.getByText('Docker daemon is not reachable.')).toBeInTheDocument();

    // Logs tab
    fireEvent.click(screen.getByRole('button', { name: /logs \(1\)/i }));
    expect(await screen.findByText('Container started')).toBeInTheDocument();

    // Results tab
    fireEvent.click(screen.getByRole('button', { name: /results \(2\)/i }));
    expect(await screen.findByText('test_tax')).toBeInTheDocument();
    expect(screen.getByText('AssertionError: expected 110 got 100')).toBeInTheDocument();
  });

  it('allows running queued execution when Docker is ready and handles cancellation', async () => {
    vi.spyOn(testExecutionService, 'getReadiness').mockResolvedValue(readyHealth);
    vi.spyOn(testCodeGenerationService, 'getGeneratedTestCode').mockResolvedValue({
      analysis_id: 40,
      agent_name: 'test_code_generation',
      agent_version: '1.0',
      execution_status: 'success',
      confidence_score: 80,
      generation_mode: 'deterministic_fallback',
      summary: {
        total_artifacts: 1,
        valid_count: 1,
        template_count: 0,
        rejected_unsafe_count: 0,
        human_review_required_count: 1,
      },
      total_artifacts: 1,
      filtered_artifacts: 1,
      artifacts: [sampleArtifact],
    });
    vi.spyOn(testPrioritizationService, 'listRegressionPlans').mockResolvedValue({
      analysis_id: 40,
      total: 0,
      items: [],
    });
    vi.spyOn(testExecutionService, 'listForAnalysis').mockResolvedValue({
      analysis_id: 40,
      total: 1,
      items: [queuedExecution],
    });
    vi.spyOn(executionOrchestrationService, 'listForAnalysis').mockResolvedValue({
      analysis_id: 40,
      total: 0,
      items: [],
    });
    vi.spyOn(testExecutionService, 'getResults').mockRejectedValue(new Error('no results yet'));

    const runSpy = vi
      .spyOn(testExecutionService, 'runExecution')
      .mockResolvedValue({ ...queuedExecution, execution_status: 'running' });
    const cancelSpy = vi
      .spyOn(testExecutionService, 'cancelExecution')
      .mockResolvedValue({ ...queuedExecution, execution_status: 'cancelled' });

    renderPage();

    fireEvent.click(await screen.findByRole('button', { name: 'Configuration' }));
    const runBtn = await screen.findByRole('button', { name: 'Run in Docker Sandbox' });
    expect(runBtn).not.toBeDisabled();
    fireEvent.click(runBtn);

    const dialog = screen.getByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Start Execution' }));

    await waitFor(() => {
      expect(runSpy).toHaveBeenCalledWith(50);
    });

    // Monitor tab shows running execution and Cancel Execution button
    fireEvent.click(await screen.findByRole('button', { name: 'Cancel Execution' }));
    await waitFor(() => {
      expect(cancelSpy).toHaveBeenCalledWith(50, 'Cancelled by user from UI');
    });
  });
});
