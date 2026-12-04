import React from 'react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState } from '../../components/feedback/FeedbackStates';
import type { ExecutionResult } from '../../types/models';

export interface ExecutionResultsPanelProps {
  results: ExecutionResult[];
  errorDetails?: string | null;
}

const RESULT_VARIANT: Record<string, BadgeVariant> = {
  passed: 'success',
  failed: 'error',
  error: 'error',
  skipped: 'warning',
  not_executed: 'neutral',
};

export const ExecutionResultsPanel: React.FC<ExecutionResultsPanelProps> = ({
  results,
  errorDetails,
}) => (
  <Card className="space-y-4">
    <SectionHeader
      title={`Test Execution Results (${results.length})`}
      subtitle="Persisted test outcomes from the isolated Docker sandbox runner."
    />

    {errorDetails && (
      <div
        role="alert"
        className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200"
      >
        {errorDetails}
      </div>
    )}

    {results.length === 0 ? (
      <EmptyState
        title="No test execution results available"
        description="Run an approved execution in the Docker sandbox to record test results."
      />
    ) : (
      <div className="space-y-3">
        {results.map((res) => (
          <div
            key={res.id}
            className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 text-xs"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="font-mono font-semibold text-white">{res.test_name}</p>
                {res.code_identifier && (
                  <p className="font-mono text-[11px] text-slate-400">
                    Artifact: {res.code_identifier}
                  </p>
                )}
              </div>
              <div className="flex items-center gap-2">
                {res.duration != null && (
                  <span className="font-mono text-slate-400">{res.duration.toFixed(3)}s</span>
                )}
                <Badge
                  label={res.status}
                  variant={RESULT_VARIANT[res.status.toLowerCase()] ?? 'neutral'}
                />
              </div>
            </div>

            {res.error_message && (
              <p className="mt-2 rounded bg-rose-500/10 px-2.5 py-1.5 font-mono text-rose-200">
                {res.error_message}
              </p>
            )}

            {res.sanitized_traceback && (
              <pre className="mt-2 max-h-48 overflow-auto rounded-lg border border-slate-800 bg-slate-950 p-3 font-mono text-[11px] text-slate-300">
                {res.sanitized_traceback}
              </pre>
            )}
          </div>
        ))}
      </div>
    )}
  </Card>
);
