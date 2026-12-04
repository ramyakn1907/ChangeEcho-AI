import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { AlertTriangle, ArrowLeft, GitBranch, RefreshCw, RotateCcw } from 'lucide-react';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { PageHeader } from '../../components/common/PageHeader';
import {
  EmptyState,
  ErrorState,
  SkeletonLoader,
} from '../../components/feedback/FeedbackStates';
import { ToastNotification, type ToastMessage } from '../../components/feedback/ToastNotification';
import { SearchInput } from '../../components/forms/SearchInput';
import { ApiClientError } from '../../services/api-client';
import { graphService } from '../../services/graph-service';
import type { CircularDependency, GraphNode, GraphResponse } from '../../types/models';
import { DependencyGraphCanvas } from './DependencyGraphCanvas';
import { GraphCyclesPanel } from './GraphCyclesPanel';
import { GraphNodeDetailsPanel } from './GraphNodeDetailsPanel';
import { GraphStatisticsPanel } from './GraphStatisticsPanel';

export const DependencyGraphPage: React.FC = () => {
  const { analysisId } = useParams();
  const id = Number(analysisId);

  const [graph, setGraph] = useState<GraphResponse | null>(null);
  const [cycles, setCycles] = useState<CircularDependency[]>([]);
  const [notBuilt, setNotBuilt] = useState(false);
  const [loading, setLoading] = useState(true);
  const [building, setBuilding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastMessage | null>(null);

  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [nodeTypeFilter, setNodeTypeFilter] = useState('all');
  const [relationshipFilter, setRelationshipFilter] = useState('all');
  const [hiddenNodeTypes, setHiddenNodeTypes] = useState<Set<string>>(new Set());

  const loadGraph = useCallback(async () => {
    if (!Number.isFinite(id) || id <= 0) {
      setError('Invalid analysis ID');
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);
    setNotBuilt(false);
    try {
      const [graphData, cyclesResult] = await Promise.allSettled([
        graphService.getGraph(id),
        graphService.getCycles(id),
      ]);

      if (graphData.status === 'rejected') {
        const reason = graphData.reason;
        if (reason instanceof ApiClientError && reason.status === 404) {
          setNotBuilt(true);
          setGraph(null);
          setCycles([]);
          return;
        }
        throw reason;
      }

      setGraph(graphData.value);
      setCycles(
        cyclesResult.status === 'fulfilled'
          ? cyclesResult.value
          : (graphData.value.cycles ?? []),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load dependency graph.');
      setGraph(null);
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void loadGraph();
  }, [loadGraph]);

  const handleBuildGraph = async () => {
    if (!Number.isFinite(id) || id <= 0 || building) return;
    setBuilding(true);
    setError(null);
    try {
      const built = await graphService.buildGraph(id);
      setGraph(built);
      setCycles(built.cycles ?? []);
      setNotBuilt(false);
      setSelectedNodeId(null);
      setToast({
        type: 'success',
        message: `Dependency graph built (${built.total_nodes} nodes, ${built.total_edges} edges).`,
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to build dependency graph.';
      setError(msg);
      setToast({ type: 'error', message: msg });
    } finally {
      setBuilding(false);
    }
  };

  const availableNodeTypes = useMemo(() => {
    const set = new Set<string>();
    graph?.nodes.forEach((n) => set.add(n.node_type));
    return Array.from(set).sort();
  }, [graph]);

  const availableRelationshipTypes = useMemo(() => {
    const set = new Set<string>();
    graph?.edges.forEach((e) => set.add(e.relationship_type));
    return Array.from(set).sort();
  }, [graph]);

  const cycleNodeIds = useMemo(() => {
    const set = new Set<string>();
    for (const cycle of cycles) {
      cycle.node_ids.forEach((nid) => set.add(nid));
    }
    return set;
  }, [cycles]);

  const filteredNodes = useMemo(() => {
    if (!graph) return [];
    const q = searchQuery.trim().toLowerCase();
    return graph.nodes.filter((node) => {
      if (hiddenNodeTypes.has(node.node_type)) return false;
      if (nodeTypeFilter !== 'all' && node.node_type !== nodeTypeFilter) return false;
      if (q) {
        const matchesName = node.name.toLowerCase().includes(q);
        const matchesPath = node.file_path?.toLowerCase().includes(q) ?? false;
        const matchesQualified = node.qualified_name.toLowerCase().includes(q);
        if (!matchesName && !matchesPath && !matchesQualified) return false;
      }
      return true;
    });
  }, [graph, searchQuery, nodeTypeFilter, hiddenNodeTypes]);

  const filteredNodeIds = useMemo(
    () => new Set(filteredNodes.map((n) => n.node_id)),
    [filteredNodes],
  );

  const filteredEdges = useMemo(() => {
    if (!graph) return [];
    return graph.edges.filter((edge) => {
      if (relationshipFilter !== 'all' && edge.relationship_type !== relationshipFilter) {
        return false;
      }
      return filteredNodeIds.has(edge.source_id) && filteredNodeIds.has(edge.target_id);
    });
  }, [graph, relationshipFilter, filteredNodeIds]);

  const selectedFallbackNode = useMemo<GraphNode | null>(
    () => graph?.nodes.find((n) => n.node_id === selectedNodeId) ?? null,
    [graph, selectedNodeId],
  );

  const toggleCategory = (type: string) => {
    setHiddenNodeTypes((prev) => {
      const next = new Set(prev);
      if (next.has(type)) {
        next.delete(type);
      } else {
        next.add(type);
      }
      return next;
    });
  };

  const resetFilters = () => {
    setSearchQuery('');
    setNodeTypeFilter('all');
    setRelationshipFilter('all');
    setHiddenNodeTypes(new Set());
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Dependency Graph (Analysis #${analysisId ?? ''})`}
        description="Interactive module, file, class, and function dependency visualization."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {Number.isFinite(id) && id > 0 && (
              <Link
                to={`/analysis/${id}`}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                Back to Analysis #{id}
              </Link>
            )}
            <Button variant="secondary" onClick={() => void loadGraph()} disabled={loading || building}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
            <Button variant="primary" onClick={() => void handleBuildGraph()} disabled={building}>
              <GitBranch className="h-3.5 w-3.5" />
              {building
                ? 'Building Graph...'
                : graph
                  ? 'Rebuild Graph'
                  : 'Build Dependency Graph'}
            </Button>
          </div>
        }
      />

      <ToastNotification toast={toast} onDismiss={() => setToast(null)} />

      {loading ? (
        <Card>
          <SkeletonLoader lines={6} />
        </Card>
      ) : notBuilt ? (
        <Card>
          <EmptyState
            title="Dependency graph has not been built yet"
            description="Run graph construction to parse repository imports, classes, and function calls into an interactive dependency graph."
            action={
              <Button variant="primary" onClick={() => void handleBuildGraph()} disabled={building}>
                <GitBranch className="h-3.5 w-3.5" />
                {building ? 'Building Graph...' : 'Build Dependency Graph'}
              </Button>
            }
          />
        </Card>
      ) : error ? (
        <ErrorState title="Failed to load dependency graph" message={error} onRetry={loadGraph} />
      ) : graph ? (
        <>
          <GraphStatisticsPanel statistics={graph.statistics} />

          {graph.warnings.length > 0 && (
            <Card>
              <div className="space-y-2">
                {graph.warnings.map((w, idx) => (
                  <div
                    key={`${w.file_path}-${idx}`}
                    className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200"
                  >
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                    <span>
                      <strong className="font-mono">{w.file_path}:</strong> {w.message}
                    </span>
                  </div>
                ))}
              </div>
            </Card>
          )}

          <Card className="space-y-3">
            <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
              <div className="w-full lg:max-w-xs">
                <SearchInput
                  value={searchQuery}
                  onChange={setSearchQuery}
                  placeholder="Search nodes or file paths..."
                  ariaLabel="Search graph nodes"
                />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  aria-label="Filter by node type"
                  value={nodeTypeFilter}
                  onChange={(e) => setNodeTypeFilter(e.target.value)}
                  className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
                >
                  <option value="all">All Node Types</option>
                  {availableNodeTypes.map((type) => (
                    <option key={type} value={type}>
                      {type}
                    </option>
                  ))}
                </select>

                <select
                  aria-label="Filter by relationship type"
                  value={relationshipFilter}
                  onChange={(e) => setRelationshipFilter(e.target.value)}
                  className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
                >
                  <option value="all">All Relationships</option>
                  {availableRelationshipTypes.map((rel) => (
                    <option key={rel} value={rel}>
                      {rel}
                    </option>
                  ))}
                </select>

                <Button variant="ghost" onClick={resetFilters}>
                  <RotateCcw className="h-3.5 w-3.5" />
                  Reset Filters
                </Button>
              </div>
            </div>

            {availableNodeTypes.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 border-t border-slate-800 pt-2.5 text-xs">
                <span className="text-slate-400">Categories:</span>
                {availableNodeTypes.map((type) => {
                  const hidden = hiddenNodeTypes.has(type);
                  return (
                    <button
                      key={type}
                      type="button"
                      aria-pressed={!hidden}
                      onClick={() => toggleCategory(type)}
                      className={`rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors ${
                        hidden
                          ? 'border-slate-800 bg-slate-950 text-slate-500 line-through'
                          : 'border-indigo-500/40 bg-indigo-500/15 text-indigo-200'
                      }`}
                    >
                      {type}
                    </button>
                  );
                })}
                <span className="ml-auto text-slate-400">
                  Showing {filteredNodes.length} of {graph.nodes.length} nodes ·{' '}
                  {filteredEdges.length} edges
                </span>
              </div>
            )}
          </Card>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <div className="lg:col-span-8">
              <DependencyGraphCanvas
                nodes={filteredNodes}
                edges={filteredEdges}
                selectedNodeId={selectedNodeId}
                onSelectNode={setSelectedNodeId}
                cycleNodeIds={cycleNodeIds}
              />
            </div>
            <div className="lg:col-span-4">
              <GraphNodeDetailsPanel
                analysisId={id}
                selectedNodeId={selectedNodeId}
                fallbackNode={selectedFallbackNode}
                onSelectNode={setSelectedNodeId}
              />
            </div>
          </div>

          <GraphCyclesPanel cycles={cycles} onSelectNode={(nid) => setSelectedNodeId(nid)} />
        </>
      ) : null}
    </div>
  );
};
