import React, { useCallback, useEffect, useState } from 'react';
import { ArrowDownLeft, ArrowUpRight, Maximize2, Network } from 'lucide-react';
import { Badge } from '../../components/common/Badge';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { EmptyState, ErrorState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import { graphService } from '../../services/graph-service';
import type { GraphNode } from '../../types/models';

export interface GraphNodeDetailsPanelProps {
  analysisId: number;
  selectedNodeId: string | null;
  fallbackNode?: GraphNode | null;
  onSelectNode: (nodeId: string | null) => void;
}

export const GraphNodeDetailsPanel: React.FC<GraphNodeDetailsPanelProps> = ({
  analysisId,
  selectedNodeId,
  fallbackNode = null,
  onSelectNode,
}) => {
  const [node, setNode] = useState<GraphNode | null>(fallbackNode);
  const [directDeps, setDirectDeps] = useState<GraphNode[]>([]);
  const [directDependents, setDirectDependents] = useState<GraphNode[]>([]);
  const [transitiveDeps, setTransitiveDeps] = useState<GraphNode[] | null>(null);
  const [transitiveDependents, setTransitiveDependents] = useState<GraphNode[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadingTransitive, setLoadingTransitive] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadNode = useCallback(async () => {
    if (!selectedNodeId) return;
    setLoading(true);
    setError(null);
    setTransitiveDeps(null);
    setTransitiveDependents(null);
    try {
      const [details, depsRes, dependentsRes] = await Promise.all([
        graphService.getNodeDetails(analysisId, selectedNodeId),
        graphService.getNodeDependencies(analysisId, selectedNodeId, { transitive: false }),
        graphService.getNodeDependents(analysisId, selectedNodeId, { transitive: false }),
      ]);
      setNode(details);
      setDirectDeps(depsRes.nodes);
      setDirectDependents(dependentsRes.nodes);
    } catch (err) {
      setNode(fallbackNode);
      setError(err instanceof Error ? err.message : 'Unable to load node details.');
    } finally {
      setLoading(false);
    }
  }, [analysisId, selectedNodeId, fallbackNode]);

  useEffect(() => {
    if (selectedNodeId) {
      void loadNode();
    } else {
      setNode(null);
      setDirectDeps([]);
      setDirectDependents([]);
      setTransitiveDeps(null);
      setTransitiveDependents(null);
      setError(null);
    }
  }, [selectedNodeId, loadNode]);

  const handleLoadTransitive = async (direction: 'dependencies' | 'dependents') => {
    if (!selectedNodeId || loadingTransitive) return;
    setLoadingTransitive(true);
    try {
      if (direction === 'dependencies') {
        const res = await graphService.getNodeDependencies(analysisId, selectedNodeId, {
          transitive: true,
          depth: 3,
        });
        setTransitiveDeps(res.nodes);
      } else {
        const res = await graphService.getNodeDependents(analysisId, selectedNodeId, {
          transitive: true,
          depth: 3,
        });
        setTransitiveDependents(res.nodes);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load transitive relationships.');
    } finally {
      setLoadingTransitive(false);
    }
  };

  if (!selectedNodeId) {
    return (
      <Card>
        <EmptyState
          title="No node selected"
          description="Click any node in the dependency graph to inspect its metadata, direct dependencies, and dependents."
        />
      </Card>
    );
  }

  return (
    <Card className="space-y-4">
      <div className="flex items-start justify-between gap-3 border-b border-slate-800 pb-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <Network className="h-4 w-4 shrink-0 text-indigo-300" />
            <h3 className="truncate text-sm font-semibold text-white">
              {node?.name ?? selectedNodeId}
            </h3>
          </div>
          <p className="mt-0.5 truncate font-mono text-xs text-slate-400">{selectedNodeId}</p>
        </div>
        <Button variant="ghost" onClick={() => onSelectNode(null)}>
          <Maximize2 className="h-3.5 w-3.5" />
          Full Graph
        </Button>
      </div>

      {loading ? (
        <SkeletonLoader lines={5} />
      ) : (
        <>
          {error && <ErrorState message={error} onRetry={() => void loadNode()} />}

          {node && (
            <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
              <div>
                <dt className="uppercase text-slate-400">Node Type</dt>
                <dd className="mt-1">
                  <Badge label={node.node_type} variant="info" />
                </dd>
              </div>
              <div>
                <dt className="uppercase text-slate-400">Qualified Name</dt>
                <dd className="mt-1 break-all font-mono text-slate-200">{node.qualified_name}</dd>
              </div>
              <div>
                <dt className="uppercase text-slate-400">File Path</dt>
                <dd className="mt-1 break-all font-mono text-slate-200">
                  {node.file_path ?? '—'}
                </dd>
              </div>
              <div>
                <dt className="uppercase text-slate-400">Lines</dt>
                <dd className="mt-1 font-mono text-slate-200">
                  {node.start_line != null
                    ? `${node.start_line}${node.end_line != null ? `–${node.end_line}` : ''}`
                    : '—'}
                </dd>
              </div>
            </dl>
          )}

          <div className="space-y-2 border-t border-slate-800 pt-3">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-200">
                <ArrowUpRight className="h-3.5 w-3.5 text-sky-400" />
                Direct Dependencies ({directDeps.length})
              </span>
              <Button
                variant="ghost"
                disabled={loadingTransitive}
                onClick={() => void handleLoadTransitive('dependencies')}
              >
                Inspect Transitive
              </Button>
            </div>
            {directDeps.length === 0 ? (
              <p className="text-xs text-slate-500">No direct outgoing dependencies.</p>
            ) : (
              <ul className="space-y-1">
                {directDeps.map((dep) => (
                  <li key={dep.node_id}>
                    <button
                      type="button"
                      onClick={() => onSelectNode(dep.node_id)}
                      className="w-full rounded-md border border-slate-800 bg-slate-950/60 px-2.5 py-1.5 text-left text-xs text-slate-200 hover:border-indigo-500/40 hover:bg-slate-900"
                    >
                      <span className="font-medium text-white">{dep.name}</span>{' '}
                      <span className="font-mono text-[11px] text-slate-400">({dep.node_type})</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}

            {transitiveDeps && (
              <div className="mt-2 rounded-lg border border-slate-800 bg-slate-950/40 p-2.5">
                <p className="text-[11px] font-medium uppercase text-slate-400">
                  Transitive Dependencies ({transitiveDeps.length})
                </p>
                {transitiveDeps.length === 0 ? (
                  <p className="mt-1 text-xs text-slate-500">None found.</p>
                ) : (
                  <ul className="mt-1.5 space-y-1">
                    {transitiveDeps.map((dep) => (
                      <li key={dep.node_id} className="font-mono text-[11px] text-slate-300">
                        {dep.name} {dep.depth != null ? `(depth ${dep.depth})` : ''}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>

          <div className="space-y-2 border-t border-slate-800 pt-3">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-200">
                <ArrowDownLeft className="h-3.5 w-3.5 text-emerald-400" />
                Direct Dependents ({directDependents.length})
              </span>
              <Button
                variant="ghost"
                disabled={loadingTransitive}
                onClick={() => void handleLoadTransitive('dependents')}
              >
                Inspect Transitive
              </Button>
            </div>
            {directDependents.length === 0 ? (
              <p className="text-xs text-slate-500">No direct incoming dependents.</p>
            ) : (
              <ul className="space-y-1">
                {directDependents.map((dep) => (
                  <li key={dep.node_id}>
                    <button
                      type="button"
                      onClick={() => onSelectNode(dep.node_id)}
                      className="w-full rounded-md border border-slate-800 bg-slate-950/60 px-2.5 py-1.5 text-left text-xs text-slate-200 hover:border-indigo-500/40 hover:bg-slate-900"
                    >
                      <span className="font-medium text-white">{dep.name}</span>{' '}
                      <span className="font-mono text-[11px] text-slate-400">({dep.node_type})</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}

            {transitiveDependents && (
              <div className="mt-2 rounded-lg border border-slate-800 bg-slate-950/40 p-2.5">
                <p className="text-[11px] font-medium uppercase text-slate-400">
                  Transitive Dependents ({transitiveDependents.length})
                </p>
                {transitiveDependents.length === 0 ? (
                  <p className="mt-1 text-xs text-slate-500">None found.</p>
                ) : (
                  <ul className="mt-1.5 space-y-1">
                    {transitiveDependents.map((dep) => (
                      <li key={dep.node_id} className="font-mono text-[11px] text-slate-300">
                        {dep.name} {dep.depth != null ? `(depth ${dep.depth})` : ''}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>
        </>
      )}
    </Card>
  );
};
