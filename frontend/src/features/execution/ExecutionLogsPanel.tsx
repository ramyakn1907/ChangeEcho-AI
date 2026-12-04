import React, { useMemo, useState } from 'react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState } from '../../components/feedback/FeedbackStates';
import type { ExecutionLog } from '../../types/models';

export interface ExecutionLogsPanelProps {
  logs: ExecutionLog[];
  stdout?: string | null;
  stderr?: string | null;
}

const LEVEL_VARIANT: Record<string, BadgeVariant> = {
  INFO: 'info',
  WARNING: 'warning',
  WARN: 'warning',
  ERROR: 'error',
};

export const ExecutionLogsPanel: React.FC<ExecutionLogsPanelProps> = ({
  logs,
  stdout,
  stderr,
}) => {
  const [levelFilter, setLevelFilter] = useState('all');

  const filteredLogs = useMemo(
    () =>
      logs.filter((log) => {
        if (levelFilter !== 'all' && log.level.toUpperCase() !== levelFilter) return false;
        return true;
      }),
    [logs, levelFilter],
  );

  return (
    <div className="space-y-4">
      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <SectionHeader
            title={`Execution Lifecycle Logs (${logs.length})`}
            subtitle="Escaped plain-text logs from execution lifecycle and sandbox runner."
          />
          <select
            aria-label="Filter logs by severity"
            value={levelFilter}
            onChange={(e) => setLevelFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="all">All Levels</option>
            <option value="INFO">INFO</option>
            <option value="WARNING">WARNING</option>
            <option value="ERROR">ERROR</option>
          </select>
        </div>

        {filteredLogs.length === 0 ? (
          <EmptyState
            title="No execution logs available"
            description="Lifecycle logs will appear once an execution is queued or run."
          />
        ) : (
          <div className="max-h-[380px] overflow-auto rounded-lg border border-slate-800 bg-slate-950 font-mono text-xs">
            <ul className="divide-y divide-slate-800">
              {filteredLogs.map((log, idx) => (
                <li key={`${log.timestamp}-${idx}`} className="space-y-1 px-3 py-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[11px] text-slate-500">
                      {new Date(log.timestamp).toLocaleString()}
                    </span>
                    <Badge
                      label={log.level}
                      variant={LEVEL_VARIANT[log.level.toUpperCase()] ?? 'neutral'}
                    />
                    <span className="text-[11px] text-indigo-300">[{log.stage}]</span>
                  </div>
                  <p className="whitespace-pre-wrap break-words text-slate-200">{log.message}</p>
                </li>
              ))}
            </ul>
          </div>
        )}
      </Card>

      {(stdout || stderr) && (
        <Card className="space-y-3">
          <SectionHeader title="Container Output (stdout / stderr)" />
          {stdout && (
            <div>
              <p className="text-xs font-medium uppercase text-slate-400">stdout</p>
              <pre className="mt-1 max-h-60 overflow-auto rounded-lg border border-slate-800 bg-slate-950 p-3 font-mono text-xs text-slate-200">
                {stdout}
              </pre>
            </div>
          )}
          {stderr && (
            <div>
              <p className="text-xs font-medium uppercase text-rose-400">stderr</p>
              <pre className="mt-1 max-h-60 overflow-auto rounded-lg border border-rose-500/30 bg-slate-950 p-3 font-mono text-xs text-rose-200">
                {stderr}
              </pre>
            </div>
          )}
        </Card>
      )}
    </div>
  );
};
