import React, { useState } from 'react';
import { CheckCircle2, Eye, ShieldCheck } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { ConfirmationDialog, EmptyState } from '../../components/feedback/FeedbackStates';
import type { TestApprovalRequest, TestCodeArtifact, TestExecution } from '../../types/models';

export interface TestApprovalPanelProps {
  artifacts: TestCodeArtifact[];
  executions: TestExecution[];
  submitting?: boolean;
  onApproveAndQueue: (payload: TestApprovalRequest) => void;
  onCancelExecution: (executionId: number) => void;
}

const EXEC_STATUS_VARIANT: Record<string, BadgeVariant> = {
  completed: 'success',
  queued: 'info',
  approved: 'info',
  running: 'info',
  failed: 'error',
  rejected: 'error',
  cancelled: 'neutral',
  timed_out: 'warning',
};

export const TestApprovalPanel: React.FC<TestApprovalPanelProps> = ({
  artifacts,
  executions,
  submitting = false,
  onApproveAndQueue,
  onCancelExecution,
}) => {
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [approvedBy, setApprovedBy] = useState('');
  const [approvalNotes, setApprovalNotes] = useState('');
  const [explicitApproval, setExplicitApproval] = useState(false);
  const [reviewAcknowledged, setReviewAcknowledged] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const toggleCodeId = (codeId: string) => {
    setSelectedIds((prev) =>
      prev.includes(codeId) ? prev.filter((id) => id !== codeId) : [...prev, codeId],
    );
    setFormError(null);
  };

  const handleOpenConfirm = () => {
    if (selectedIds.length === 0) {
      setFormError('Select at least one generated test code artifact to approve.');
      return;
    }
    if (!explicitApproval || !reviewAcknowledged) {
      setFormError(
        'Both explicit execution approval and human review acknowledgement are required.',
      );
      return;
    }
    setFormError(null);
    setConfirmOpen(true);
  };

  const handleConfirm = () => {
    setConfirmOpen(false);
    onApproveAndQueue({
      generated_code_ids: selectedIds,
      explicit_approval: explicitApproval,
      approved_by: approvedBy.trim() || null,
      approval_notes: approvalNotes.trim() || null,
      review_acknowledged: reviewAcknowledged,
    });
  };

  return (
    <div className="space-y-6">
      <Card className="space-y-4">
        <SectionHeader
          title="Human Approval & Execution Queueing"
          subtitle="Explicit human approval and review acknowledgement are mandatory before queueing tests. AST validation never counts as approval."
        />

        {artifacts.length === 0 ? (
          <EmptyState
            title="No generated test code artifacts available"
            description="Generate test code artifacts in Test Intelligence before approving tests for execution."
          />
        ) : (
          <>
            <ul className="divide-y divide-slate-800 rounded-lg border border-slate-800 bg-slate-950/60 text-xs">
              {artifacts.map((artifact) => {
                const checked = selectedIds.includes(artifact.generated_code_id);
                return (
                  <li key={artifact.generated_code_id} className="px-4 py-3">
                    <label className="flex cursor-pointer items-start gap-3">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleCodeId(artifact.generated_code_id)}
                        className="mt-0.5 h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-500"
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono font-medium text-white">
                            {artifact.file_name}{' '}
                            <span className="text-slate-400">({artifact.generated_code_id})</span>
                          </span>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge label={`Case: ${artifact.test_case_id}`} variant="info" />
                            <Badge label={artifact.status} variant="neutral" />
                            {artifact.human_review_required && (
                              <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/30 bg-amber-500/15 px-2 py-0.5 text-[11px] font-medium text-amber-200">
                                <Eye className="h-3 w-3" />
                                Review Required
                              </span>
                            )}
                          </div>
                        </div>
                      </div>
                    </label>
                  </li>
                );
              })}
            </ul>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="approval-reviewer-name"
                  className="block text-xs font-medium text-slate-300"
                >
                  Approved By (optional identifier)
                </label>
                <input
                  id="approval-reviewer-name"
                  type="text"
                  value={approvedBy}
                  onChange={(e) => setApprovedBy(e.target.value)}
                  placeholder="e.g. alice@acme.dev"
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                />
              </div>
              <div>
                <label
                  htmlFor="approval-notes"
                  className="block text-xs font-medium text-slate-300"
                >
                  Approval Notes (optional)
                </label>
                <input
                  id="approval-notes"
                  type="text"
                  value={approvalNotes}
                  onChange={(e) => setApprovalNotes(e.target.value)}
                  placeholder="Reviewed assertions and fixtures"
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                />
              </div>
            </div>

            <div className="space-y-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-200">
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={explicitApproval}
                  onChange={(e) => setExplicitApproval(e.target.checked)}
                  className="h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-500"
                />
                I explicitly approve executing the selected test artifacts in the isolated Docker
                sandbox.
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={reviewAcknowledged}
                  onChange={(e) => setReviewAcknowledged(e.target.checked)}
                  className="h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-500"
                />
                I acknowledge that human review of generated code has been completed.
              </label>
            </div>

            {formError && (
              <div
                role="alert"
                className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
              >
                {formError}
              </div>
            )}

            <Button variant="primary" disabled={submitting} onClick={handleOpenConfirm}>
              <ShieldCheck className="h-3.5 w-3.5" />
              {submitting ? 'Queueing Execution...' : 'Approve & Queue Execution'}
            </Button>
          </>
        )}
      </Card>

      <Card className="space-y-3">
        <SectionHeader
          title={`Approval & Execution History (${executions.length})`}
          subtitle="Persisted execution requests and their approval status."
        />
        {executions.length === 0 ? (
          <EmptyState
            title="No execution requests yet"
            description="Approved execution requests will appear here once queued."
          />
        ) : (
          <ul className="divide-y divide-slate-800 rounded-lg border border-slate-800 bg-slate-950/60 text-xs">
            {executions.map((exec) => (
              <li
                key={exec.execution_id}
                className="flex flex-wrap items-center justify-between gap-2 px-4 py-3"
              >
                <div>
                  <p className="font-semibold text-white">
                    Execution #{exec.execution_id} · {exec.selected_code_ids.length} artifact(s)
                  </p>
                  <p className="mt-0.5 text-[11px] text-slate-400">
                    {exec.explicit_approval ? (
                      <span className="inline-flex items-center gap-1 text-emerald-300">
                        <CheckCircle2 className="h-3 w-3" />
                        Approved{exec.approved_by ? ` by ${exec.approved_by}` : ''}
                      </span>
                    ) : (
                      'Not explicitly approved'
                    )}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <Badge
                    label={exec.execution_status}
                    variant={EXEC_STATUS_VARIANT[exec.execution_status] ?? 'neutral'}
                  />
                  {['pending', 'queued', 'running'].includes(exec.execution_status) && (
                    <Button
                      variant="danger"
                      onClick={() => onCancelExecution(exec.execution_id)}
                    >
                      Reject / Cancel
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <ConfirmationDialog
        open={confirmOpen}
        title="Confirm Test Execution Approval"
        description={`You are approving ${selectedIds.length} generated test code artifact(s) and queueing them for isolated Docker sandbox execution.`}
        confirmLabel="Confirm Approval & Queue"
        onCancel={() => setConfirmOpen(false)}
        onConfirm={handleConfirm}
      />
    </div>
  );
};
