import { apiClient } from './api-client';
import type { Repository, RepositoryListResponse } from '../types/models';

export const repositoryService = {
  list: (skip = 0, limit = 100) =>
    apiClient.get<RepositoryListResponse>(`/api/v1/repositories/?skip=${skip}&limit=${limit}`),

  getById: (repositoryId: number) =>
    apiClient.get<Repository>(`/api/v1/repositories/${repositoryId}`),

  create: (payload: {
    name: string;
    source_type: 'github' | 'zip';
    repository_url?: string;
    default_branch?: string;
  }) => apiClient.post<Repository>('/api/v1/repositories/', payload),

  uploadZip: (name: string, file: File) => {
    const form = new FormData();
    form.append('name', name);
    form.append('file', file);
    return apiClient.upload<Repository>('/api/v1/repositories/upload-zip', form);
  },

  delete: (repositoryId: number) =>
    apiClient.delete<void>(`/api/v1/repositories/${repositoryId}`),
};
