import React, { useEffect, useState } from 'react';
import { Link, Outlet, useParams } from 'react-router-dom';
import { Card } from '../../components/common/Card';
import { PageHeader } from '../../components/common/PageHeader';
import { EmptyState, ErrorState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import { ApiClientError } from '../../services/api-client';
import { analysisService } from '../../services/analysis-service';

type GuardState =
  | { kind: 'checking' }
  | { kind: 'ready' }
  | { kind: 'invalid' }
  | { kind: 'not_found'; message: string }
  | { kind: 'error'; message: string };

export function parseAnalysisId(raw: string | undefined): number | null {
  if (!raw || !/^\d+$/.test(raw)) return null;
  const id = Number(raw);
  return Number.isSafeInteger(id) && id > 0 ? id : null;
}

const BackToAnalyses: React.FC = () => (
  <Link
    to="/analysis"
    className="inline-flex items-center rounded-lg bg-indigo-500 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-400"
  >
    Choose an existing analysis
  </Link>
);

/**
 * Layout route for /analysis/:analysisId/*. Confirms the analysis exists (one lightweight
 * status request per ID) before any analysis-scoped page mounts, so pages never fan out
 * requests for a non-existent or malformed analysis ID.
 */
export const AnalysisRouteGuard: React.FC = () => {
  const { analysisId } = useParams();
  const id = parseAnalysisId(analysisId);
  const [state, setState] = useState<GuardState>({ kind: 'checking' });
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    if (id === null) {
      setState({ kind: 'invalid' });
      return;
    }
    const controller = new AbortController();
    setState({ kind: 'checking' });
    analysisService
      .getStatus(id, controller.signal)
      .then(() => {
        if (!controller.signal.aborted) setState({ kind: 'ready' });
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        if (err instanceof ApiClientError && err.status === 404) {
          setState({ kind: 'not_found', message: err.message });
        } else {
          setState({
            kind: 'error',
            message: err instanceof Error ? err.message : 'Unable to verify analysis.',
          });
        }
      });
    return () => controller.abort();
  }, [id, reloadToken]);

  if (state.kind === 'ready') return <Outlet />;

  if (state.kind === 'checking') {
    return (
      <Card>
        <SkeletonLoader lines={6} />
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title={state.kind === 'invalid' ? 'Invalid Analysis ID' : `Analysis #${analysisId}`}
        description="Analysis-scoped pages require an existing analysis."
      />
      {state.kind === 'error' ? (
        <ErrorState
          title="Unable to load analysis"
          message={state.message}
          onRetry={() => setReloadToken((t) => t + 1)}
        />
      ) : (
        <Card>
          <EmptyState
            title={state.kind === 'invalid' ? 'Invalid analysis ID' : 'Analysis not found'}
            description={
              state.kind === 'invalid'
                ? `'${analysisId ?? ''}' is not a valid analysis ID.`
                : `${state.message} Analyses are created from a repository with 'Analyze Changes'.`
            }
            action={<BackToAnalyses />}
          />
        </Card>
      )}
    </div>
  );
};
