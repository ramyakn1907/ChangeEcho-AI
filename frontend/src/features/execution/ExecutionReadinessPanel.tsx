import React from 'react';
import { AlertTriangle, CheckCircle2, RefreshCw, ShieldAlert } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import type { SandboxHealth } from '../../types/models';

export interface ExecutionReadinessPanelProps {
  readiness: SandboxHealth | null;
  loading?: boolean;
  error?: string | null;
  onRefresh: () => void;
}

export const ExecutionReadinessPanel: React.FC<ExecutionReadinessPanelProps> = ({
  readiness,
  loading = false,
  error = null,
  onRefresh,
}) => {
  const stateLabel = loading
    ? 'Checking'
    : !readiness
      ? 'Unknown'
      : readiness.ready
        ? 'Ready'
        : 'Not Ready';

  const stateVariant: BadgeVariant = loading
    ? 'info'
    : !readiness
      ? 'neutral'
      : readiness.ready
        ? 'success'
        : 'error';

  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <SectionHeader
            title="Docker Sandbox Readiness"
            subtitle="Authoritative backend sandbox health check. Host execution is never permitted."
          />
          <Badge label={stateLabel} variant={stateVariant} />
        </div>
        <Button variant="secondary" disabled={loading} onClick={onRefresh}>
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          Check Readiness
        </Button>
      </div>

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200"
        >
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {readiness && (
        <>
          {!readiness.ready && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-200"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
              <div>
                <p className="font-semibold">Docker Sandbox Unavailable — Execution Disabled</p>
                <p className="mt-0.5">{readiness.detail}</p>
              </div>
            </div>
          )}

          {readiness.ready && (
            <div className="flex items-start gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              <span>{readiness.detail}</span>
            </div>
          )}

          <dl className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-3 lg:grid-cols-5">
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
              <dt className="uppercase text-slate-400">Sandbox Enabled</dt>
              <dd className="mt-1 font-medium text-white">
                {readiness.sandbox_enabled ? 'Yes' : 'No'}
              </dd>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
              <dt className="uppercase text-slate-400">Docker Daemon</dt>
              <dd className="mt-1 font-medium text-white">
                {readiness.docker_available ? 'Available' : 'Unavailable'}
              </dd>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
              <dt className="uppercase text-slate-400">Sandbox Image</dt>
              <dd className="mt-1 font-medium text-white">
                {readiness.image_available ? 'Available' : 'Missing'}
              </dd>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
              <dt className="uppercase text-slate-400">Config Valid</dt>
              <dd className="mt-1 font-medium text-white">
                {readiness.config_valid ? 'Valid' : 'Invalid'}
              </dd>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
              <dt className="uppercase text-slate-400">Image Name</dt>
              <dd className="mt-1 truncate font-mono text-slate-200" title={readiness.image_name}>
                {readiness.image_name}
              </dd>
            </div>
          </dl>
        </>
      )}
    </Card>
  );
};
