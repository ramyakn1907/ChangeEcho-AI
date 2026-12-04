import React, { useMemo, useState } from 'react';
import { AlertOctagon, Eye } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { MetricCard } from '../../components/common/MetricCard';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { RiskAssessmentReport } from '../../types/models';

export interface RiskAssessmentPanelProps {
  report: RiskAssessmentReport | null;
  loading?: boolean;
}

const SEVERITY_VARIANT: Record<string, BadgeVariant> = {
  critical: 'error',
  high: 'error',
  medium: 'warning',
  low: 'info',
  informational: 'neutral',
};

export const RiskAssessmentPanel: React.FC<RiskAssessmentPanelProps> = ({
  report,
  loading = false,
}) => {
  const [severityFilter, setSeverityFilter] = useState('all');
  const [categoryFilter, setCategoryFilter] = useState('all');
  const [confidenceFilter, setConfidenceFilter] = useState('all');
  const [humanReviewOnly, setHumanReviewOnly] = useState(false);

  const availableCategories = useMemo(() => {
    const set = new Set<string>();
    report?.output.risk_items.forEach((item) => set.add(item.risk_category));
    return Array.from(set).sort();
  }, [report]);

  const filteredItems = useMemo(() => {
    if (!report) return [];
    return report.output.risk_items.filter((item) => {
      if (severityFilter !== 'all' && item.severity.toLowerCase() !== severityFilter) {
        return false;
      }
      if (categoryFilter !== 'all' && item.risk_category !== categoryFilter) {
        return false;
      }
      if (confidenceFilter !== 'all' && item.confidence.toLowerCase() !== confidenceFilter) {
        return false;
      }
      if (humanReviewOnly && !item.human_review_required) {
        return false;
      }
      return true;
    });
  }, [report, severityFilter, categoryFilter, confidenceFilter, humanReviewOnly]);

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
          title="Risk Assessment Agent report unavailable"
          description="No completed Risk Assessment Agent execution was found for this analysis."
        />
      </Card>
    );
  }

  const { output } = report;
  const { release_readiness: rr } = output;
  const isFallback = output.analysis_mode === 'deterministic_fallback';

  return (
    <div className="space-y-4">
      <Card className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <SectionHeader
            title="Risk Assessment Agent Report"
            subtitle={output.executive_summary}
          />
          <div className="flex items-center gap-2">
            <Badge
              label={isFallback ? 'Deterministic Fallback' : 'AI-Assisted'}
              variant={isFallback ? 'warning' : 'info'}
            />
            <Badge
              label={`Overall: ${rr.overall_risk_level}`}
              variant={SEVERITY_VARIANT[rr.overall_risk_level.toLowerCase()] ?? 'neutral'}
            />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <MetricCard label="Critical" value={rr.critical_count} />
          <MetricCard label="High" value={rr.high_count} />
          <MetricCard label="Medium" value={rr.medium_count} />
          <MetricCard label="Low" value={rr.low_count} />
          <MetricCard label="Informational" value={rr.informational_count} />
        </div>

        {rr.release_blockers.length > 0 && (
          <div
            role="alert"
            className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200"
          >
            <div className="flex items-center gap-2 font-semibold text-rose-100">
              <AlertOctagon className="h-4 w-4 text-rose-400" />
              <span>Release Blockers ({rr.release_blockers.length})</span>
            </div>
            <ul className="mt-1.5 list-disc space-y-1 pl-5">
              {rr.release_blockers.map((blocker, idx) => (
                <li key={idx}>{blocker}</li>
              ))}
            </ul>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2 border-t border-slate-800 pt-3">
          <select
            aria-label="Filter agent risk by severity"
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="all">All Severities</option>
            <option value="critical">critical</option>
            <option value="high">high</option>
            <option value="medium">medium</option>
            <option value="low">low</option>
            <option value="informational">informational</option>
          </select>

          <select
            aria-label="Filter agent risk by category"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="all">All Categories</option>
            {availableCategories.map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter agent risk by confidence"
            value={confidenceFilter}
            onChange={(e) => setConfidenceFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="all">All Confidence Tiers</option>
            <option value="high">high</option>
            <option value="moderate">moderate</option>
            <option value="low">low</option>
            <option value="insufficient">insufficient</option>
          </select>

          <label className="flex items-center gap-1.5 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={humanReviewOnly}
              onChange={(e) => setHumanReviewOnly(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-slate-700 bg-slate-950 text-indigo-500"
            />
            Human Review Required
          </label>
        </div>

        {filteredItems.length === 0 ? (
          <EmptyState
            title="No consolidated risk items match"
            description="Adjust the filters above to inspect additional agent-assessed risk items."
          />
        ) : (
          <div className="space-y-3">
            {filteredItems.map((item) => (
              <div
                key={item.risk_id}
                className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 text-xs"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h4 className="text-sm font-semibold text-white">{item.title}</h4>
                    <p className="mt-0.5 text-slate-400">
                      {item.risk_id} · {item.risk_category}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge
                      label={item.severity}
                      variant={SEVERITY_VARIANT[item.severity.toLowerCase()] ?? 'neutral'}
                    />
                    <Badge
                      label={`Confidence: ${item.confidence} (${item.confidence_score.toFixed(0)}%)`}
                      variant="info"
                    />
                    {item.human_review_required && (
                      <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/30 bg-amber-500/15 px-2.5 py-0.5 text-xs font-medium text-amber-200">
                        <Eye className="h-3 w-3" />
                        Human Review Required
                      </span>
                    )}
                  </div>
                </div>

                <p className="mt-2 text-slate-200">{item.description}</p>

                {item.recommended_mitigations.length > 0 && (
                  <div className="mt-3 border-t border-slate-800 pt-2.5">
                    <p className="font-medium text-slate-300">Recommended Mitigations</p>
                    <ul className="mt-1 space-y-1">
                      {item.recommended_mitigations.map((m, idx) => (
                        <li key={idx} className="text-slate-300">
                          <span className="font-semibold text-indigo-300">[{m.priority}]</span>{' '}
                          {m.action}
                          {m.rationale ? ` — ${m.rationale}` : ''}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
};
