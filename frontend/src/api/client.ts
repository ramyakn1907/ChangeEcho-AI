export interface HealthStatus {
  status: 'ok' | 'degraded' | string;
  service: string;
  environment: string;
  database: string;
  llm_provider: string;
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

export async function fetchHealth(): Promise<HealthStatus> {
  const url = API_BASE ? `${API_BASE}/api/v1/health` : '/api/v1/health';
  const response = await fetch(url, {
    headers: {
      Accept: 'application/json',
    },
  });

  if (!response.ok) {
    throw new Error(`Health check failed with status ${response.status}`);
  }

  return response.json() as Promise<HealthStatus>;
}
