import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DependencyGraphPage } from '../features/analysis/DependencyGraphPage';
import { ApiClientError } from '../services/api-client';
import { graphService } from '../services/graph-service';
import type { CircularDependency, GraphNode, GraphResponse } from '../types/models';

const fileNode: GraphNode = {
  node_id: 'file:app/main.py',
  node_type: 'file',
  name: 'main.py',
  qualified_name: 'app.main',
  file_path: 'app/main.py',
  language: 'Python',
  start_line: 1,
  end_line: 50,
  metadata: {},
};

const fnNode: GraphNode = {
  node_id: 'fn:app/service.py:process',
  node_type: 'function',
  name: 'process',
  qualified_name: 'app.service.process',
  file_path: 'app/service.py',
  language: 'Python',
  start_line: 10,
  end_line: 25,
  metadata: {},
};

const cycleItem: CircularDependency = {
  cycle_length: 2,
  node_ids: ['file:app/main.py', 'fn:app/service.py:process'],
  nodes: [
    { node_id: 'file:app/main.py', name: 'main.py', file_path: 'app/main.py' },
    { node_id: 'fn:app/service.py:process', name: 'process', file_path: 'app/service.py' },
  ],
};

const sampleGraph: GraphResponse = {
  analysis_id: 7,
  nodes: [fileNode, fnNode],
  edges: [
    {
      source_id: 'file:app/main.py',
      target_id: 'fn:app/service.py:process',
      relationship_type: 'calls',
      file_path: 'app/main.py',
      line_number: 18,
      confidence: 1.0,
      resolution_status: 'resolved',
      metadata: {},
    },
  ],
  total_nodes: 2,
  total_edges: 1,
  statistics: {
    total_nodes: 2,
    total_edges: 1,
    nodes_by_type: { file: 1, function: 1 },
    edges_by_relationship: { calls: 1 },
    files_analyzed: 2,
    functions: 1,
    classes: 0,
    modules: 0,
    external_dependencies: 0,
    unresolved_relationships: 0,
    circular_dependency_count: 1,
    graph_density: 0.5,
    connected_components: 1,
  },
  cycles: [cycleItem],
  warnings: [],
};

function renderGraphPage(initialEntry = '/analysis/7/dependencies') {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <Routes>
        <Route path="/analysis/:analysisId/dependencies" element={<DependencyGraphPage />} />
        <Route path="/analysis/:analysisId" element={<div>Analysis Overview</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('DependencyGraphPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('loads graph, renders statistics, nodes, filters, cycles, and node details with dependencies/dependents', async () => {
    vi.spyOn(graphService, 'getGraph').mockResolvedValue(sampleGraph);
    vi.spyOn(graphService, 'getCycles').mockResolvedValue([cycleItem]);
    vi.spyOn(graphService, 'getNodeDetails').mockResolvedValue(fileNode);
    vi.spyOn(graphService, 'getNodeDependencies').mockResolvedValue({
      analysis_id: 7,
      node_id: 'file:app/main.py',
      direction: 'dependencies',
      transitive: false,
      max_depth: 1,
      relationship_types: [],
      total: 1,
      nodes: [fnNode],
    });
    vi.spyOn(graphService, 'getNodeDependents').mockResolvedValue({
      analysis_id: 7,
      node_id: 'file:app/main.py',
      direction: 'dependents',
      transitive: false,
      max_depth: 1,
      relationship_types: [],
      total: 0,
      nodes: [],
    });

    renderGraphPage();

    expect(
      await screen.findByRole('heading', { name: /dependency graph \(analysis #7\)/i }),
    ).toBeInTheDocument();
    expect(screen.getByTestId('dependency-graph-canvas')).toBeInTheDocument();
    expect(screen.getByText('file: 1')).toBeInTheDocument();
    expect(screen.getByText('calls: 1')).toBeInTheDocument();
    expect(screen.getByText('Circular Dependencies (1)')).toBeInTheDocument();

    // Filter by node type
    fireEvent.change(screen.getByLabelText('Filter by node type'), {
      target: { value: 'function' },
    });
    expect(screen.getByText(/showing 1 of 2 nodes/i)).toBeInTheDocument();

    // Filter by relationship type
    fireEvent.change(screen.getByLabelText('Filter by relationship type'), {
      target: { value: 'calls' },
    });

    // Reset filters
    fireEvent.click(screen.getByRole('button', { name: /reset filters/i }));
    expect(screen.getByText(/showing 2 of 2 nodes/i)).toBeInTheDocument();

    // Search producing empty state
    fireEvent.change(screen.getByLabelText('Search graph nodes'), {
      target: { value: 'nonexistent-xyz' },
    });
    expect(
      await screen.findByText(/no graph nodes match current filters/i),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /reset filters/i }));

    // Select node via cycle panel button to load GraphNodeDetailsPanel
    const cycleNodeButtons = screen.getAllByRole('button', { name: 'main.py' });
    fireEvent.click(cycleNodeButtons[0]);

    expect(await screen.findByText('Direct Dependencies (1)')).toBeInTheDocument();
    expect(screen.getByText('Direct Dependents (0)')).toBeInTheDocument();
    expect(screen.getByText('app.main')).toBeInTheDocument();
  });

  it('shows Build Dependency Graph empty state on 404 and builds graph on click', async () => {
    vi.spyOn(graphService, 'getGraph').mockRejectedValue(
      new ApiClientError({
        status: 404,
        message: 'Dependency graph has not been built for this analysis yet.',
      }),
    );
    vi.spyOn(graphService, 'getCycles').mockRejectedValue(
      new ApiClientError({ status: 404, message: 'Not built' }),
    );
    const buildSpy = vi.spyOn(graphService, 'buildGraph').mockResolvedValue(sampleGraph);

    renderGraphPage();

    expect(
      await screen.findByText(/dependency graph has not been built yet/i),
    ).toBeInTheDocument();

    const buildButtons = screen.getAllByRole('button', { name: /build dependency graph/i });
    fireEvent.click(buildButtons[0]);

    await waitFor(() => {
      expect(buildSpy).toHaveBeenCalledWith(7);
    });
    expect(await screen.findByTestId('dependency-graph-canvas')).toBeInTheDocument();
  });

  it('renders API error state when graph loading fails with server error', async () => {
    vi.spyOn(graphService, 'getGraph').mockRejectedValue(new Error('Database connection error'));
    vi.spyOn(graphService, 'getCycles').mockRejectedValue(new Error('Database connection error'));

    renderGraphPage();

    expect(await screen.findByText(/database connection error/i)).toBeInTheDocument();
  });
});
