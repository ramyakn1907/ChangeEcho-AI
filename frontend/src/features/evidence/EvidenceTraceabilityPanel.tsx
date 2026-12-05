import React from 'react';
import { Link } from 'react-router-dom';
import type { AggregatedEvidenceItem } from '../../types/models';

export interface EvidenceTraceabilityPanelProps {
  item: AggregatedEvidenceItem;
}

export const EvidenceTraceabilityPanel: React.FC<EvidenceTraceabilityPanelProps> = ({ item }) => (
  <div className="space-y-2 border-t border-slate-800 pt-3 text-xs">
    <p className="font-medium uppercase text-slate-400">Traceability</p>
    <dl className="grid grid-cols-2 gap-3">
      <div>
        <dt className="text-slate-400">Analysis</dt>
        <dd className="mt-0.5 font-mono text-slate-200">#{item.analysis_id}</dd>
      </div>
      <div>
        <dt className="text-slate-400">Impact Finding</dt>
        <dd className="mt-0.5 font-mono text-slate-200">
          #{item.finding_id} ({item.affected_component})
        </dd>
      </div>
    </dl>
    <div className="flex flex-wrap gap-2 pt-1">
      <Link
        to={`/analysis/${item.analysis_id}/impact`}
        className="rounded-lg border border-indigo-500/40 bg-indigo-600/20 px-2.5 py-1 font-medium text-indigo-200 hover:bg-indigo-600/30"
      >
        Inspect Impact Finding
      </Link>
      <Link
        to={`/analysis/${item.analysis_id}/report`}
        className="rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 font-medium text-slate-200 hover:bg-slate-700"
      >
        View Analysis Report
      </Link>
    </div>
  </div>
);
