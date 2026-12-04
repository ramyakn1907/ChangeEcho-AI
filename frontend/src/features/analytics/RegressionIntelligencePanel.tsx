import React from 'react';
import { Link } from 'react-router-dom';
import { Eye, Info } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { RegressionPattern } from '../../types/models';

export interface RegressionIntelligencePanelProps {
  patterns: RegressionPattern[];
  loading?: boolean;
}

const STRENGTH_VARIANT: Record<string, BadgeVariant> = {
  strong: 'error',
  moderate: 'warning',
  weak: 'info',
  unknown: 'neutral',
};

export const RegressionIntelligencePanel: React.FC<RegressionIntelligencePanelProps> = ({
  patterns,
  loading = false,
}) => {
  if (loading) {
    return (
      <Card>
        <SkeletonLoader lines={4} />
      </Card>
    );
  }

  return (
    <Card className="space-y-4">
      <SectionHeader
        title={`Regression Patterns (${patterns.length})`}
        subtitle="Correlated historical failure patterns across analyses and components."
      />

      <div className="flex items-start gap-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-300">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
        <span>
          Correlated regression patterns highlight recurring or newly failing tests across runs.
          They do not prove a source-code change caused a failure without confirmed execution
          evidence.
        </span>
      </div>

      {patterns.length === 0 ? (
        <EmptyState
          title="No regression patterns detected"
          description="No recurring or correlated historical failure patterns were found."
        />
      ) : (
        <div className="space-y-3">
          {patterns.map((p) => (
            <div
              key={p.pattern_id}
              className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 text-xs"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <p className="font-semibold text-white">
                    {p.pattern_type}{' '}
                    <span className="font-mono text-slate-400">({p.pattern_id})</span>
                  </p>
                  <p className="mt-0.5 text-slate-300">{p.description}</p>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge
                    label={`Evidence: ${p.evidence_strength}`}
                    variant={STRENGTH_VARIANT[p.evidence_strength.toLowerCase()] ?? 'neutral'}
                  />
                  <Badge label={`Confidence: ${p.confidence.toFixed(0)}%`} variant="info" />
                  {p.human_review_required && (
                    <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/30 bg-amber-500/15 px-2 py-0.5 text-[11px] font-medium text-amber-200">
                      <Eye className="h-3 w-3" />
                      Review
                    </span>
                  )}
                </div>
              </div>

              {p.affected_tests.length > 0 && (
                <p className="mt-2 font-mono text-[11px] text-slate-300">
                  Affected tests: {p.affected_tests.join(', ')}
                </p>
              )}

              {p.related_analysis_ids.length > 0 && (
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <span className="text-slate-400">Related analyses:</span>
                  {p.related_analysis_ids.map((aid) => (
                    <Link
                      key={aid}
                      to={`/analysis/${aid}`}
                      className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-indigo-300 hover:bg-slate-700"
                    >
                      Analysis #{aid}
                    </Link>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </Card>
  );
};
