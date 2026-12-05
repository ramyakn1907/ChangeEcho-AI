import React from 'react';
import { Card } from '../../components/common/Card';
import { EmptyState } from '../../components/feedback/FeedbackStates';
import type { AggregatedEvidenceItem } from '../../types/models';
import { EvidenceConfidenceBadge } from './EvidenceConfidenceBadge';

export interface EvidenceTableProps {
  items: AggregatedEvidenceItem[];
  selectedEvidenceId: string | null;
  onSelect: (item: AggregatedEvidenceItem) => void;
}

export const EvidenceTable: React.FC<EvidenceTableProps> = ({
  items,
  selectedEvidenceId,
  onSelect,
}) => {
  if (items.length === 0) {
    return (
      <Card>
        <EmptyState
          title="No evidence records match"
          description="Adjust your filters or run impact analysis for this analysis ID."
        />
      </Card>
    );
  }

  return (
    <Card className="overflow-hidden p-0">
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-900/90 text-slate-400">
            <tr>
              <th className="px-3 py-2.5 font-medium">ID</th>
              <th className="px-3 py-2.5 font-medium">Source</th>
              <th className="px-3 py-2.5 font-medium">Component / Reference</th>
              <th className="px-3 py-2.5 font-medium">Finding</th>
              <th className="px-3 py-2.5 font-medium">Classification</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800 bg-slate-950/60 text-slate-200">
            {items.map((item) => {
              const isSelected = selectedEvidenceId === item.evidence_id;
              return (
                <tr
                  key={item.evidence_id}
                  onClick={() => onSelect(item)}
                  className={`cursor-pointer transition-colors ${
                    isSelected ? 'bg-indigo-600/15' : 'hover:bg-slate-900/80'
                  }`}
                >
                  <td className="px-3 py-3 font-mono text-slate-400">{item.evidence_id}</td>
                  <td className="px-3 py-3 font-mono text-indigo-300">{item.source_type}</td>
                  <td className="px-3 py-3">
                    <p className="font-medium text-white">{item.affected_component}</p>
                    <p className="truncate font-mono text-[11px] text-slate-400">
                      {item.source_reference}
                    </p>
                  </td>
                  <td className="px-3 py-3 font-mono text-slate-300">#{item.finding_id}</td>
                  <td className="px-3 py-3">
                    <EvidenceConfidenceBadge
                      classification={item.classification}
                      confidence={item.confidence}
                    />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Card>
  );
};
