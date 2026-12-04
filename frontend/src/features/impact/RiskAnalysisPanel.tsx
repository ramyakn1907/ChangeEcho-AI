import React, { useMemo, useState } from 'react';
import { AlertTriangle, ShieldAlert } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { MetricCard } from '../../components/common/MetricCard';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { RiskReportResponse } from '../../types/models';

export interface RiskAnalysisPanelProps {
  report: RiskReportResponse | null;
  loading?: boolean;
}

const RISK_BADGE_VARIANT: Record<string, BadgeVariant> = {
  critical: 'error',
  high: 'error',
  medium: 'warning',
  low: 'info',
  informational: 'neutral',
};

export const RiskAnalysisPanel: React.FC<RiskAnalysisPanelProps> = ({
  report,
  loading = false,
}) => {
  const [riskLevelFilter, setRiskLevelFilter] = useState('all');
  const [strengthFilter, setStrengthFilter] = useState('all');

  const filteredFindings = useMemo(() => {
    if (!report) return [];
    return report.findings.filter((f) => {
      if (riskLevelFilter !== 'all' && f.risk_level.toLowerCase() !== riskLevelFilter) {
        return false;
      }
      if (strengthFilter !== 'all' && f.evidence_strength.toLowerCase() !== strengthFilter) {
        return false;
      }
      return true;
    });
  }, [report, riskLevelFilter, strengthFilter]);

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
          title="Deterministic risk report unavailable"
          description="Run risk analysis after impact analysis completes to view deterministic risk scores and factors."
        />
      </Card>
    );
  }

  const dist = report.statistics.risk_distribution ?? {};

  return (
    <div className="space-y-4">
      <Card className="space-y-4">
        <SectionHeader
          title="Deterministic Risk Findings"
          subtitle="Rule-based risk scores combining impact severity with evidence confidence (separate from AI agent assessment)."
        />

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <MetricCard label="Critical" value={dist.critical ?? 0} />
          <MetricCard label="High" value={dist.high ?? 0} />
          <MetricCard label="Medium" value={dist.medium ?? 0} />
          <MetricCard label="Low" value={dist.low ?? 0} />
          <MetricCard label="Informational" value={dist.informational ?? 0} />
          <MetricCard
            label="Avg / Max Risk"
            value={`${report.statistics.average_risk_score.toFixed(1)} / ${report.statistics.highest_risk_score.toFixed(1)}`}
          />
        </div>

        <div className="flex flex-wrap items-center gap-2 border-t border-slate-800 pt-3">
          <select
            aria-label="Filter deterministic risk by level"
            value={riskLevelFilter}
            onChange={(e) => setRiskLevelFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="all">All Risk Levels</option>
            <option value="critical">critical</option>
            <option value="high">high</option>
            <option value="medium">medium</option>
            <option value="low">low</option>
            <option value="informational">informational</option>
          </select>

          <select
            aria-label="Filter deterministic risk by evidence strength"
            value={strengthFilter}
            onChange={(e) => setStrengthFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="all">All Evidence Strengths</option>
            <option value="strong">strong</option>
            <option value="moderate">moderate</option>
            <option value="weak">weak</option>
            <option value="insufficient">insufficient</option>
            <option value="conflicting">conflicting</option>
          </select>
        </div>

        {filteredFindings.length === 0 ? (
          <EmptyState
            title="No deterministic risk findings match"
            description="Adjust filters or inspect another risk severity level."
          />
        ) : (
          <div className="space-y-3">
            {filteredFindings.map((item) => (
              <div
                key={item.finding_id}
                className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 text-xs"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <ShieldAlert className="h-4 w-4 text-amber-400" />
                      <span className="font-semibold text-white">
                        Finding #{item.finding_id} · {item.affected_component}
                      </span>
                    </div>
                    {item.affected_file_path && (
                      <p className="mt-0.5 pl-6 font-mono text-[11px] text-slate-400">
                        {item.affected_file_path}
                      </p>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge
                      label={`Risk: ${item.risk_score.toFixed(1)} (${item.risk_level})`}
                      variant={RISK_BADGE_VARIANT[item.risk_level.toLowerCase()] ?? 'neutral'}
                    />
                    <Badge
                      label={`Evidence: ${item.evidence_strength} (${item.evidence_confidence_score.toFixed(0)}%)`}
                      variant="info"
                    />
                  </div>
                </div>

                <p className="mt-2 text-slate-300">{item.risk_explanation}</p>

                {item.low_confidence_warning && (
                  <div className="mt-2 flex items-start gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 text-amber-200">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                    <span>{item.low_confidence_warning}</span>
                  </div>
                )}

                {item.recommendations.length > 0 && (
                  <ul className="mt-2 list-disc space-y-1 pl-5 text-slate-300">
                    {item.recommendations.map((rec, idx) => (
                      <li key={idx}>{rec}</li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
};
