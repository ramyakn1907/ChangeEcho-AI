import React from 'react';
import { AlertTriangle, CheckCircle2, Eye, ShieldCheck, XCircle } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import type { TestCodeArtifact } from '../../types/models';

export interface GeneratedCodeValidationPanelProps {
  artifact: TestCodeArtifact;
}

const VALIDATION_STATUS_VARIANT: Record<string, BadgeVariant> = {
  generated: 'success',
  needs_review: 'warning',
  template_incomplete: 'warning',
  rejected_unsafe: 'error',
};

export const GeneratedCodeValidationPanel: React.FC<GeneratedCodeValidationPanelProps> = ({
  artifact,
}) => {
  const validation = artifact.validation;
  const syntaxValid = validation?.syntax_valid ?? artifact.syntax_validation_status === 'valid';
  const staticSafe = validation?.static_safe ?? artifact.static_validation_status === 'safe';
  const findings = validation?.findings ?? [];

  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <SectionHeader
          title="Code Validation & Review Status"
          subtitle="Structural/AST validation does not imply human approval or execution verification."
        />
        <Badge
          label={validation?.status ?? artifact.status}
          variant={VALIDATION_STATUS_VARIANT[validation?.status ?? artifact.status] ?? 'neutral'}
        />
      </div>

      <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
        <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
          <p className="text-[11px] uppercase text-slate-400">1. Code Generated</p>
          <p className="mt-1 inline-flex items-center gap-1 font-medium text-emerald-300">
            <CheckCircle2 className="h-3.5 w-3.5" />
            Yes
          </p>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
          <p className="text-[11px] uppercase text-slate-400">2. AST / Syntax Valid</p>
          <p
            className={`mt-1 inline-flex items-center gap-1 font-medium ${
              syntaxValid ? 'text-sky-300' : 'text-rose-300'
            }`}
          >
            {syntaxValid ? (
              <ShieldCheck className="h-3.5 w-3.5" />
            ) : (
              <XCircle className="h-3.5 w-3.5" />
            )}
            {syntaxValid ? 'Passed' : 'Syntax Error'}
          </p>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
          <p className="text-[11px] uppercase text-slate-400">3. Human Reviewed</p>
          <p className="mt-1 inline-flex items-center gap-1 font-medium text-amber-300">
            <Eye className="h-3.5 w-3.5" />
            {artifact.human_review_required ? 'Pending Review' : 'Not Flagged'}
          </p>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
          <p className="text-[11px] uppercase text-slate-400">4. Executed</p>
          <p className="mt-1 font-medium text-slate-300">Not Executed</p>
        </div>
      </div>

      {!staticSafe && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <span>Static safety checks flagged unsafe operations in this artifact.</span>
        </div>
      )}

      {artifact.missing_implementation_details &&
        artifact.missing_implementation_details.length > 0 && (
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
            <p className="font-semibold">Missing Implementation Details / Warnings</p>
            <ul className="mt-1 list-disc space-y-1 pl-5">
              {artifact.missing_implementation_details.map((detail, idx) => (
                <li key={idx}>{detail}</li>
              ))}
            </ul>
          </div>
        )}

      {findings.length > 0 && (
        <div className="space-y-2">
          <p className="text-xs font-medium uppercase text-slate-400">
            Validation Findings ({findings.length})
          </p>
          <ul className="space-y-2">
            {findings.map((finding, idx) => (
              <li
                key={idx}
                className="rounded-lg border border-rose-500/30 bg-rose-500/5 p-3 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-rose-200">
                    {finding.validation_status}
                    {finding.line_number != null ? ` (Line ${finding.line_number})` : ''}
                  </span>
                  <Badge label={finding.severity} variant="error" />
                </div>
                <p className="mt-1 text-slate-200">{finding.explanation}</p>
                <p className="mt-1 text-slate-400">
                  Suggested fix: {finding.recommended_correction}
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
};
