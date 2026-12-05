import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiClientError, apiClient } from '../services/api-client';

describe('apiClient integration contracts', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('formats 422 Pydantic validation error arrays into readable messages', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: [
            { loc: ['body', 'name'], msg: 'Field required', type: 'missing' },
            { loc: ['body', 'url'], msg: 'Invalid URL', type: 'value_error' },
          ],
        }),
        { status: 422, headers: { 'Content-Type': 'application/json' } },
      ),
    );

    await expect(apiClient.post('/api/v1/repositories/', {})).rejects.toMatchObject({
      status: 422,
      message: 'Field required; Invalid URL',
    });
  });

  it('normalizes 413, 429, and 500 responses without leaking raw tracebacks', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({}), { status: 413 }),
    );
    await expect(apiClient.post('/api/v1/repositories/upload-zip', {})).rejects.toMatchObject({
      status: 413,
      message: 'Uploaded payload exceeds the maximum allowed size.',
    });

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({}), { status: 429 }),
    );
    await expect(apiClient.get('/api/v1/health')).rejects.toMatchObject({
      status: 429,
      message: 'Too many requests. Please wait a moment and try again.',
    });

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: 'Traceback (most recent call last): secret' }), {
        status: 500,
      }),
    );
    await expect(apiClient.get('/api/v1/health')).rejects.toMatchObject({
      status: 500,
      message: 'Server error (500): please retry or inspect backend logs.',
    });
  });

  it('handles caller AbortSignal cancellation and malformed JSON safely', async () => {
    const controller = new AbortController();
    controller.abort();

    await expect(
      apiClient.get('/api/v1/health', { signal: controller.signal }),
    ).rejects.toMatchObject({
      status: 499,
      message: 'Request cancelled.',
    });

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response('not-valid-json', { status: 200 }),
    );
    await expect(apiClient.get('/api/v1/health')).rejects.toBeInstanceOf(ApiClientError);
  });
});
