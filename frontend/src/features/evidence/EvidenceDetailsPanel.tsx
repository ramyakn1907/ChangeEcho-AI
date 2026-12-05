import React from 'react';
import { Info, ShieldCheck } from 'lucide-react';
import { Card } from '../../components/common/Card';
import { EmptyState } from '../../components/feedback/FeedbackStates';
import type { AggregatedEvidenceItem } from '../../types/models';
import { EvidenceConfidenceBadge } from './EvidenceConfidenceBadge';
import { EvidenceConflictPanel } from './EvidenceConflictPanel';
import { EvidenceSourcePanel } from './EvidenceSourcePanel';
import { EvidenceTraceabilityPanel } from './EvidenceTraceabilityPanel';

export interface EvidenceDetailsPanelProps {
  item: AggregatedEvidenceItem | null;
}

export const EvidenceDetailsPanel: React.FC<EvidenceDetailsPanelProps> = ({ item }) => {
  if (!item) {
    return (
      <Card>
        <EmptyState
          title="Select an evidence record"
          description="Choose a record from the evidence table to inspect its provenance, traceability, and quality warnings."
        />
      </Card>
    );
  }

  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-800 pb-3">
        <div>
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-indigo-300" />
            <h3 className="text-sm font-semibold text-white">
              {item.evidence_id} · {item.affected_component}
            </h3>
          </div>
          {item.created_at && (
            <p className="mt-0.5 text-[11px] text-slate-400">
              Recorded: {new Date(item.created_at).toLocaleString()}
            </p>
          )}
        </div>
        <EvidenceConfidenceBadge
          classification={item.classification}
          confidence={item.confidence}
        />
      </div>

      <div className="flex items-start gap-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-300">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
        <span>
          Evidence confidence measures supporting evidence strength and completeness, not the
          probability that a failure will occur.
        </span>
      </div>

      <EvidenceSourcePanel item={item} />
      <EvidenceConflictPanel issues={item.issues} />
      <EvidenceTraceabilityPanel item={item} />
    </Card>
  );
};
