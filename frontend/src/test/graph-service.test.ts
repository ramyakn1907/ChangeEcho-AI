import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '../services/api-client';
import { graphService } from '../services/graph-service';

describe('graphService', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('calls buildGraph and getGraph endpoints with optional filters and pagination', async () => {
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({});
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});

    await graphService.buildGraph(9);
    expect(postSpy).toHaveBeenCalledWith('/api/v1/analyses/9/build-graph', {});

    await graphService.getGraph(9);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/9/graph');

    await graphService.getGraph(9, {
      node_type: 'file',
      relationship_type: 'imports',
      limit: 50,
      offset: 10,
    });
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/analyses/9/graph?node_type=file&relationship_type=imports&limit=50&offset=10',
    );
  });

  it('calls statistics, cycles, node details, dependencies, and dependents endpoints', async () => {
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});

    await graphService.getStatistics(9);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/9/graph/statistics');

    await graphService.getCycles(9);
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/9/graph/cycles');

    await graphService.getNodeDetails(9, 'file:app/main.py');
    expect(getSpy).toHaveBeenCalledWith('/api/v1/analyses/9/graph/nodes/file%3Aapp/main.py');

    await graphService.getNodeDependencies(9, 'file:app/main.py', {
      transitive: true,
      depth: 2,
      relationship_types: ['imports'],
    });
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/analyses/9/graph/nodes/file%3Aapp/main.py/dependencies?transitive=true&depth=2&relationship_type=imports',
    );

    await graphService.getNodeDependents(9, 'file:app/main.py', { transitive: false });
    expect(getSpy).toHaveBeenCalledWith(
      '/api/v1/analyses/9/graph/nodes/file%3Aapp/main.py/dependents?transitive=false',
    );
  });
});
