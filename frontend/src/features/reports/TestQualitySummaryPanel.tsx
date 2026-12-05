import React from 'react';
import { Info } from 'lucide-react';
import { Card } from '../../components/common/Card';
import { MetricCard } from '../../components/common/MetricCard';
import { SectionHeader } from '../../components/common/PageHeader';
import type { ConsolidatedAnalysisReport } from '../../types/models';

export interface TestQualitySummaryPanelProps {
  report: ConsolidatedAnalysisReport;
}

export const TestQualitySummaryPanel: React.FC<TestQualitySummaryPanelProps> = ({ report }) => {
  const discovery = report.testDiscoverySummary;
  const cases = report.generatedTestCases;
  const completedExecs = report.executions.filter((e) => e.execution_status === 'completed');
  const totalPassed = completedExecs.reduce((s, e) => s + (e.summary?.passed ?? 0), 0);
  const totalFailed = completedExecs.reduce((s, e) => s + (e.summary?.failed ?? 0), 0);
  const flakyCount = report.flakyCandidates.filter(
    (c) => c.classification === 'POTENTIAL_FLAKY',
  ).length;

  return (
    <Card className="space-y-4">
      <SectionHeader
        title="Test Quality Summary"
        subtitle="Test discovery, generated test cases, execution outcomes, and flaky candidates."
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Discovered Tests"
          value={discovery ? discovery.total_discovered_tests : null}
          unavailable={!discovery}
          helperText={
            discovery
              ? discovery.measured_coverage_available
                ? 'Measured coverage available'
                : 'Measured coverage: UNKNOWN'
              : undefined
          }
        />
        <MetricCard
          label="Generated Test Cases"
          value={cases ? cases.total_test_cases : null}
          unavailable={!cases}
          helperText={
            cases
              ? `${cases.summary.human_review_required_count} require human review`
              : 'Not generated'
          }
        />
        <MetricCard
          label="Completed Executions"
          value={completedExecs.length}
          helperText={
            completedExecs.length > 0
              ? `${totalPassed} passed · ${totalFailed} failed`
              : 'No completed sandbox runs'
          }
        />
        <MetricCard
          label="Flaky Candidates"
          value={flakyCount}
          helperText="Candidates require human review (not confirmed defects)"
        />
      </div>

      <div className="flex items-start gap-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-300">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
        <span>
          Generated test cases are not executed unless explicitly approved and run in the Docker
          sandbox. Missing coverage data is reported as UNKNOWN rather than 0%.
        </span>
      </div>
    </Card>
  );
};
