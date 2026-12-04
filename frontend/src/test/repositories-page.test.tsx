import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { RepositoriesPage } from '../features/repositories/RepositoriesPage';
import { repositoryService } from '../services/repository-service';
import type { Repository } from '../types/models';

const sampleRepositories: Repository[] = [
  {
    id: 1,
    name: 'changeecho-core',
    source_type: 'github',
    repository_url: 'https://github.com/acme/changeecho-core',
    default_branch: 'main',
    ingestion_status: 'completed',
    ingestion_metadata: {
      repo_full_name: 'acme/changeecho-core',
      language: 'TypeScript',
      total_files_discovered: 42,
      file_extensions: { '.ts': 30, '.tsx': 12 },
    },
    last_ingested_at: '2026-12-01T10:00:00Z',
    created_at: '2026-11-30T09:00:00Z',
    updated_at: '2026-12-01T10:00:00Z',
  },
  {
    id: 2,
    name: 'billing-service-zip',
    source_type: 'zip',
    repository_url: null,
    default_branch: 'main',
    ingestion_status: 'failed',
    ingestion_metadata: {
      error: 'Archive missing manifest',
    },
    last_ingested_at: null,
    created_at: '2026-12-02T08:00:00Z',
    updated_at: '2026-12-02T08:05:00Z',
  },
  {
    id: 3,
    name: 'auth-gateway',
    source_type: 'github',
    repository_url: 'https://github.com/acme/auth-gateway',
    default_branch: 'develop',
    ingestion_status: 'pending',
    ingestion_metadata: null,
    last_ingested_at: null,
    created_at: '2026-12-03T12:00:00Z',
    updated_at: '2026-12-03T12:00:00Z',
  },
];

function renderPage() {
  return render(
    <MemoryRouter>
      <RepositoriesPage />
    </MemoryRouter>,
  );
}

