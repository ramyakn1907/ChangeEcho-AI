import React from 'react';
import { AlertTriangle, Info } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { MetricCard } from '../../components/common/MetricCard';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { EvidenceAssessmentResponse, EvidenceIssue } from '../../types/models';

export interface EvidenceQualityPanelProps {
  report: EvidenceAssessmentResponse | null;
  issues?: EvidenceIssue[];
  loading?: boolean;
}

const STRENGTH_VARIANT: Record<string, BadgeVariant> = {
  strong: 'success',
  moderate: 'info',
  weak: 'warning',
  insufficient: 'error',
  conflicting: 'error',
};

export const EvidenceQualityPanel: React.FC<EvidenceQualityPanelProps> = ({
  report,
  issues,
  loading = false,
}) => {
  if (loading) {
    return (
      <Card>
        <SkeletonLoader lines={5} />
      </Card>
    );
  }

  if (!report) {
    return (
      <Card>
        <EmptyState
          title="Evidence quality assessment unavailable"
          description="Run evidence assessment after impact analysis to evaluate evidence strength and detect conflicts."
        />
      </Card>
    );
  }

  const dist = report.evidence_quality_distribution ?? {};
  const displayIssues = issues ?? report.issues ?? [];
  const lastAssessedAt = report.assessments
    .map((a) => a.assessed_at)
    .filter((v): v is string => typeof v === 'string' && v.length > 0)
    .reduce<string | undefined>((latest, v) => (latest === undefined || v > latest ? v : latest), undefined);

  return (
    <div className="space-y-4">
      <Card className="space-y-4">
        <SectionHeader
          title="Evidence Quality Dashboard"
          subtitle="Evaluates completeness, uniqueness, and consistency of supporting evidence records."
        />
        <p className="text-xs text-slate-400" data-testid="evidence-last-assessed">
          {report.total_findings} finding{report.total_findings === 1 ? '' : 's'} assessed ·{' '}
          {report.total_issues} issue{report.total_issues === 1 ? '' : 's'}
          {lastAssessedAt ? ` · Last assessed ${new Date(lastAssessedAt).toLocaleString()}` : ''}
        </p>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <MetricCard
            label="Avg Confidence"
            value={`${report.average_confidence_score.toFixed(1)}%`}
          />
          <MetricCard label="Strong" value={dist.strong ?? 0} />
          <MetricCard label="Moderate" value={dist.moderate ?? 0} />
          <MetricCard label="Weak" value={dist.weak ?? 0} />
          <MetricCard label="Insufficient" value={dist.insufficient ?? 0} />
          <MetricCard label="Conflicting" value={dist.conflicting ?? 0} />
        </div>

        <div className="flex items-start gap-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-300">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
          <span>
            Confidence scores represent the strength and completeness of supporting evidence, not
            the probability that a production failure will occur.
          </span>
        </div>

        {report.low_confidence_finding_ids.length > 0 && (
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
            Findings requiring review due to low confidence or incomplete evidence:{' '}
            <span className="font-mono font-semibold">
              {report.low_confidence_finding_ids.map((id) => `#${id}`).join(', ')}
            </span>
          </div>
        )}
      </Card>

      {displayIssues.length > 0 && (
        <Card className="space-y-3">
          <SectionHeader
            title={`Evidence Issues (${displayIssues.length})`}
            subtitle="Missing, duplicate, or conflicting evidence flagged for investigation."
          />
          <ul className="space-y-2">
            {displayIssues.map((issue, idx) => (
              <li
                key={`${issue.issue_type}-${issue.finding_id ?? 'none'}-${idx}`}
                className="rounded-lg border border-rose-500/30 bg-rose-500/5 p-3 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 font-semibold text-rose-200">
                    <AlertTriangle className="h-3.5 w-3.5 text-rose-400" />
                    <span>{issue.issue_type}</span>
                    {issue.finding_id != null && (
                      <span className="font-mono text-slate-300">· Finding #{issue.finding_id}</span>
                    )}
                  </div>
                  <Badge label={issue.importance} variant="error" />
                </div>
                <p className="mt-1.5 text-slate-200">{issue.description}</p>
                {issue.suggested_investigation && (
                  <p className="mt-1 text-slate-400">
                    Suggested investigation: {issue.suggested_investigation}
                  </p>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}

      {report.assessments.length > 0 && (
        <Card className="space-y-3">
          <SectionHeader title={`Per-Finding Evidence Assessments (${report.assessments.length})`} />
          <div className="overflow-x-auto rounded-lg border border-slate-800">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-900/90 text-slate-400">
                <tr>
                  <th className="px-3 py-2 font-medium">Finding</th>
                  <th className="px-3 py-2 font-medium">Component</th>
                  <th className="px-3 py-2 font-medium">Strength</th>
                  <th className="px-3 py-2 font-medium">Confidence</th>
                  <th className="px-3 py-2 font-medium">Records</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800 bg-slate-950/60 text-slate-200">
                {report.assessments.map((a) => (
                  <tr key={a.finding_id}>
                    <td className="px-3 py-2 font-mono text-slate-400">#{a.finding_id}</td>
                    <td className="px-3 py-2 font-medium text-white">{a.affected_component}</td>
                    <td className="px-3 py-2">
                      <Badge
                        label={a.strength}
                        variant={STRENGTH_VARIANT[a.strength.toLowerCase()] ?? 'neutral'}
                      />
                    </td>
                    <td className="px-3 py-2 font-mono">{a.confidence_score.toFixed(1)}%</td>
                    <td className="px-3 py-2 text-slate-300">
                      {a.unique_records} unique / {a.total_records} total
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
};
