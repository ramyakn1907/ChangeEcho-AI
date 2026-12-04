import { apiClient } from './api-client';
import type {
  GitHubMetadata,
  Repository,
  RepositoryFilesResponse,
  RepositoryIngestionResponse,
  RepositoryListResponse,
  ZipRepositoryIngestionResponse,
} from '../types/models';

export const repositoryService = {
  list: (skip = 0, limit = 100) =>
    apiClient.get<RepositoryListResponse>(`/api/v1/repositories/?skip=${skip}&limit=${limit}`),

  getById: (repositoryId: number) =>
    apiClient.get<Repository>(`/api/v1/repositories/${repositoryId}`),

  createGitHubRepository: (payload: {
    name: string;
    repository_url: string;
    default_branch?: string;
  }) =>
    apiClient.post<Repository>('/api/v1/repositories/', {
      name: payload.name.trim(),
      source_type: 'github',
      repository_url: payload.repository_url.trim(),
      default_branch: (payload.default_branch || 'main').trim(),
    }),

  uploadZip: (
    name: string,
    file: File,
    onProgress?: (percent: number) => void,
    signal?: AbortSignal,
  ) => {
    const form = new FormData();
    form.append('name', name.trim());
    form.append('file', file);
    if (onProgress || signal) {
      return apiClient.uploadWithProgress<ZipRepositoryIngestionResponse>(
        '/api/v1/repositories/upload-zip',
        form,
        onProgress,
        signal,
      );
    }
    return apiClient.upload<ZipRepositoryIngestionResponse>('/api/v1/repositories/upload-zip', form);
  },

  ingest: (repositoryId: number) =>
    apiClient.post<RepositoryIngestionResponse>(`/api/v1/repositories/${repositoryId}/ingest`, {}),

  getMetadata: (repositoryId: number) =>
    apiClient.get<GitHubMetadata>(`/api/v1/repositories/${repositoryId}/metadata`),

  getFiles: (repositoryId: number) =>
    apiClient.get<RepositoryFilesResponse>(`/api/v1/repositories/${repositoryId}/files`),

  delete: (repositoryId: number) =>
    apiClient.delete<void>(`/api/v1/repositories/${repositoryId}`),
};
