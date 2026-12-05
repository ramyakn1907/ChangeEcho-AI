import type { APIError } from '../types/models';

const DEFAULT_API_BASE_URL = 'http://127.0.0.1:8000';
const DEFAULT_TIMEOUT_MS = 15_000;

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL;
  if (typeof configured === 'string' && configured.trim().length > 0) {
    return configured.trim().replace(/\/$/, '');
  }
  return DEFAULT_API_BASE_URL;
}

export class ApiClientError extends Error implements APIError {
  status: number;
  detail?: unknown;
  isNetworkError?: boolean;
  isTimeout?: boolean;

  constructor(err: APIError) {
    super(err.message);
    this.name = 'ApiClientError';
    this.status = err.status;
    this.detail = err.detail;
    this.isNetworkError = err.isNetworkError;
    this.isTimeout = err.isTimeout;
  }
}

export function normalizeApiError(error: unknown, fallbackStatus = 0): ApiClientError {
  if (error instanceof ApiClientError) {
    return error;
  }
  if (error instanceof DOMException && error.name === 'AbortError') {
    return new ApiClientError({
      status: 408,
      message: 'Request timed out while communicating with ChangeEcho AI backend.',
      isTimeout: true,
    });
  }
  if (error instanceof TypeError) {
    return new ApiClientError({
      status: 0,
      message: 'Network error: unable to reach ChangeEcho AI backend.',
      isNetworkError: true,
    });
  }
  if (error instanceof Error) {
    return new ApiClientError({
      status: fallbackStatus,
      message: error.message,
    });
  }
  return new ApiClientError({
    status: fallbackStatus,
    message: 'An unexpected API error occurred.',
  });
}

export interface RequestOptions extends Omit<RequestInit, 'body'> {
  body?: unknown;
  timeoutMs?: number;
  isMultipart?: boolean;
}

function formatBackendErrorMessage(status: number, detail: unknown, fallbackMessage?: string): string {
  if (status >= 500) {
    return typeof detail === 'string' && !detail.includes('Traceback')
      ? detail
      : `Server error (${status}): please retry or inspect backend logs.`;
  }
  if (status === 413) {
    return typeof detail === 'string'
      ? detail
      : 'Uploaded payload exceeds the maximum allowed size.';
  }
  if (status === 429) {
    return 'Too many requests. Please wait a moment and try again.';
  }
  if (typeof detail === 'string' && detail.trim().length > 0) {
    return detail;
  }
  if (Array.isArray(detail)) {
    const msgs = detail
      .map((item) =>
        item && typeof item === 'object' && 'msg' in item
          ? String((item as { msg: unknown }).msg)
          : '',
      )
      .filter(Boolean);
    if (msgs.length > 0) return msgs.join('; ');
  }
  if (fallbackMessage && fallbackMessage.trim().length > 0) {
    return fallbackMessage;
  }
  return `API request failed with status ${status}`;
}

export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const baseUrl = getApiBaseUrl();
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  const url = `${baseUrl}${normalizedPath}`;

  const controller = new AbortController();
  let timedOut = false;
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const callerSignal = options.signal;
  const onCallerAbort = () => controller.abort();
  if (callerSignal) {
    if (callerSignal.aborted) {
      clearTimeout(timer);
      throw new ApiClientError({ status: 499, message: 'Request cancelled.' });
    }
    callerSignal.addEventListener('abort', onCallerAbort, { once: true });
  }

  const headers = new Headers(options.headers);
  headers.set('Accept', 'application/json');

  let body: BodyInit | undefined;
  if (options.body !== undefined) {
    if (options.isMultipart && options.body instanceof FormData) {
      body = options.body;
    } else {
      headers.set('Content-Type', 'application/json');
      body = JSON.stringify(options.body);
    }
  }

  try {
    const response = await fetch(url, {
      ...options,
      headers,
      body,
      signal: controller.signal,
    });

    if (!response.ok) {
      let detail: unknown = undefined;
      let rawMessage: string | undefined;
      try {
        const parsed = (await response.json()) as { detail?: unknown; message?: string };
        detail = parsed.detail ?? parsed;
        if (typeof parsed.message === 'string') {
          rawMessage = parsed.message;
        }
      } catch {
        // Ignore non-JSON error bodies
      }
      throw new ApiClientError({
        status: response.status,
        message: formatBackendErrorMessage(response.status, detail, rawMessage),
        detail,
      });
    }

    if (response.status === 204) {
      return undefined as T;
    }

    try {
      return (await response.json()) as T;
    } catch {
      throw new ApiClientError({
        status: response.status,
        message: 'Invalid JSON response received from backend.',
      });
    }
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError' && !timedOut) {
      throw new ApiClientError({ status: 499, message: 'Request cancelled.' });
    }
    throw normalizeApiError(err);
  } finally {
    clearTimeout(timer);
    callerSignal?.removeEventListener('abort', onCallerAbort);
  }
}

