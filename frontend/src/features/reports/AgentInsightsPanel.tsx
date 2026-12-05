import React from 'react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState } from '../../components/feedback/FeedbackStates';
import type { AgentExecutionRecord } from '../../types/models';

export interface AgentInsightsPanelProps {
  agentExecutions: AgentExecutionRecord[];
}

const STATUS_VARIANT: Record<string, BadgeVariant> = {
  success: 'success',
  completed: 'success',
  failed: 'error',
  running: 'info',
};

export const AgentInsightsPanel: React.FC<AgentInsightsPanelProps> = ({ agentExecutions }) => (
  <Card className="space-y-4">
    <SectionHeader
      title={`Agent Insights (${agentExecutions.length})`}
      subtitle="Persisted multi-agent execution records, confidence scores, and provider/mode disclosures."
    />

    {agentExecutions.length === 0 ? (
      <EmptyState
        title="No agent execution records"
        description="Run analysis agents to view execution durations, confidence scores, and model details."
      />
    ) : (
      <div className="overflow-x-auto rounded-lg border border-slate-800">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-900/90 text-slate-400">
            <tr>
              <th className="px-3 py-2.5 font-medium">Agent</th>
              <th className="px-3 py-2.5 font-medium">Status</th>
              <th className="px-3 py-2.5 font-medium">Model / Mode</th>
              <th className="px-3 py-2.5 font-medium">Confidence</th>
              <th className="px-3 py-2.5 font-medium">Duration</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800 bg-slate-950/60 text-slate-200">
            {agentExecutions.map((rec) => {
              const isMockOrFallback =
                !rec.model_used ||
                rec.model_used.toLowerCase().includes('mock') ||
                rec.model_used.toLowerCase().includes('deterministic');
              return (
                <tr key={rec.id}>
                  <td className="px-3 py-2.5 font-mono font-medium text-white">
                    {rec.agent_name} <span className="text-slate-500">v{rec.agent_version}</span>
                  </td>
                  <td className="px-3 py-2.5">
                    <Badge
                      label={rec.execution_status}
                      variant={STATUS_VARIANT[rec.execution_status.toLowerCase()] ?? 'neutral'}
                    />
                  </td>
                  <td className="px-3 py-2.5">
                    <Badge
                      label={
                        isMockOrFallback
                          ? `${rec.model_used ?? 'deterministic_fallback'} (Mock / Fallback)`
                          : `${rec.model_used} (Live LLM)`
                      }
                      variant={isMockOrFallback ? 'warning' : 'info'}
                    />
                  </td>
                  <td className="px-3 py-2.5 font-mono">{rec.confidence_score.toFixed(0)}%</td>
                  <td className="px-3 py-2.5 font-mono">{rec.execution_duration.toFixed(2)}s</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    )}
  </Card>
);