describe('RepositoriesPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('loads repositories, displays summary counts, and filters by search, source, and status', async () => {
    const createdRepo: Repository = {
      id: 4,
      name: 'payments-api',
      source_type: 'github',
      repository_url: 'https://github.com/acme/payments-api',
      default_branch: 'main',
      ingestion_status: 'pending',
      ingestion_metadata: null,
      last_ingested_at: null,
      created_at: '2026-12-04T10:00:00Z',
      updated_at: '2026-12-04T10:00:00Z',
    };

    vi.spyOn(repositoryService, 'list')
      .mockResolvedValueOnce({
        items: sampleRepositories,
        total: 3,
        skip: 0,
        limit: 100,
      })
      .mockResolvedValueOnce({
        items: [...sampleRepositories, createdRepo],
        total: 4,
        skip: 0,
        limit: 100,
      });

    renderPage();

    expect(await screen.findByText('changeecho-core')).toBeInTheDocument();
    expect(screen.getByText('billing-service-zip')).toBeInTheDocument();
    expect(screen.getByText('auth-gateway')).toBeInTheDocument();

    const searchInput = screen.getByLabelText('Search repositories');
    fireEvent.change(searchInput, { target: { value: 'billing' } });
    expect(screen.getByText('billing-service-zip')).toBeInTheDocument();
    expect(screen.queryByText('changeecho-core')).not.toBeInTheDocument();

    fireEvent.change(searchInput, { target: { value: '' } });
    const sourceFilter = screen.getByLabelText('Filter by source type');
    fireEvent.change(sourceFilter, { target: { value: 'github' } });
    expect(screen.getByText('changeecho-core')).toBeInTheDocument();
    expect(screen.getByText('auth-gateway')).toBeInTheDocument();
    expect(screen.queryByText('billing-service-zip')).not.toBeInTheDocument();

    const statusFilter = screen.getByLabelText('Filter by ingestion status');
    fireEvent.change(statusFilter, { target: { value: 'pending' } });
    expect(screen.getByText('auth-gateway')).toBeInTheDocument();
    expect(screen.queryByText('changeecho-core')).not.toBeInTheDocument();
  });

  it('renders empty state when no repositories exist', async () => {
    vi.spyOn(repositoryService, 'list').mockResolvedValue({
      items: [],
      total: 0,
      skip: 0,
      limit: 100,
    });

    renderPage();

    expect(await screen.findByText(/no repositories found/i)).toBeInTheDocument();
  });

  it('renders API error state when repository loading fails', async () => {
    vi.spyOn(repositoryService, 'list').mockRejectedValue(new Error('Backend unavailable'));

    renderPage();

    expect(await screen.findByText(/backend unavailable/i)).toBeInTheDocument();
  });

  it('validates and submits Add GitHub Repository dialog without duplicate submissions', async () => {
    const createdRepo: Repository = {
      id: 4,
      name: 'payments-api',
      source_type: 'github',
      repository_url: 'https://github.com/acme/payments-api',
      default_branch: 'main',
      ingestion_status: 'pending',
      ingestion_metadata: null,
      last_ingested_at: null,
      created_at: '2026-12-04T10:00:00Z',
      updated_at: '2026-12-04T10:00:00Z',
    };

    vi.spyOn(repositoryService, 'list')
      .mockResolvedValueOnce({
        items: sampleRepositories,
        total: 3,
        skip: 0,
        limit: 100,
      })
      .mockResolvedValueOnce({
        items: [...sampleRepositories, createdRepo],
        total: 4,
        skip: 0,
        limit: 100,
      });

    let resolveCreate: (value: Repository) => void = () => {};
    const createSpy = vi.spyOn(repositoryService, 'createGitHubRepository').mockImplementation(
      () =>
        new Promise<Repository>((resolve) => {
          resolveCreate = resolve;
        }),
    );

    renderPage();
    await screen.findByText('changeecho-core');

    fireEvent.click(screen.getByRole('button', { name: 'Add GitHub Repository' }));
    const dialog = screen.getByRole('dialog');

    fireEvent.click(within(dialog).getByRole('button', { name: 'Register Repository' }));
    expect(await within(dialog).findByText(/repository name is required/i)).toBeInTheDocument();

    fireEvent.change(within(dialog).getByLabelText('Repository Name'), {
      target: { value: 'payments-api' },
    });
    fireEvent.change(within(dialog).getByLabelText('GitHub Repository URL'), {
      target: { value: 'https://gitlab.com/acme/payments-api' },
    });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Register Repository' }));
    expect(await within(dialog).findByText(/valid github repository url/i)).toBeInTheDocument();

    fireEvent.change(within(dialog).getByLabelText('GitHub Repository URL'), {
      target: { value: 'https://github.com/acme/payments-api' },
    });

    const submitButton = within(dialog).getByRole('button', { name: 'Register Repository' });
    fireEvent.click(submitButton);
    fireEvent.click(submitButton);

    expect(createSpy).toHaveBeenCalledTimes(1);
    expect(createSpy).toHaveBeenCalledWith({
      name: 'payments-api',
      repository_url: 'https://github.com/acme/payments-api',
      default_branch: 'main',
    });

    resolveCreate(createdRepo);

    expect(await screen.findByText('payments-api')).toBeInTheDocument();
  });

  it('validates ZIP file extension and handles successful ZIP upload', async () => {
    vi.spyOn(repositoryService, 'list').mockResolvedValue({
      items: [],
      total: 0,
      skip: 0,
      limit: 100,
    });

    const uploadSpy = vi.spyOn(repositoryService, 'uploadZip').mockResolvedValue({
      repository_id: 10,
      name: 'uploaded-repo',
      source_type: 'zip',
      ingestion_status: 'completed',
      last_ingested_at: '2026-12-04T10:00:00Z',
      metadata: {
        project_name: 'uploaded-repo',
        detected_project_root: '.',
        total_file_count: 5,
        total_extracted_size_bytes: 1024,
        extensions: ['.py'],
        languages: ['Python'],
        present_project_files: ['pyproject.toml'],
      },
      discovered_files_count: 5,
      files: [],
    });

    renderPage();
    await screen.findByText(/no repositories found/i);

    fireEvent.click(screen.getByRole('button', { name: 'Upload ZIP' }));
    const dialog = screen.getByRole('dialog');

    const fileInput = within(dialog).getByLabelText('ZIP archive file');
    const badFile = new File(['hello'], 'notes.txt', { type: 'text/plain' });
    fireEvent.change(fileInput, { target: { files: [badFile] } });
    expect(await within(dialog).findByText(/only \.zip archive files are supported/i)).toBeInTheDocument();

    const goodFile = new File(['zip-bytes'], 'uploaded-repo.zip', { type: 'application/zip' });
    fireEvent.change(fileInput, { target: { files: [goodFile] } });

    fireEvent.click(within(dialog).getByRole('button', { name: 'Upload & Ingest' }));

    await waitFor(() => {
      expect(uploadSpy).toHaveBeenCalledTimes(1);
    });
    expect(uploadSpy.mock.calls[0][0]).toBe('uploaded-repo');
    expect(uploadSpy.mock.calls[0][1]).toBe(goodFile);
  });

  it('triggers ingestion, displays loading state, and handles deletion confirmation', async () => {
    const createdRepo: Repository = {
      id: 4,
      name: 'payments-api',
      source_type: 'github',
      repository_url: 'https://github.com/acme/payments-api',
      default_branch: 'main',
      ingestion_status: 'pending',
      ingestion_metadata: null,
      last_ingested_at: null,
      created_at: '2026-12-04T10:00:00Z',
      updated_at: '2026-12-04T10:00:00Z',
    };

    vi.spyOn(repositoryService, 'list')
      .mockResolvedValueOnce({
        items: sampleRepositories,
        total: 3,
        skip: 0,
        limit: 100,
      })
      .mockResolvedValueOnce({
        items: [...sampleRepositories, createdRepo],
        total: 4,
        skip: 0,
        limit: 100,
      });

    let resolveIngest: () => void = () => {};
    const ingestSpy = vi.spyOn(repositoryService, 'ingest').mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveIngest = () =>
            resolve({
              repository_id: 3,
              ingestion_status: 'completed',
              last_ingested_at: '2026-12-04T10:00:00Z',
              metadata: {
                repository_name: 'auth-gateway',
                owner: 'acme',
                remote_url: 'https://github.com/acme/auth-gateway',
                default_branch: 'develop',
                commit_sha: 'abc1234',
                latest_commit_message: 'Initial commit',
                latest_commit_timestamp: '2026-12-04T09:00:00Z',
                commit_author: 'dev',
                branch_count: 2,
                file_count: 12,
              },
              discovered_files_count: 12,
            });
        }),
    );

    const deleteSpy = vi.spyOn(repositoryService, 'delete').mockResolvedValue(undefined);

    renderPage();
    await screen.findByText('auth-gateway');

    const ingestButtons = screen.getAllByRole('button', { name: 'Ingest' });
    fireEvent.click(ingestButtons[0]);
    expect(ingestSpy).toHaveBeenCalledWith(3);
    expect(await screen.findByRole('button', { name: 'Ingesting...' })).toBeInTheDocument();

    resolveIngest();
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: 'Ingesting...' })).not.toBeInTheDocument();
    });

    const deleteButton = screen.getByRole('button', { name: 'Delete changeecho-core' });
    fireEvent.click(deleteButton);

    const confirmDialog = screen.getByRole('dialog');
    fireEvent.click(within(confirmDialog).getByRole('button', { name: 'Delete Repository' }));

    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledTimes(1);
    });
  });
});
