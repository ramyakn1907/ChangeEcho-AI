import { beforeEach, describe, expect, it, vi } from 'vitest';
import { analysisService } from '../services/analysis-service';
import { apiClient } from '../services/api-client';

describe('analysisService', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('calls POST /api/v1/repositories/{id}/analyze-changes with request payload', async () => {
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({
      analysis_id: 11,
      repository_id: 2,
      status: 'completed',
      statistics: {
        total_files: 1,
        added_files: 0,
        modified_files: 1,
        deleted_files: 0,
        renamed_files: 0,
        unchanged_files: 0,
        total_additions: 3,
        total_deletions: 1,
        total_symbol_changes: 1,
        languages: ['Python'],
      },
      files: [],
      warnings: [],
    });

    const result = await analysisService.analyzeChanges(2, {
      base_commit: 'abc123',
      target_commit: 'HEAD',
      include_unchanged: false,
    });

    expect(postSpy).toHaveBeenCalledWith('/api/v1/repositories/2/analyze-changes', {
      base_commit: 'abc123',
      target_commit: 'HEAD',
      include_unchanged: false,
    });
    expect(result.analysis_id).toBe(11);
  });

  it('calls GET endpoints for changes, diff, statistics, status, and complete', async () => {
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});

    await analysisService.getChanges(11);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/11/changes');

    await analysisService.getDiff(11);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/11/diff');

    await analysisService.getStatistics(11);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/11/statistics');

    await analysisService.getStatus(11);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/11/status');

    await analysisService.getComplete(11, 50, 10);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/11/complete?limit=50&offset=10');
  });

  it('lists analyses via GET /api/v1/analyses with repository and status filters', async () => {
    const getSpy = vi
      .spyOn(apiClient, 'get')
      .mockResolvedValue({ total: 0, skip: 0, limit: 5, items: [] });
    await analysisService.listAnalyses({ repositoryId: 3, status: 'running', limit: 5 });
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/analyses?skip=0&limit=5&repository_id=3&status=running',
      { signal: undefined },
    );
  });
});
