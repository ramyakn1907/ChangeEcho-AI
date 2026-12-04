import React, { useMemo } from 'react';
import { AlertTriangle, FileDiff } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { EmptyState } from '../../components/feedback/FeedbackStates';
import type { FileChange } from '../../types/models';

export interface DiffViewerProps {
  file: FileChange | null;
}

interface ParsedDiffLine {
  kind: 'header' | 'hunk' | 'add' | 'del' | 'context';
  oldLine: number | null;
  newLine: number | null;
  text: string;
}

const CHANGE_BADGE_VARIANT: Record<string, BadgeVariant> = {
  added: 'success',
  modified: 'warning',
  deleted: 'error',
  renamed: 'info',
  unchanged: 'neutral',
};

function parseUnifiedDiff(diffText: string): ParsedDiffLine[] {
  if (!diffText) return [];
  const rawLines = diffText.split(/\r?\n/);
  const parsed: ParsedDiffLine[] = [];
  let oldNum: number | null = null;
  let newNum: number | null = null;

  for (const line of rawLines) {
    if (
      line.startsWith('--- ') ||
      line.startsWith('+++ ') ||
      line.startsWith('diff --git ') ||
      line.startsWith('index ')
    ) {
      parsed.push({ kind: 'header', oldLine: null, newLine: null, text: line });
      continue;
    }

    const hunkMatch = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(line);
    if (hunkMatch) {
      oldNum = Number(hunkMatch[1]);
      newNum = Number(hunkMatch[2]);
      parsed.push({ kind: 'hunk', oldLine: null, newLine: null, text: line });
      continue;
    }

    if (line.startsWith('+')) {
      const currentNew = newNum;
      if (newNum !== null) newNum += 1;
      parsed.push({ kind: 'add', oldLine: null, newLine: currentNew, text: line });
      continue;
    }

    if (line.startsWith('-')) {
      const currentOld = oldNum;
      if (oldNum !== null) oldNum += 1;
      parsed.push({ kind: 'del', oldLine: currentOld, newLine: null, text: line });
      continue;
    }

    const currentOld = oldNum;
    const currentNew = newNum;
    if (oldNum !== null) oldNum += 1;
    if (newNum !== null) newNum += 1;
    parsed.push({ kind: 'context', oldLine: currentOld, newLine: currentNew, text: line });
  }

  return parsed;
}

export const DiffViewer: React.FC<DiffViewerProps> = ({ file }) => {
  const parsedLines = useMemo(
    () => (file?.unified_diff ? parseUnifiedDiff(file.unified_diff) : []),
    [file?.unified_diff],
  );

  if (!file) {
    return (
      <Card>
        <EmptyState
          title="Select a file to inspect its diff"
          description="Choose a file from the Changed Files list to view its unified diff and line-level changes."
        />
      </Card>
    );
  }

  const badgeVariant = CHANGE_BADGE_VARIANT[file.change_type.toLowerCase()] ?? 'neutral';
  const isBinaryNotice =
    file.unified_diff.toLowerCase().includes('binary files') ||
    file.warnings.some((w) => w.message.toLowerCase().includes('binary'));

  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <FileDiff className="h-4 w-4 shrink-0 text-indigo-300" />
            <h3 className="truncate font-mono text-sm font-semibold text-white">
              {file.file_path}
            </h3>
          </div>
          {file.previous_file_path && (
            <p className="mt-0.5 font-mono text-xs text-slate-400">
              Previous path: {file.previous_file_path}
            </p>
          )}
        </div>
        <div className="flex items-center gap-3">
          <span className="font-mono text-xs">
            <span className="text-emerald-400">+{file.added_lines}</span>{' '}
            <span className="text-rose-400">-{file.deleted_lines}</span>
          </span>
          <Badge label={file.change_type} variant={badgeVariant} />
        </div>
      </div>

      {file.warnings.length > 0 && (
        <div className="mt-3 space-y-1.5">
          {file.warnings.map((warn, idx) => (
            <div
              key={`${warn.file_path}-${idx}`}
              className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200"
            >
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
              <span>{warn.message}</span>
            </div>
          ))}
        </div>
      )}

      {!file.unified_diff.trim() ? (
        <div className="mt-4">
          <EmptyState
            title={isBinaryNotice ? 'Binary file diff unavailable' : 'No unified diff content'}
            description={
              isBinaryNotice
                ? 'Binary files cannot be rendered as line-by-line text diffs.'
                : 'The backend did not return unified diff text for this file.'
            }
          />
        </div>
      ) : (
        <div className="mt-4 max-h-[540px] overflow-auto rounded-lg border border-slate-800 bg-slate-950 font-mono text-xs">
          <table className="w-full border-collapse">
            <tbody>
              {parsedLines.map((line, index) => {
                const rowClass =
                  line.kind === 'add'
                    ? 'bg-emerald-500/10 text-emerald-200'
                    : line.kind === 'del'
                      ? 'bg-rose-500/10 text-rose-200'
                      : line.kind === 'hunk'
                        ? 'bg-sky-500/10 text-sky-300'
                        : line.kind === 'header'
                          ? 'bg-slate-900/90 text-slate-400'
                          : 'text-slate-300';

                return (
                  <tr key={index} className={rowClass}>
                    <td className="w-12 select-none border-r border-slate-800/80 px-2 py-0.5 text-right text-[11px] text-slate-500">
                      {line.oldLine ?? ''}
                    </td>
                    <td className="w-12 select-none border-r border-slate-800/80 px-2 py-0.5 text-right text-[11px] text-slate-500">
                      {line.newLine ?? ''}
                    </td>
                    <td className="whitespace-pre px-3 py-0.5">{line.text}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
};
