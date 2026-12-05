import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AnalyzeChangesDialog } from '../features/analysis/AnalyzeChangesDialog';
import type { Repository } from '../types/models';

const githubRepo: Repository = {
  id: 7,
  name: 'shallow-repo',
  source_type: 'github',
  repository_url: 'https://github.com/octocat/shallow-repo',
  default_branch: 'main',
  ingestion_status: 'completed',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

function mockBackendError(status: number, detail: string) {
  const fetchMock = vi.fn().mockResolvedValue(
    new Response(JSON.stringify({ detail }), {
      status,
      headers: { 'Content-Type': 'application/json' },
    }),
  );
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

describe('AnalyzeChangesDialog error reporting', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it.each([
    [422, "The base commit '0000000000000000000000000000000000000000' does not exist in the repository's Git history. Verify the commit SHA or ref name."],
    [502, "Unable to fetch the Git history needed to resolve the base commit 'abc~1' from GitHub: GitHub authentication failed."],
  ])('shows the backend reason for a %i comparison failure and does not report success', async (status, detail) => {
    const fetchMock = mockBackendError(status, detail);
    const onSuccess = vi.fn();
    const user = userEvent.setup();

    render(
      <AnalyzeChangesDialog open repository={githubRepo} onClose={vi.fn()} onSuccess={onSuccess} />,
    );

    await user.type(screen.getByLabelText(/Base Commit/i), '0000000000000000000000000000000000000000');
    await user.click(screen.getByRole('button', { name: /Start Analysis/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(detail);
    expect(onSuccess).not.toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toContain('/api/v1/repositories/7/analyze-changes');
    expect(JSON.parse(String(init.body))).toMatchObject({
      base_commit: '0000000000000000000000000000000000000000',
      target_commit: 'HEAD',
    });
  });
});
