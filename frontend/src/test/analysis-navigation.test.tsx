import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../app/router/AppRouter';
import { AnalysisRouteGuard } from '../features/analysis/AnalysisRouteGuard';
import { OverviewPage } from '../features/dashboard/OverviewPage';
import { EvidenceExplorerPage } from '../features/evidence/EvidenceExplorerPage';
import { analysisService } from '../services/analysis-service';
import { analyticsService } from '../services/analytics-service';
import { ApiClientError } from '../services/api-client';
import { evidenceService } from '../services/evidence-service';
import { repositoryService } from '../services/repository-service';
import type { AnalysisListResponse, PipelineStatusResponse } from '../types/models';

const statusFor = (id: number): PipelineStatusResponse => ({
  analysis_id: id,
  repository_id: 1,
  status: 'completed',
  current_stage: null,
  progress_percentage: 28.57,
  retry_count: 0,
  completed_stages: ['validate_readiness', 'diff_analysis'],
  pending_stages: ['dependency_graph'],
  failed_stages: [],
  skipped_stages: [],
  stages: [],
  warnings: [],
});

const list = (ids: number[]): AnalysisListResponse => ({
  total: ids.length,
  skip: 0,
  limit: 50,
  items: ids.map((id) => ({
    analysis_id: id,
    repository_id: 1,
    repository_name: 'ChangeEcho-AI',
    status: 'completed',
    base_commit: 'a'.repeat(40),
    target_commit: 'b'.repeat(40),
    current_stage: null,
    progress_percentage: 28.57,
    changed_file_count: 2,
    started_at: null,
    completed_at: null,
    created_at: '2026-12-05T10:00:00Z',
  })),
});

