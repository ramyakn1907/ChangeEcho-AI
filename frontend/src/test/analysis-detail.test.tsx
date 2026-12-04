import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AnalysisDetailPage } from '../features/analysis/AnalysisDetailPage';
import { RepositoryDetailPage } from '../features/repositories/RepositoryDetailPage';
import { analysisService } from '../services/analysis-service';
import { repositoryService } from '../services/repository-service';
import type { DiffAnalysisResponse, PipelineStatusResponse, Repository } from '../types/models';

const sampleRepo: Repository = {
  id: 5,
  name: 'checkout-service',
  source_type: 'github',
  repository_url: 'https://github.com/acme/checkout-service',
  default_branch: 'main',
  ingestion_status: 'completed',
  ingestion_metadata: null,
  last_ingested_at: '2026-12-01T10:00:00Z',
  created_at: '2026-11-30T09:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
};

const sampleAnalysis: DiffAnalysisResponse = {
  analysis_id: 42,
  repository_id: 5,
  status: 'completed',
  base_commit: 'abc111',
  target_commit: 'def222',
  started_at: '2026-12-04T10:00:00Z',
  completed_at: '2026-12-04T10:01:00Z',
  statistics: {
    total_files: 2,
    added_files: 1,
    modified_files: 1,
    deleted_files: 0,
    renamed_files: 0,
    unchanged_files: 0,
    total_additions: 14,
    total_deletions: 3,
    total_symbol_changes: 2,
    languages: ['Python'],
  },
  files: [
    {
      file_path: 'app/pricing.py',
      previous_file_path: null,
      change_type: 'modified',
      language: 'Python',
      added_lines: 4,
      deleted_lines: 3,
      unified_diff: [
        '--- a/app/pricing.py',
        '+++ b/app/pricing.py',
        '@@ -10,3 +10,4 @@ def calculate_total(price):',
        '-    return price',
        '+    return price * 1.1',
      ].join('\n'),
      changed_lines: {
        added_lines: [11],
        deleted_lines: [11],
        modified_line_ranges: [],
        context_ranges: [],
        total_additions: 4,
        total_deletions: 3,
      },
      symbols: [
        {
          id: 1,
          symbol_name: 'calculate_total',
          qualified_name: 'app.pricing.calculate_total',
          symbol_type: 'function',
          symbol_change_type: 'modified',
          old_start_line: 10,
          old_end_line: 12,
          start_line: 10,
          end_line: 13,
          signature_changed: true,
          old_signature: 'def calculate_total(price)',
          new_signature: 'def calculate_total(price, tax=0.1)',
        },
      ],
      warnings: [],
    },
    {
      file_path: 'app/discounts.py',
      previous_file_path: null,
      change_type: 'added',
      language: 'Python',
      added_lines: 10,
      deleted_lines: 0,
      unified_diff: '@@ -0,0 +1,2 @@\n+def apply_discount(amount):\n+    return amount',
      changed_lines: {
        added_lines: [1, 2],
        deleted_lines: [],
        modified_line_ranges: [],
        context_ranges: [],
        total_additions: 10,
        total_deletions: 0,
      },
      symbols: [
        {
          id: 2,
          symbol_name: 'apply_discount',
          qualified_name: 'app.discounts.apply_discount',
          symbol_type: 'function',
          symbol_change_type: 'added',
          start_line: 1,
          end_line: 2,
          signature_changed: false,
        },
      ],
      warnings: [],
    },
  ],
  warnings: [],
};

const sampleStatus: PipelineStatusResponse = {
  analysis_id: 42,
  repository_id: 5,
  status: 'completed',
  current_stage: 'diff_analysis',
  progress_percentage: 100,
  retry_count: 0,
  completed_stages: ['diff_analysis'],
  pending_stages: [],
  failed_stages: [],
  skipped_stages: [],
  stages: [],
  warnings: [],
  started_at: '2026-12-04T10:00:00Z',
  completed_at: '2026-12-04T10:01:00Z',
};

function renderWithRoutes(initialRoute: string) {
  return render(
    <MemoryRouter initialEntries={[initialRoute]}>
      <Routes>
        <Route path="/repositories/:repositoryId" element={<RepositoryDetailPage />} />
        <Route path="/analysis/:analysisId" element={<AnalysisDetailPage section="overview" />} />
        <Route path="/analysis/:analysisId/files" element={<AnalysisDetailPage section="files" />} />
        <Route path="/analysis/:analysisId/diff" element={<AnalysisDetailPage section="diff" />} />
        <Route
          path="/analysis/:analysisId/symbols"
          element={<AnalysisDetailPage section="symbols" />}
        />
      </Routes>
    </MemoryRouter>,
  );
}

