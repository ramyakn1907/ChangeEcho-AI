import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { OverviewPage } from '../features/dashboard/OverviewPage';
import { analysisService } from '../services/analysis-service';
import { analyticsService } from '../services/analytics-service';
import { repositoryService } from '../services/repository-service';

describe('OverviewPage dashboard states and API integration', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('displays loading state while fetching dashboard data', () => {
    vi.spyOn(analysisService, 'getHealth').mockImplementation(() => new Promise(() => {}));
    vi.spyOn(repositoryService, 'list').mockImplementation(() => new Promise(() => {}));

    render(
      <MemoryRouter>
        <OverviewPage />
      </MemoryRouter>,
    );

    expect(screen.getAllByText('Checking...').length).toBeGreaterThan(0);
  });

  it('displays empty state when no repositories are registered', async () => {
    vi.spyOn(analysisService, 'getHealth').mockResolvedValue({
      status: 'ok',
      service: 'changeecho-ai',
      environment: 'test',
      database: 'connected',
      llm_provider: 'mock',
    });
    vi.spyOn(repositoryService, 'list').mockResolvedValue({
      items: [],
      total: 0,
      skip: 0,
      limit: 20,
    });

    render(
      <MemoryRouter>
        <OverviewPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText('No repositories registered yet')).toBeInTheDocument();
    });
    expect(screen.getByText('0')).toBeInTheDocument();
    expect(screen.getAllByText('Unavailable').length).toBeGreaterThanOrEqual(5);
  });

  it('displays error state when backend API fails', async () => {
    vi.spyOn(analysisService, 'getHealth').mockRejectedValue(new Error('Network offline'));
    vi.spyOn(repositoryService, 'list').mockRejectedValue(new Error('Network offline'));

    render(
      <MemoryRouter>
        <OverviewPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Network offline');
    });
  });

  it('displays live repository count and flaky count from verified APIs', async () => {
    vi.spyOn(analysisService, 'getHealth').mockResolvedValue({
      status: 'ok',
      service: 'changeecho-ai',
      environment: 'development',
      database: 'connected',
      llm_provider: 'mock',
    });
    vi.spyOn(repositoryService, 'list').mockResolvedValue({
      items: [
        {
          id: 1,
          name: 'demo-repo',
          source_type: 'zip',
          default_branch: 'main',
          ingestion_status: 'completed',
          created_at: '2026-12-01T00:00:00Z',
          updated_at: '2026-12-01T00:00:00Z',
        },
      ],
      total: 1,
      skip: 0,
      limit: 20,
    });
    vi.spyOn(analyticsService, 'getFlakyTests').mockResolvedValue({
      repository_id: 1,
      total: 2,
      items: [],
    });

    render(
      <MemoryRouter>
        <OverviewPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText('demo-repo')).toBeInTheDocument();
    });
    expect(screen.getByText('1')).toBeInTheDocument();
    expect(screen.getByText('2')).toBeInTheDocument();
  });
});