function renderGuard(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/analysis/:analysisId" element={<AnalysisRouteGuard />}>
          <Route path="impact" element={<div>Impact page content</div>} />
        </Route>
        <Route path="/analysis" element={<div>Selector</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('Analysis ID handling and navigation', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    // Any request that is not explicitly mocked is a bug in these tests.
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('unexpected network call'));
  });
  afterEach(() => vi.restoreAllMocks());

  it('guard renders the analysis page only after the analysis is confirmed to exist', async () => {
    const statusSpy = vi.spyOn(analysisService, 'getStatus').mockResolvedValue(statusFor(5));
    renderGuard('/analysis/5/impact');
    expect(await screen.findByText('Impact page content')).toBeInTheDocument();
    expect(statusSpy).toHaveBeenCalledTimes(1);
    expect(statusSpy.mock.calls[0][0]).toBe(5);
  });

  it('guard shows not-found state and never mounts the page for a missing analysis', async () => {
    vi.spyOn(analysisService, 'getStatus').mockRejectedValue(
      new ApiClientError({ status: 404, message: 'Analysis with id 1 was not found.' }),
    );
    renderGuard('/analysis/1/impact');
    expect(await screen.findByText('Analysis not found')).toBeInTheDocument();
    expect(screen.getByText(/Analysis with id 1 was not found/)).toBeInTheDocument();
    expect(screen.queryByText('Impact page content')).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: /choose an existing analysis/i })).toHaveAttribute(
      'href',
      '/analysis',
    );
  });

  it('guard rejects malformed IDs without making any request', async () => {
    const statusSpy = vi.spyOn(analysisService, 'getStatus');
    renderGuard('/analysis/abc/impact');
    expect(await screen.findByText('Invalid analysis ID')).toBeInTheDocument();
    expect(statusSpy).not.toHaveBeenCalled();
  });

  it('guard offers retry on transient errors', async () => {
    const statusSpy = vi
      .spyOn(analysisService, 'getStatus')
      .mockRejectedValueOnce(new ApiClientError({ status: 0, message: 'Network error', isNetworkError: true }))
      .mockResolvedValueOnce(statusFor(3));
    const user = userEvent.setup();
    renderGuard('/analysis/3/impact');
    await user.click(await screen.findByRole('button', { name: /retry/i }));
    expect(await screen.findByText('Impact page content')).toBeInTheDocument();
    expect(statusSpy).toHaveBeenCalledTimes(2);
  });

  it('sidebar never links to a hardcoded analysis ID', async () => {
    vi.spyOn(analysisService, 'listAnalyses').mockResolvedValue(list([]));
    render(
      <MemoryRouter initialEntries={['/analysis']}>
        <AppRoutes />
      </MemoryRouter>,
    );
    const nav = screen.getAllByRole('navigation', { name: 'Primary navigation' })[0];
    expect(within(nav).getByRole('link', { name: 'Dependency Graph' })).toHaveAttribute(
      'href',
      '/analysis?section=dependencies',
    );
    expect(within(nav).getByRole('link', { name: 'Impact Analysis' })).toHaveAttribute(
      'href',
      '/analysis?section=impact',
    );
    expect(await screen.findByText('No analyses yet')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Go to Repositories' })).toHaveAttribute('href', '/repositories');
  });

  it('sidebar follows the analysis in the URL and remembers it on other pages', async () => {
    vi.spyOn(analysisService, 'getStatus').mockResolvedValue(statusFor(7));
    vi.spyOn(analysisService, 'getChanges').mockReturnValue(new Promise(() => {}));
    vi.spyOn(repositoryService, 'list').mockReturnValue(new Promise(() => {}));
    vi.spyOn(analysisService, 'getHealth').mockReturnValue(new Promise(() => {}));
    vi.spyOn(analysisService, 'listAnalyses').mockReturnValue(new Promise(() => {}));
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/analysis/7']}>
        <AppRoutes />
      </MemoryRouter>,
    );
    const nav = screen.getAllByRole('navigation', { name: 'Primary navigation' })[0];
    const impact = within(nav).getByRole('link', { name: 'Impact Analysis' });
    expect(impact).toHaveAttribute('href', '/analysis/7/impact');
    expect(impact).not.toHaveAttribute('aria-current');

    await user.click(within(nav).getByRole('link', { name: 'Overview' }));
    expect(within(nav).getByRole('link', { name: 'Test Execution' })).toHaveAttribute(
      'href',
      '/analysis/7/executions',
    );
  });

  it('selector lists real analyses and links to the requested section', async () => {
    vi.spyOn(analysisService, 'listAnalyses').mockResolvedValue(list([12, 9]));
    render(
      <MemoryRouter initialEntries={['/analysis?section=impact']}>
        <AppRoutes />
      </MemoryRouter>,
    );
    expect(await screen.findByRole('link', { name: /Analysis #12/ })).toHaveAttribute(
      'href',
      '/analysis/12/impact',
    );
    expect(screen.getByRole('link', { name: /Analysis #9/ })).toHaveAttribute('href', '/analysis/9/impact');
    const nav = screen.getAllByRole('navigation', { name: 'Primary navigation' })[0];
    expect(within(nav).getByRole('link', { name: 'Impact Analysis' })).toHaveAttribute('aria-current', 'page');
    expect(within(nav).getByRole('link', { name: 'Dependency Graph' })).not.toHaveAttribute('aria-current');
  });

  it('selector shows an error with retry when listing fails', async () => {
    const spy = vi
      .spyOn(analysisService, 'listAnalyses')
      .mockRejectedValueOnce(new Error('Server error (500): please retry or inspect backend logs.'))
      .mockResolvedValueOnce(list([4]));
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/analysis']}>
        <AppRoutes />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/Server error \(500\)/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /retry/i }));
    expect(await screen.findByRole('link', { name: /Analysis #4/ })).toHaveAttribute('href', '/analysis/4');
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it('overview shows real analysis totals', async () => {
    vi.spyOn(analysisService, 'getHealth').mockResolvedValue({
      status: 'ok',
      service: 'changeecho-ai',
      environment: 'test',
      database: 'connected',
      llm_provider: 'mock',
    });
    vi.spyOn(repositoryService, 'list').mockResolvedValue({ items: [], total: 0 });
    vi.spyOn(analyticsService, 'getFlakyTests');
    const listSpy = vi
      .spyOn(analysisService, 'listAnalyses')
      .mockImplementation(async ({ status } = {}) => ({ ...list([]), total: status === 'running' ? 1 : 6 }));
    render(
      <MemoryRouter>
        <OverviewPage />
      </MemoryRouter>,
    );
    const totalCard = (await screen.findByText('Total Analyses')).closest('div')!.parentElement!;
    await waitFor(() => expect(within(totalCard).getByText('6')).toBeInTheDocument());
    const activeCard = screen.getByText('Active Analyses').closest('div')!.parentElement!;
    expect(within(activeCard).getByText('1')).toBeInTheDocument();
    expect(listSpy).toHaveBeenCalledWith(expect.objectContaining({ status: 'running' }));
  });

  it('evidence explorer does not request on keystrokes and lists analyses when none selected', async () => {
    vi.spyOn(analysisService, 'listAnalyses').mockResolvedValue(list([3]));
    const evidenceSpy = vi
      .spyOn(evidenceService, 'getAggregatedEvidence')
      .mockResolvedValue({ analysis_id: 12, total: 0, items: [] } as never);
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/evidence']}>
        <Routes>
          <Route path="/evidence" element={<EvidenceExplorerPage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('link', { name: /Analysis #3/ })).toHaveAttribute(
      'href',
      '/evidence?analysisId=3',
    );

    await user.type(screen.getByLabelText('Analysis ID:'), '12');
    expect(evidenceSpy).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: /load/i }));
    await waitFor(() => expect(evidenceSpy).toHaveBeenCalledTimes(1));
    expect(evidenceSpy).toHaveBeenCalledWith(12);
  });
});
