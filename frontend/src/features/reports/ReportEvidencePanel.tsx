import React from 'react';
import { Link } from 'react-router-dom';
import { ShieldCheck } from 'lucide-react';
import { Badge } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState } from '../../components/feedback/FeedbackStates';
import type { ConsolidatedAnalysisReport } from '../../types/models';

export interface ReportEvidencePanelProps {
  report: ConsolidatedAnalysisReport;
}

export const ReportEvidencePanel: React.FC<ReportEvidencePanelProps> = ({ report }) => {
  const assessment = report.evidenceAssessment;

  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <SectionHeader
          title="Supporting Evidence & Traceability"
          subtitle="Evidence quality distribution and links to detailed evidence inspection."
        />
        <Link
          to={`/evidence?analysisId=${report.analysisId}`}
          className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-600/20 px-3 py-1.5 text-xs font-medium text-indigo-200 hover:bg-indigo-600/30"
        >
          <ShieldCheck className="h-3.5 w-3.5" />
          Open Evidence Explorer
        </Link>
      </div>

      {!assessment ? (
        <EmptyState
          title="Evidence assessment unavailable"
          description="Run impact analysis and evidence assessment to inspect evidence quality."
        />
      ) : (
        <div className="space-y-3 text-xs">
          <div className="flex flex-wrap gap-2">
            {Object.entries(assessment.evidence_quality_distribution).map(([tier, count]) => (
              <Badge key={tier} label={`${tier}: ${count}`} variant="info" />
            ))}
          </div>
          {assessment.low_confidence_finding_ids.length > 0 && (
            <p className="text-amber-200">
              Low-confidence findings:{' '}
              <span className="font-mono">
                {assessment.low_confidence_finding_ids.map((id) => `#${id}`).join(', ')}
              </span>
            </p>
          )}
        </div>
      )}
    </Card>
  );
};
