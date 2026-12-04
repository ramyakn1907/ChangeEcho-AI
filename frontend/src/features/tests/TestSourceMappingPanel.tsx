import React from 'react';
import { Link } from 'react-router-dom';
import { Network } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState } from '../../components/feedback/FeedbackStates';
import type { DiscoveredTest, TestSourceMapping } from '../../types/models';

export interface TestSourceMappingPanelProps {
  analysisId: number;
  mappings: TestSourceMapping[];
  discoveredTests: DiscoveredTest[];
}

const MAPPING_VARIANT: Record<string, BadgeVariant> = {
  DIRECT_IMPORT: 'success',
  SYMBOL_REFERENCE: 'success',
  GRAPH_RELATIONSHIP: 'info',
  NAMING_CONVENTION: 'warning',
  UNKNOWN: 'neutral',
};

export const TestSourceMappingPanel: React.FC<TestSourceMappingPanelProps> = ({
  analysisId,
  mappings,
  discoveredTests,
}) => {
  const mappedTestIds = new Set(mappings.map((m) => m.test_identifier));
  const unmappedTests = discoveredTests.filter((t) => !mappedTestIds.has(t.test_identifier));

  return (
    <div className="space-y-4">
      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <SectionHeader
            title={`Test-to-Source Mappings (${mappings.length})`}
            subtitle="Distinguishes direct AST/import mappings from naming-convention or graph-inferred relationships."
          />
          <Link
            to={`/analysis/${analysisId}/dependencies`}
            className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-600/20 px-3 py-1.5 text-xs font-medium text-indigo-200 hover:bg-indigo-600/30"
          >
            <Network className="h-3.5 w-3.5" />
            Inspect in Dependency Graph
          </Link>
        </div>

        {mappings.length === 0 ? (
          <EmptyState
            title="No test-to-source mappings recorded"
            description="Run test discovery to map test files to source files and symbols."
          />
        ) : (
          <div className="overflow-x-auto rounded-lg border border-slate-800">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-900/90 text-slate-400">
                <tr>
                  <th className="px-3 py-2.5 font-medium">Test</th>
                  <th className="px-3 py-2.5 font-medium">Mapped Source File</th>
                  <th className="px-3 py-2.5 font-medium">Mapped Symbol</th>
                  <th className="px-3 py-2.5 font-medium">Mapping Method</th>
                  <th className="px-3 py-2.5 font-medium">Confidence</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800 bg-slate-950/60 text-slate-200">
                {mappings.map((m) => (
                  <tr key={m.mapping_id}>
                    <td className="px-3 py-2.5">
                      <p className="font-mono font-medium text-white">{m.test_identifier}</p>
                      <p className="font-mono text-[11px] text-slate-400">{m.test_file_path}</p>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-slate-300">
                      {m.source_file ?? 'Unmapped'}
                    </td>
                    <td className="px-3 py-2.5 font-mono text-slate-300">
                      {m.source_symbol ?? '—'}
                    </td>
                    <td className="px-3 py-2.5">
                      <Badge
                        label={m.mapping_method}
                        variant={MAPPING_VARIANT[m.mapping_method] ?? 'neutral'}
                      />
                    </td>
                    <td className="px-3 py-2.5 font-mono">{m.confidence_score.toFixed(0)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {unmappedTests.length > 0 && (
        <Card className="space-y-3">
          <SectionHeader
            title={`Unmapped Discovered Tests (${unmappedTests.length})`}
            subtitle="Tests discovered in the repository without a resolved source mapping."
          />
          <ul className="divide-y divide-slate-800 rounded-lg border border-slate-800 bg-slate-950/60 text-xs">
            {unmappedTests.map((t) => (
              <li key={t.test_identifier} className="flex items-center justify-between px-3 py-2">
                <span className="font-mono text-slate-200">{t.function_or_class_name}</span>
                <span className="font-mono text-slate-400">{t.test_file_path}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
};
