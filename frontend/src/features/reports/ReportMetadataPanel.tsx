import React from 'react';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import type { ConsolidatedAnalysisReport } from '../../types/models';

export interface ReportMetadataPanelProps {
  report: ConsolidatedAnalysisReport;
}

export const ReportMetadataPanel: React.FC<ReportMetadataPanelProps> = ({ report }) => (
  <Card className="space-y-3">
    <SectionHeader title="Report Metadata" subtitle="Commit references and pipeline stage summary." />
    <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-3">
      <div>
        <dt className="uppercase text-slate-400">Base Commit</dt>
        <dd className="mt-1 font-mono text-slate-200">
          {report.diffAnalysis?.base_commit ?? 'Unavailable'}
        </dd>
      </div>
      <div>
        <dt className="uppercase text-slate-400">Target Commit</dt>
        <dd className="mt-1 font-mono text-slate-200">
          {report.diffAnalysis?.target_commit ?? 'Unavailable'}
        </dd>
      </div>
      <div>
        <dt className="uppercase text-slate-400">Completed Stages</dt>
        <dd className="mt-1 text-slate-200">
          {report.pipelineStatus?.completed_stages.join(', ') || 'Unavailable'}
        </dd>
      </div>
    </dl>
  </Card>
);
