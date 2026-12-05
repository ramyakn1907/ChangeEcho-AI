import React from 'react';
import { Info } from 'lucide-react';
import { Badge } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { MetricCard } from '../../components/common/MetricCard';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState } from '../../components/feedback/FeedbackStates';
import type { ConsolidatedAnalysisReport } from '../../types/models';

export interface RiskSummaryPanelProps {
  report: ConsolidatedAnalysisReport;
}

export const RiskSummaryPanel: React.FC<RiskSummaryPanelProps> = ({ report }) => {
  const impactStats = report.impactAnalysis?.statistics;
  const riskStats = report.riskReport?.statistics;
  const mitigations =
    report.riskAssessment?.output.release_readiness.required_mitigations ??
    report.riskReport?.recommended_actions ??
    [];

  if (!impactStats && !riskStats) {
    return (
      <Card>
        <EmptyState
          title="Impact & risk summary unavailable"
          description="Run impact and risk analysis to populate severity distributions and mitigations."
        />
      </Card>
    );
  }

  return (
    <Card className="space-y-4">
      <SectionHeader
        title="Impact & Risk Summary"
        subtitle="Heuristic blast-radius and risk scores across affected components."
      />

      <div className="flex items-start gap-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-300">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
        <span>
          Impact and risk scores are heuristic assessments, not measured probabilities of production
          failure.
        </span>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Avg / Max Impact"
          value={
            impactStats
              ? `${impactStats.average_impact_score.toFixed(1)} / ${impactStats.highest_impact_score.toFixed(1)}`
              : null
          }
          unavailable={!impactStats}
          helperText={
            impactStats
              ? `${impactStats.direct_impacts} direct · ${impactStats.indirect_impacts} indirect`
              : undefined
          }
        />
        <MetricCard
          label="Avg / Max Risk"
          value={
            riskStats
              ? `${riskStats.average_risk_score.toFixed(1)} / ${riskStats.highest_risk_score.toFixed(1)}`
              : null
          }
          unavailable={!riskStats}
        />
        <MetricCard
          label="Critical / High Risk"
          value={
            riskStats
              ? `${riskStats.risk_distribution.critical ?? 0} / ${riskStats.risk_distribution.high ?? 0}`
              : null
          }
          unavailable={!riskStats}
        />
        <MetricCard
          label="Low Confidence Findings"
          value={riskStats ? riskStats.low_confidence_findings_count : null}
          unavailable={!riskStats}
        />
      </div>

      {mitigations.length > 0 && (
        <div className="space-y-2 border-t border-slate-800 pt-3 text-xs">
          <p className="font-medium uppercase text-slate-400">Recommended Mitigations</p>
          <div className="flex flex-wrap gap-2">
            {mitigations.slice(0, 6).map((m, idx) => (
              <Badge key={idx} label={m} variant="warning" />
            ))}
          </div>
        </div>
      )}
    </Card>
  );
};
