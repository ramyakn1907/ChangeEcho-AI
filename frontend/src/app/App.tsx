import { useEffect, useState } from 'react';
import { BrowserRouter } from 'react-router-dom';
import { analysisService } from '../services/analysis-service';
import type { HealthStatus } from '../types/models';
import { AppRoutes } from './router/AppRouter';

export function App() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [checking, setChecking] = useState(true);

  useEffect(() => {
    let active = true;
    analysisService
      .getHealth()
      .then((res) => {
        if (active) setHealth(res);
      })
      .catch(() => {
        if (active) setHealth(null);
      })
      .finally(() => {
        if (active) setChecking(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const backendVariant = checking
    ? 'neutral'
    : health?.status === 'ok'
      ? 'success'
      : health
        ? 'warning'
        : 'error';

  const backendLabel = checking
    ? 'Checking API...'
    : health?.status === 'ok'
      ? 'Backend Connected'
      : health
        ? 'Backend Degraded'
        : 'Backend Offline';

  return (
    <BrowserRouter>
      <AppRoutes backendLabel={backendLabel} backendVariant={backendVariant} />
    </BrowserRouter>
  );
}
