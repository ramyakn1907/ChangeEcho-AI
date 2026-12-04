import { apiClient } from './api-client';
import type { DependencyEdge, DependencyNode } from '../types/models';

export interface GraphResponse {
  analysis_id: number;
  nodes: DependencyNode[];
  edges: DependencyEdge[];
  statistics?: Record<string, unknown>;
}

export const graphService = {
  buildGraph: (analysisId: number) =>
    apiClient.post<GraphResponse>(`/api/v1/analyses/${analysisId}/build-graph`, {}),

  getGraph: (analysisId: number) =>
    apiClient.get<GraphResponse>(`/api/v1/analyses/${analysisId}/graph`),
};
