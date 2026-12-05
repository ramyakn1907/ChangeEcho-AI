import React from 'react';
import { FileCode2 } from 'lucide-react';
import { Badge } from '../../components/common/Badge';
import type { AggregatedEvidenceItem } from '../../types/models';

export interface EvidenceSourcePanelProps {
  item: AggregatedEvidenceItem;
}

export const EvidenceSourcePanel: React.FC<EvidenceSourcePanelProps> = ({ item }) => (
  <div className="space-y-2 border-t border-slate-800 pt-3 text-xs">
    <p className="font-medium uppercase text-slate-400">Source Provenance</p>
    <div className="flex flex-wrap items-center gap-2">
      <Badge label={item.source_type} variant="info" />
      <span className="font-mono text-indigo-300">{item.source_reference}</span>
    </div>
    {item.affected_file_path && (
      <p className="inline-flex items-center gap-1.5 font-mono text-[11px] text-slate-400">
        <FileCode2 className="h-3.5 w-3.5 text-slate-400" />
        {item.affected_file_path}
      </p>
    )}
    {item.content.trim() ? (
      <pre className="max-h-48 overflow-auto rounded-lg border border-slate-800 bg-slate-950 p-3 font-mono text-[11px] text-slate-200">
        {item.content}
      </pre>
    ) : (
      <p className="rounded-lg border border-dashed border-slate-800 bg-slate-950/40 p-3 text-slate-400">
        Source content is unavailable for this evidence record.
      </p>
    )}
  </div>
);
