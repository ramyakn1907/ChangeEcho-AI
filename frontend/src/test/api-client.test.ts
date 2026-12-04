import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiClientError, apiClient, getApiBaseUrl, normalizeApiError } from '../services/api-client';

describe('api-client', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
  });

  it('uses default base URL http://127.0.0.1:8000 when VITE_API_BASE_URL is unset', () => {
    vi.stubEnv('VITE_API_BASE_URL', '');
    expect(getApiBaseUrl()).toBe('http://127.0.0.1:8000');
  });

  it('uses configured VITE_API_BASE_URL without trailing slash', () => {
    vi.stubEnv('VITE_API_BASE_URL', 'http://localhost:9000/');
    expect(getApiBaseUrl()).toBe('http://localhost:9000');
  });

  it('normalizes HTTP, timeout, and network errors into ApiClientError', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: 'Analysis not found' }), {
        status: 404,
        headers: { 'Content-Type': 'application/json' },
      }),
    );

    await expect(apiClient.get('/api/v1/analyses/999')).rejects.toMatchObject({
      status: 404,
      message: 'Analysis not found',
    });

    const timeoutErr = normalizeApiError(new DOMException('Aborted', 'AbortError'));
    expect(timeoutErr).toBeInstanceOf(ApiClientError);
    expect(timeoutErr.status).toBe(408);
    expect(timeoutErr.isTimeout).toBe(true);

    const netErr = normalizeApiError(new TypeError('Failed to fetch'));
    expect(netErr.status).toBe(0);
    expect(netErr.isNetworkError).toBe(true);
  });
});
