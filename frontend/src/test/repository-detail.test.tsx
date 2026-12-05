import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { RepositoryDetailPage } from '../features/repositories/RepositoryDetailPage';
import { analysisService } from '../services/analysis-service';
import { repositoryService } from '../services/repository-service';
import type { Repository } from '../types/models';

const githubRepository: Repository = {
  id: 1,
  name: 'changeecho-core',
  source_type: 'github',
  repository_url: 'https://github.com/acme/changeecho-core',
  default_branch: 'main',
  ingestion_status: 'completed',
  ingestion_metadata: {
    repo_full_name: 'acme/changeecho-core',
    default_branch: 'main',
    language: 'Python',
    total_files_discovered: 3,
    file_extensions: { '.py': 2, '.md': 1 },
  },
  last_ingested_at: '2026-12-01T10:00:00Z',
  created_at: '2026-11-30T09:00:00Z',
  updated_at: '2026-12-01T10:00:00Z',
};

function renderDetail(id = '1') {
  return render(
    <MemoryRouter initialEntries={[`/repositories/${id}`]}>
      <Routes>
        <Route path="/repositories/:repositoryId" element={<RepositoryDetailPage />} />
        <Route path="/repositories" element={<div>Repositories List</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('RepositoryDetailPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('loads repository details, displays Overview metadata, filters Files tab, and lists real Analysis History', async () => {
    vi.spyOn(repositoryService, 'getById').mockResolvedValue(githubRepository);
    vi.spyOn(repositoryService, 'getMetadata').mockResolvedValue({
      repository_name: 'changeecho-core',
      owner: 'acme',
      remote_url: 'https://github.com/acme/changeecho-core',
      default_branch: 'main',
      commit_sha: 'def567890123',
      latest_commit_message: 'Add analyzer service',
      latest_commit_timestamp: '2026-12-01T10:00:00Z',
      commit_author: 'alice',
      branch_count: 3,
      file_count: 3,
    });
    vi.spyOn(repositoryService, 'getFiles').mockResolvedValue({
      repository_id: 1,
      total: 3,
      files: [
        { relative_path: 'app/main.py', extension: '.py', language: 'Python', size_bytes: 1200 },
        {
          relative_path: 'app/services/analyzer.py',
          extension: '.py',
          language: 'Python',
          size_bytes: 2400,
        },
        { relative_path: 'README.md', extension: '.md', language: 'Markdown', size_bytes: 500 },
      ],
    });

    renderDetail('1');

    expect(await screen.findByRole('heading', { name: 'changeecho-core' })).toBeInTheDocument();
    expect(screen.getByText(/Add analyzer service/)).toBeInTheDocument();
    expect(screen.getByText(/alice/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /files/i }));
    expect(await screen.findByText('app/main.py')).toBeInTheDocument();
    expect(screen.getByText('README.md')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Search file paths'), {
      target: { value: 'analyzer' },
    });
    expect(screen.getByText('app/services/analyzer.py')).toBeInTheDocument();
    expect(screen.queryByText('README.md')).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Search file paths'), {
      target: { value: '' },
    });
    fireEvent.change(screen.getByLabelText('Filter by extension'), {
      target: { value: '.md' },
    });
    expect(screen.getByText('README.md')).toBeInTheDocument();
    expect(screen.queryByText('app/main.py')).not.toBeInTheDocument();

    const listSpy = vi.spyOn(analysisService, 'listAnalyses').mockResolvedValue({
      total: 1,
      skip: 0,
      limit: 50,
      items: [
        {
          analysis_id: 42,
          repository_id: 1,
          repository_name: 'changeecho-core',
          status: 'completed',
          base_commit: 'a'.repeat(40),
          target_commit: 'b'.repeat(40),
          current_stage: null,
          progress_percentage: 28.57,
          changed_file_count: 3,
          started_at: '2026-12-01T10:00:00Z',
          completed_at: '2026-12-01T10:00:05Z',
          created_at: '2026-12-01T10:00:00Z',
        },
      ],
    });
    fireEvent.click(screen.getByRole('button', { name: /analysis history/i }));
    const link = await screen.findByRole('link', { name: /Analysis #42/ });
    expect(link).toHaveAttribute('href', '/analysis/42');
    expect(screen.getByText(/3 changed files/)).toBeInTheDocument();
    expect(listSpy).toHaveBeenCalledWith(expect.objectContaining({ repositoryId: 1 }));
  });

  it('renders error state when repository cannot be loaded', async () => {
    vi.spyOn(repositoryService, 'getById').mockRejectedValue(new Error('Repository not found'));

    renderDetail('999');

    await waitFor(() => {
      expect(screen.getByText(/repository not found/i)).toBeInTheDocument();
    });
  });
});