export const apiClient = {
  get: <T>(path: string, options?: RequestOptions) =>
    apiRequest<T>(path, { ...options, method: 'GET' }),
  post: <T>(path: string, body?: unknown, options?: RequestOptions) =>
    apiRequest<T>(path, { ...options, method: 'POST', body }),
  put: <T>(path: string, body?: unknown, options?: RequestOptions) =>
    apiRequest<T>(path, { ...options, method: 'PUT', body }),
  delete: <T>(path: string, options?: RequestOptions) =>
    apiRequest<T>(path, { ...options, method: 'DELETE' }),
  upload: <T>(path: string, formData: FormData, options?: RequestOptions) =>
    apiRequest<T>(path, { ...options, method: 'POST', body: formData, isMultipart: true }),
  uploadWithProgress: <T>(
    path: string,
    formData: FormData,
    onProgress?: (percent: number) => void,
    signal?: AbortSignal,
  ): Promise<T> => {
    if (!onProgress || typeof XMLHttpRequest === 'undefined') {
      return apiRequest<T>(path, { method: 'POST', body: formData, isMultipart: true, signal });
    }
    const baseUrl = getApiBaseUrl();
    const normalizedPath = path.startsWith('/') ? path : `/${path}`;
    const url = `${baseUrl}${normalizedPath}`;
    return new Promise<T>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', url);
      xhr.setRequestHeader('Accept', 'application/json');

      const onAbort = () => xhr.abort();
      if (signal) {
        if (signal.aborted) {
          reject(normalizeApiError(new DOMException('Aborted', 'AbortError')));
          return;
        }
        signal.addEventListener('abort', onAbort, { once: true });
      }

      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable && ev.total > 0) {
          onProgress(Math.round((ev.loaded / ev.total) * 100));
        }
      };

      xhr.onload = () => {
        signal?.removeEventListener('abort', onAbort);
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            resolve(JSON.parse(xhr.responseText) as T);
          } catch {
            reject(new ApiClientError({ status: xhr.status, message: 'Invalid JSON response' }));
          }
        } else {
          let message = `API request failed with status ${xhr.status}`;
          let detail: unknown;
          try {
            const parsed = JSON.parse(xhr.responseText) as { detail?: unknown; message?: string };
            detail = parsed.detail ?? parsed;
            if (typeof parsed.detail === 'string') message = parsed.detail;
            else if (typeof parsed.message === 'string') message = parsed.message;
          } catch {
            // ignore
          }
          reject(new ApiClientError({ status: xhr.status, message, detail }));
        }
      };

      xhr.onerror = () => {
        signal?.removeEventListener('abort', onAbort);
        reject(normalizeApiError(new TypeError('Failed to fetch')));
      };

      xhr.onabort = () => {
        signal?.removeEventListener('abort', onAbort);
        reject(normalizeApiError(new DOMException('Aborted', 'AbortError')));
      };

      xhr.send(formData);
    });
  },
};
