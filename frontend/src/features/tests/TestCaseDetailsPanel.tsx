import React from 'react';
import { AlertTriangle, CheckCircle2, Eye, FileCode2 } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { EmptyState } from '../../components/feedback/FeedbackStates';
import type { GeneratedTestCase } from '../../types/models';

export interface TestCaseDetailsPanelProps {
  testCase: GeneratedTestCase | null;
}

const PRIORITY_VARIANT: Record<string, BadgeVariant> = {
  CRITICAL: 'error',
  HIGH: 'error',
  MEDIUM: 'warning',
  LOW: 'info',
};

export const TestCaseDetailsPanel: React.FC<TestCaseDetailsPanelProps> = ({ testCase }) => {
  if (!testCase) {
    return (
      <Card>
        <EmptyState
          title="Select a generated test case"
          description="Choose a test case from the list to inspect its preconditions, ordered steps, expected results, and traceability."
        />
      </Card>
    );
  }

  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-800 pb-3">
        <div>
          <p className="font-mono text-xs text-slate-400">{testCase.test_case_id}</p>
          <h3 className="text-base font-semibold text-white">{testCase.title}</h3>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge label={testCase.test_category} variant="info" />
          <Badge
            label={testCase.priority}
            variant={PRIORITY_VARIANT[testCase.priority] ?? 'neutral'}
          />
          <Badge
            label={
              testCase.generation_mode === 'deterministic_fallback'
                ? 'Deterministic Fallback'
                : 'AI-Assisted'
            }
            variant={testCase.generation_mode === 'deterministic_fallback' ? 'warning' : 'info'}
          />
          {testCase.human_review_required && (
            <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/30 bg-amber-500/15 px-2.5 py-0.5 text-xs font-medium text-amber-200">
              <Eye className="h-3 w-3" />
              Human Review Required
            </span>
          )}
        </div>
      </div>

      {testCase.insufficient_evidence && (
        <div className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <span>
            Generated with insufficient underlying evidence; verify assertions manually before use.
          </span>
        </div>
      )}

      <div className="space-y-1 text-xs">
        <p className="font-medium uppercase text-slate-400">Description &amp; Objective</p>
        <p className="text-slate-200">{testCase.description ?? testCase.objective}</p>
        {testCase.description && testCase.description !== testCase.objective && (
          <p className="text-slate-400">Objective: {testCase.objective}</p>
        )}
      </div>

      <div className="space-y-1.5 border-t border-slate-800 pt-3 text-xs">
        <p className="font-medium uppercase text-slate-400">Preconditions</p>
        {testCase.preconditions && testCase.preconditions.length > 0 ? (
          <ul className="list-disc space-y-1 pl-5 text-slate-200">
            {testCase.preconditions.map((pre, idx) => (
              <li key={idx}>{pre.description}</li>
            ))}
          </ul>
        ) : (
          <p className="text-slate-500">No preconditions recorded.</p>
        )}
      </div>

      <div className="space-y-2 border-t border-slate-800 pt-3 text-xs">
        <p className="font-medium uppercase text-slate-400">Ordered Test Steps</p>
        {testCase.test_steps && testCase.test_steps.length > 0 ? (
          <ol className="space-y-2">
            {testCase.test_steps.map((step) => (
              <li
                key={step.step_number}
                className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5"
              >
                <p className="font-medium text-white">
                  Step {step.step_number}: {step.action}
                </p>
                {step.expected_observation && (
                  <p className="mt-1 text-slate-300">Expected: {step.expected_observation}</p>
                )}
              </li>
            ))}
          </ol>
        ) : (
          <p className="text-slate-500">No ordered steps returned.</p>
        )}
      </div>

      <div className="space-y-1.5 border-t border-slate-800 pt-3 text-xs">
        <p className="font-medium uppercase text-slate-400">Expected Results</p>
        {testCase.expected_results && testCase.expected_results.length > 0 ? (
          <ul className="space-y-1.5">
            {testCase.expected_results.map((res, idx) => (
              <li key={idx} className="flex items-start gap-2 text-emerald-200">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
                <span>
                  {res.description}
                  {res.assertion_target ? ` (${res.assertion_target})` : ''}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-slate-500">No expected results returned.</p>
        )}
      </div>

      <div className="space-y-1.5 border-t border-slate-800 pt-3 text-xs">
        <p className="font-medium uppercase text-slate-400">Traceability</p>
        <div className="flex flex-wrap gap-2">
          {testCase.related_files.map((file) => (
            <span
              key={file}
              className="inline-flex items-center gap-1 rounded bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-slate-200"
            >
              <FileCode2 className="h-3 w-3 text-indigo-300" />
              {file}
            </span>
          ))}
        </div>
        {testCase.related_symbols.length > 0 && (
          <p className="font-mono text-[11px] text-slate-400">
            Symbols: {testCase.related_symbols.join(', ')}
          </p>
        )}
        {testCase.evidence_references && testCase.evidence_references.length > 0 && (
          <p className="font-mono text-[11px] text-slate-400">
            Evidence refs: {testCase.evidence_references.join(', ')}
          </p>
        )}
      </div>
    </Card>
  );
};