describe('Analysis & Change Detection UI', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('opens confirmation dialog, submits analysis, and navigates to analysis detail', async () => {
    vi.spyOn(repositoryService, 'getById').mockResolvedValue(sampleRepo);
    vi.spyOn(repositoryService, 'getMetadata').mockResolvedValue({
      repository_name: 'checkout-service',
      owner: 'acme',
      remote_url: 'https://github.com/acme/checkout-service',
      default_branch: 'main',
      commit_sha: 'def222',
      latest_commit_message: 'Update pricing',
      latest_commit_timestamp: '2026-12-01T10:00:00Z',
      commit_author: 'alice',
      branch_count: 1,
      file_count: 10,
    });
    vi.spyOn(repositoryService, 'getFiles').mockResolvedValue({
      repository_id: 5,
      total: 0,
      files: [],
    });

    const analyzeSpy = vi.spyOn(analysisService, 'analyzeChanges').mockResolvedValue(sampleAnalysis);
    vi.spyOn(analysisService, 'getChanges').mockResolvedValue(sampleAnalysis);
    vi.spyOn(analysisService, 'getStatus').mockResolvedValue(sampleStatus);

    renderWithRoutes('/repositories/5');

    expect(await screen.findByRole('heading', { name: 'checkout-service' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Analyze Changes' }));
    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByText('checkout-service')).toBeInTheDocument();

    fireEvent.change(within(dialog).getByLabelText('Base Commit (optional)'), {
      target: { value: 'abc111' },
    });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Start Analysis' }));

    await waitFor(() => {
      expect(analyzeSpy).toHaveBeenCalledWith(5, {
        base_commit: 'abc111',
        target_commit: 'HEAD',
        include_unchanged: false,
      });
    });

    expect(await screen.findByRole('heading', { name: 'Analysis #42' })).toBeInTheDocument();
  });

  it('displays API error inside confirmation dialog when analysis creation fails', async () => {
    vi.spyOn(repositoryService, 'getById').mockResolvedValue(sampleRepo);
    vi.spyOn(repositoryService, 'getMetadata').mockRejectedValue(new Error('not ingested'));
    vi.spyOn(repositoryService, 'getFiles').mockRejectedValue(new Error('not ingested'));
    vi.spyOn(analysisService, 'analyzeChanges').mockRejectedValue(
      new Error('Shallow clone history unavailable'),
    );

    renderWithRoutes('/repositories/5');
    await screen.findByRole('heading', { name: 'checkout-service' });

    fireEvent.click(screen.getByRole('button', { name: 'Analyze Changes' }));
    const dialog = screen.getByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Start Analysis' }));

    expect(
      await within(dialog).findByText(/shallow clone history unavailable/i),
    ).toBeInTheDocument();
  });

  it('loads analysis detail, renders status, statistics, changed files, filters, diff viewer, and symbols', async () => {
    vi.spyOn(analysisService, 'getChanges').mockResolvedValue(sampleAnalysis);
    vi.spyOn(analysisService, 'getStatus').mockResolvedValue(sampleStatus);
    vi.spyOn(repositoryService, 'getById').mockResolvedValue(sampleRepo);

    renderWithRoutes('/analysis/42');

    expect(await screen.findByRole('heading', { name: 'Analysis #42' })).toBeInTheDocument();
    expect(screen.getByText('completed')).toBeInTheDocument();
    expect(screen.getByText('100%')).toBeInTheDocument();
    expect(screen.getByText('+14 / -3')).toBeInTheDocument();
    expect(screen.getAllByText('Python').length).toBeGreaterThan(0);

    expect(screen.getByText('app/pricing.py')).toBeInTheDocument();
    expect(screen.getByText('app/discounts.py')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Search changed files'), {
      target: { value: 'discounts' },
    });
    expect(screen.getByText('app/discounts.py')).toBeInTheDocument();
    expect(screen.queryByText('app/pricing.py')).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Search changed files'), {
      target: { value: '' },
    });
    fireEvent.change(screen.getByLabelText('Filter by change type'), {
      target: { value: 'modified' },
    });
    expect(screen.getByText('app/pricing.py')).toBeInTheDocument();
    expect(screen.queryByText('app/discounts.py')).not.toBeInTheDocument();

    fireEvent.click(screen.getByText('app/pricing.py'));
    expect(await screen.findByText(/return price \* 1\.1/)).toBeInTheDocument();
    expect(screen.getByText(/-\s+return price/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /changed symbols/i }));
    expect(await screen.findByText('calculate_total')).toBeInTheDocument();
    expect(screen.getByText('apply_discount')).toBeInTheDocument();
    expect(screen.getByText(/\+ def calculate_total\(price, tax=0\.1\)/)).toBeInTheDocument();
  });

  it('renders empty states and API error state on AnalysisDetailPage', async () => {
    vi.spyOn(analysisService, 'getChanges').mockRejectedValue(new Error('Analysis 999 not found'));
    vi.spyOn(analysisService, 'getStatus').mockRejectedValue(new Error('Analysis 999 not found'));

    renderWithRoutes('/analysis/999');

    expect(await screen.findByText(/analysis 999 not found/i)).toBeInTheDocument();
  });
});
