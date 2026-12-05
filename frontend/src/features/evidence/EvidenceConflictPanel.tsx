import React from 'react';
import { AlertTriangle } from 'lucide-react';
import { Badge } from '../../components/common/Badge';
import type { EvidenceIssue } from '../../types/models';

export interface EvidenceConflictPanelProps {
  issues: EvidenceIssue[];
}

export const EvidenceConflictPanel: React.FC<EvidenceConflictPanelProps> = ({ issues }) => {
  if (issues.length === 0) return null;

  return (
    <div className="space-y-2 border-t border-slate-800 pt-3 text-xs">
      <p className="font-medium uppercase text-rose-300">
        Evidence Quality Warnings &amp; Conflicts ({issues.length})
      </p>
      <ul className="space-y-2">
        {issues.map((issue, idx) => (
          <li
            key={`${issue.issue_type}-${idx}`}
            className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 font-semibold text-rose-200">
                <AlertTriangle className="h-3.5 w-3.5 text-rose-400" />
                {issue.issue_type}
              </span>
              <Badge label={issue.importance} variant="error" />
            </div>
            <p className="mt-1 text-slate-200">{issue.description}</p>
            {issue.suggested_investigation && (
              <p className="mt-1 text-slate-400">
                Suggested investigation: {issue.suggested_investigation}
              </p>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
};
