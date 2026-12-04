import React, { useMemo } from 'react';
import {
  Background,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  type Edge,
  type Node,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { AlertTriangle, Maximize2 } from 'lucide-react';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { EmptyState } from '../../components/feedback/FeedbackStates';
import type { GraphEdge, GraphNode } from '../../types/models';

export const MAX_CANVAS_NODES = 250;

export interface DependencyGraphCanvasProps {
  nodes: GraphNode[];
  edges: GraphEdge[];
  selectedNodeId: string | null;
  onSelectNode: (nodeId: string | null) => void;
  cycleNodeIds?: Set<string>;
}

const NODE_TYPE_STYLES: Record<string, { border: string; bg: string; badge: string }> = {
  file: { border: '#6366f1', bg: '#1e1b4b', badge: '#a5b4fc' },
  module: { border: '#38bdf8', bg: '#082f49', badge: '#7dd3fc' },
  class: { border: '#f59e0b', bg: '#451a03', badge: '#fcd34d' },
  function: { border: '#10b981', bg: '#022c22', badge: '#6ee7b7' },
  external: { border: '#a855f7', bg: '#3b0764', badge: '#d8b4fe' },
};

const EDGE_TYPE_COLORS: Record<string, string> = {
  imports: '#38bdf8',
  calls: '#10b981',
  inherits: '#f59e0b',
  contains: '#64748b',
  defines: '#818cf8',
};

const TIER_ORDER = ['module', 'file', 'class', 'function', 'external'];

function computeDeterministicPositions(nodes: GraphNode[]): Map<string, { x: number; y: number }> {
  const buckets = new Map<string, GraphNode[]>();
  for (const node of nodes) {
    const key = node.node_type.toLowerCase();
    const list = buckets.get(key) ?? [];
    list.push(node);
    buckets.set(key, list);
  }

  const orderedKeys = [
    ...TIER_ORDER.filter((k) => buckets.has(k)),
    ...Array.from(buckets.keys())
      .filter((k) => !TIER_ORDER.includes(k))
      .sort(),
  ];

  const positions = new Map<string, { x: number; y: number }>();
  const colWidth = 260;
  const rowHeight = 110;
  const maxPerRow = 5;

  let currentY = 40;
  for (const key of orderedKeys) {
    const group = [...(buckets.get(key) ?? [])].sort((a, b) =>
      a.name.localeCompare(b.name),
    );
    group.forEach((node, index) => {
      const col = index % maxPerRow;
      const row = Math.floor(index / maxPerRow);
      positions.set(node.node_id, {
        x: 40 + col * colWidth,
        y: currentY + row * rowHeight,
      });
    });
    const rowsUsed = Math.max(1, Math.ceil(group.length / maxPerRow));
    currentY += rowsUsed * rowHeight + 48;
  }

  return positions;
}

const InnerCanvas: React.FC<DependencyGraphCanvasProps> = ({
  nodes,
  edges,
  selectedNodeId,
  onSelectNode,
  cycleNodeIds,
}) => {
  const isCapped = nodes.length > MAX_CANVAS_NODES;
  const visibleNodes = useMemo(
    () => (isCapped ? nodes.slice(0, MAX_CANVAS_NODES) : nodes),
    [nodes, isCapped],
  );
  const visibleNodeIdSet = useMemo(
    () => new Set(visibleNodes.map((n) => n.node_id)),
    [visibleNodes],
  );

  const visibleEdges = useMemo(
    () =>
      edges.filter(
        (e) => visibleNodeIdSet.has(e.source_id) && visibleNodeIdSet.has(e.target_id),
      ),
    [edges, visibleNodeIdSet],
  );

  const connectedNodeIds = useMemo(() => {
    const set = new Set<string>();
    if (!selectedNodeId) return set;
    set.add(selectedNodeId);
    for (const edge of visibleEdges) {
      if (edge.source_id === selectedNodeId) set.add(edge.target_id);
      if (edge.target_id === selectedNodeId) set.add(edge.source_id);
    }
    return set;
  }, [selectedNodeId, visibleEdges]);

  const positions = useMemo(() => computeDeterministicPositions(visibleNodes), [visibleNodes]);

  const flowNodes = useMemo<Node[]>(
    () =>
      visibleNodes.map((node) => {
        const styleConf = NODE_TYPE_STYLES[node.node_type.toLowerCase()] ?? {
          border: '#64748b',
          bg: '#0f172a',
          badge: '#cbd5e1',
        };
        const isSelected = selectedNodeId === node.node_id;
        const isConnected = connectedNodeIds.has(node.node_id);
        const inCycle = cycleNodeIds?.has(node.node_id) ?? false;
        const dimmed = selectedNodeId !== null && !isConnected;
        const pos = positions.get(node.node_id) ?? { x: 0, y: 0 };

        return {
          id: node.node_id,
          position: pos,
          data: {
            label: (
              <div className="min-w-[160px] max-w-[210px] text-left">
                <div className="flex items-center justify-between gap-1.5">
                  <span
                    className="rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase"
                    style={{ color: styleConf.badge, backgroundColor: 'rgba(15, 23, 42, 0.7)' }}
                  >
                    {node.node_type}
                  </span>
                  {inCycle && (
                    <span className="rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] font-medium text-rose-300">
                      cycle
                    </span>
                  )}
                </div>
                <p className="mt-1 truncate text-xs font-semibold text-white" title={node.name}>
                  {node.name}
                </p>
                {node.file_path && (
                  <p
                    className="mt-0.5 truncate font-mono text-[10px] text-slate-300/80"
                    title={node.file_path}
                  >
                    {node.file_path}
                  </p>
                )}
              </div>
            ),
          },
          style: {
            backgroundColor: styleConf.bg,
            border: `2px solid ${isSelected ? '#ffffff' : inCycle ? '#f43f5e' : styleConf.border}`,
            borderRadius: '10px',
            padding: '8px 10px',
            opacity: dimmed ? 0.35 : 1,
            boxShadow: isSelected ? '0 0 0 3px rgba(99, 102, 241, 0.45)' : undefined,
          },
        };
      }),
    [visibleNodes, selectedNodeId, connectedNodeIds, cycleNodeIds, positions],
  );

  const flowEdges = useMemo<Edge[]>(
    () =>
      visibleEdges.map((edge, idx) => {
        const isConnected =
          selectedNodeId !== null &&
          (edge.source_id === selectedNodeId || edge.target_id === selectedNodeId);
        const dimmed = selectedNodeId !== null && !isConnected;
        const color = EDGE_TYPE_COLORS[edge.relationship_type.toLowerCase()] ?? '#94a3b8';

        return {
          id: `${edge.source_id}->${edge.target_id}-${edge.relationship_type}-${idx}`,
          source: edge.source_id,
          target: edge.target_id,
          label: edge.relationship_type,
          animated: isConnected,
          markerEnd: { type: MarkerType.ArrowClosed, color },
          style: {
            stroke: color,
            strokeWidth: isConnected ? 2.5 : 1.5,
            strokeDasharray: edge.resolution_status !== 'resolved' ? '5 4' : undefined,
            opacity: dimmed ? 0.2 : 0.9,
          },
          labelStyle: { fill: '#cbd5e1', fontSize: 10 },
          labelBgStyle: { fill: '#0f172a', fillOpacity: 0.85 },
        };
      }),
    [visibleEdges, selectedNodeId],
  );

  if (nodes.length === 0) {
    return (
      <Card>
        <EmptyState
          title="No graph nodes match current filters"
          description="Try clearing your search query or enabling additional node and relationship types."
        />
      </Card>
    );
  }

  return (
    <Card className="space-y-3">
      {isCapped && (
        <div
          role="status"
          className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <span>
            Showing the first {MAX_CANVAS_NODES} of {nodes.length} matching nodes on the interactive
            canvas for rendering performance. Narrow your search or node-type filters to inspect
            specific subgraphs.
          </span>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-300">
        <div className="flex flex-wrap items-center gap-3">
          {Object.entries(NODE_TYPE_STYLES).map(([type, conf]) => (
            <span key={type} className="inline-flex items-center gap-1.5 capitalize">
              <span
                className="h-2.5 w-2.5 rounded-sm border"
                style={{ backgroundColor: conf.bg, borderColor: conf.border }}
              />
              {type}
            </span>
          ))}
        </div>
        {selectedNodeId && (
          <Button variant="ghost" onClick={() => onSelectNode(null)}>
            <Maximize2 className="h-3.5 w-3.5" />
            Clear Selection
          </Button>
        )}
      </div>

      <div
        data-testid="dependency-graph-canvas"
        className="h-[480px] w-full overflow-hidden rounded-xl border border-slate-800 bg-slate-950"
      >
        <ReactFlow
          nodes={flowNodes}
          edges={flowEdges}
          fitView
          onNodeClick={(_, node) => onSelectNode(node.id)}
          onPaneClick={() => onSelectNode(null)}
          proOptions={{ hideAttribution: true }}
        >
          <Background color="#1e293b" gap={20} />
          <Controls />
          <MiniMap
            nodeColor={() => '#6366f1'}
            maskColor="rgba(2, 6, 23, 0.75)"
            style={{ backgroundColor: '#0f172a' }}
          />
        </ReactFlow>
      </div>
    </Card>
  );
};

export const DependencyGraphCanvas: React.FC<DependencyGraphCanvasProps> = (props) => (
  <ReactFlowProvider>
    <InnerCanvas {...props} />
  </ReactFlowProvider>
);
