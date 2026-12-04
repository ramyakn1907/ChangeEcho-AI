import { apiClient } from './api-client';
import type {
  CircularDependency,
  GraphNode,
  GraphResponse,
  GraphStatistics,
  GraphTraversalResponse,
} from '../types/models';

export interface GetGraphParams {
  node_type?: string;
  relationship_type?: string;
  limit?: number;
  offset?: number;
}

export interface NodeTraversalParams {
  transitive?: boolean;
  depth?: number;
  relationship_types?: string[];
}

function encodeNodeId(nodeId: string): string {
  return nodeId
    .split('/')
    .map((segment) => encodeURIComponent(segment))
    .join('/');
}

function buildTraversalQuery(params?: NodeTraversalParams): string {
  if (!params) return '';
  const search = new URLSearchParams();
  if (params.transitive !== undefined) {
    search.set('transitive', String(params.transitive));
  }
  if (params.depth !== undefined) {
    search.set('depth', String(params.depth));
  }
  if (params.relationship_types) {
    for (const rel of params.relationship_types) {
      search.append('relationship_type', rel);
    }
  }
  const qs = search.toString();
  return qs ? `?${qs}` : '';
}

export const graphService = {
  buildGraph: (analysisId: number) =>
    apiClient.post<GraphResponse>(`/api/v1/analyses/${analysisId}/build-graph`, {}),

  getGraph: (analysisId: number, params?: GetGraphParams) => {
    const search = new URLSearchParams();
    if (params?.node_type) search.set('node_type', params.node_type);
    if (params?.relationship_type) search.set('relationship_type', params.relationship_type);
    if (params?.limit !== undefined) search.set('limit', String(params.limit));
    if (params?.offset !== undefined) search.set('offset', String(params.offset));
    const qs = search.toString();
    return apiClient.get<GraphResponse>(
      `/api/v1/analyses/${analysisId}/graph${qs ? `?${qs}` : ''}`,
    );
  },

  getStatistics: (analysisId: number) =>
    apiClient.get<GraphStatistics>(`/api/v1/analyses/${analysisId}/graph/statistics`),

  getCycles: (analysisId: number) =>
    apiClient.get<CircularDependency[]>(`/api/v1/analyses/${analysisId}/graph/cycles`),

  getNodeDetails: (analysisId: number, nodeId: string) =>
    apiClient.get<GraphNode>(
      `/api/v1/analyses/${analysisId}/graph/nodes/${encodeNodeId(nodeId)}`,
    ),

  getNodeDependencies: (analysisId: number, nodeId: string, params?: NodeTraversalParams) =>
    apiClient.get<GraphTraversalResponse>(
      `/api/v1/analyses/${analysisId}/graph/nodes/${encodeNodeId(nodeId)}/dependencies${buildTraversalQuery(params)}`,
    ),

  getNodeDependents: (analysisId: number, nodeId: string, params?: NodeTraversalParams) =>
    apiClient.get<GraphTraversalResponse>(
      `/api/v1/analyses/${analysisId}/graph/nodes/${encodeNodeId(nodeId)}/dependents${buildTraversalQuery(params)}`,
    ),
};
