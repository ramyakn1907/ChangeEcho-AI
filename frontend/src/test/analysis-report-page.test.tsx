import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AnalysisReportPage } from '../features/reports/AnalysisReportPage';
import { buildSafePrintableHtml, escapeHtml } from '../features/reports/reportExport';
import { reportService } from '../services/report-service';
import type { ConsolidatedAnalysisReport } from '../types/models';

const sampleReport: ConsolidatedAnalysisReport = {
  analysisId: 18,
  repository: {
    id: 4,
    name: 'orders-api',
    source_type: 'github',
    default_branch: 'main',
    ingestion_status: 'completed',
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  },
  diffAnalysis: {
    analysis_id: 18,
    repository_id: 4,
    status: 'completed',
    base_commit: 'aaa111',
    target_commit: 'bbb222',
    started_at: '2026-12-04T10:00:00Z',
    completed_at: '2026-12-04T10:02:00Z',
    statistics: {
      total_files: 3,
      added_files: 1,
      modified_files: 2,
      deleted_files: 0,
      renamed_files: 0,
      unchanged_files: 0,
      total_additions: 20,
      total_deletions: 5,
      total_symbol_changes: 4,
      languages: ['Python'],
    },
    files: [
      {
        file_path: 'app/orders.py',
        change_type: 'modified',
        added_lines: 10,
        deleted_lines: 5,
        unified_diff: '',
        changed_lines: {
          added_lines: [],
          deleted_lines: [],
          modified_line_ranges: [],
          context_ranges: [],
          total_additions: 10,
          total_deletions: 5,
        },
        symbols: [],
        warnings: [],
      },
    ],
    warnings: [],
  },
  pipelineStatus: null,
  completeAnalysis: null,
  impactAnalysis: {
    analysis_id: 18,
    total_findings: 2,
    statistics: {
      total_impacted_components: 2,
      direct_impacts: 1,
      indirect_impacts: 1,
      findings_by_severity: { high: 1, low: 1 },
      findings_by_file: {},
      findings_by_symbol_type: {},
      average_impact_score: 62.5,
      highest_impact_score: 85.0,
      maximum_dependency_depth: 2,
      resolved_relationships: 2,
      unresolved_relationships: 0,
      findings_with_incomplete_evidence: 0,
    },
    findings: [],
    warnings: [],
  },
  riskReport: null,
  riskAssessment: null,
  evidenceAssessment: null,
  testDiscoverySummary: null,
  testStrategy: null,
  generatedTestCases: null,
  executions: [],
  agentExecutions: [
    {
      id: 1,
      analysis_id: 18,
      agent_name: 'risk_assessment',
      agent_version: '1.0',
      execution_status: 'success',
      input_metadata: {},
      structured_output: {},
      confidence_score: 84,
      warnings: [],
      errors: [],
      model_used: 'mock_llm_provider',
      execution_duration: 0.45,
    },
  ],
  flakyCandidates: [],
};

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/analysis/18/report']}>
      <Routes>
        <Route path="/analysis/:analysisId/report" element={<AnalysisReportPage />} />
        <Route path="/evidence" element={<div>Evidence Explorer</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('AnalysisReportPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders consolidated report sections, unavailable metrics, agent mock disclosure, and exports safely', async () => {
    vi.spyOn(reportService, 'loadConsolidatedReport').mockResolvedValue(sampleReport);
    Object.defineProperty(URL, 'createObjectURL', {
      value: vi.fn(() => 'blob:mock-url'),
      configurable: true,
    });
    Object.defineProperty(URL, 'revokeObjectURL', {
      value: vi.fn(),
      configurable: true,
    });

    renderPage();

    expect(
      await screen.findByRole('heading', { name: 'Analysis Report #18' }),
    ).toBeInTheDocument();
    expect(screen.getByText(/orders-api · Analysis #18/)).toBeInTheDocument();
    expect(screen.getByText('app/orders.py')).toBeInTheDocument();
    expect(screen.getByText('62.5 / 85.0')).toBeInTheDocument();
    expect(screen.getByText(/mock_llm_provider \(Mock \/ Fallback\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Export JSON' }));
    expect(
      await screen.findByText(/exported analysis #18 report as json/i),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Export Printable HTML' }));
    expect(
      await screen.findByText(/exported printable html report for analysis #18/i),
    ).toBeInTheDocument();
  });

  it('escapes untrusted HTML in printable export', () => {
    expect(escapeHtml('<script>alert("xss")</script>')).toBe(
      '&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;',
    );
    const html = buildSafePrintableHtml({
      ...sampleReport,
      repository: { ...sampleReport.repository!, name: '<img onerror=alert(1)>' },
    });
    expect(html).not.toContain('<img onerror=alert(1)>');
    expect(html).toContain('&lt;img onerror=alert(1)&gt;');
  });

  it('renders error state when report loading fails', async () => {
    vi.spyOn(reportService, 'loadConsolidatedReport').mockRejectedValue(
      new Error('Analysis #18 not found'),
    );

    renderPage();

    await waitFor(() => {
      expect(screen.getByText(/analysis #18 not found/i)).toBeInTheDocument();
    });
  });
});
