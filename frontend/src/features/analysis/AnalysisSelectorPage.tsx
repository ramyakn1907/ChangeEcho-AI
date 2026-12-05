import React from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Card } from '../../components/common/Card';
import { PageHeader } from '../../components/common/PageHeader';
import { AnalysisHistoryList } from './AnalysisHistoryList';

/** Analysis sub-pages reachable from the sidebar, keyed by route suffix. */
export const ANALYSIS_SECTIONS: Record<string, string> = {
  '': 'Analysis Overview',
  dependencies: 'Dependency Graph',
  impact: 'Impact Analysis',
  tests: 'Test Discovery',
  executions: 'Test Execution',
  report: 'Analysis Report',
};

/**
 * Shown when an analysis-scoped page is requested without an analysis ID. Lists real,
 * persisted analyses so navigation always uses an ID returned by the backend.
 */
export const AnalysisSelectorPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const requested = searchParams.get('section') ?? '';
  const section = requested in ANALYSIS_SECTIONS ? requested : '';
  const sectionLabel = ANALYSIS_SECTIONS[section];

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Select an Analysis — ${sectionLabel}`}
        description="Choose an existing analysis to open. Analyses are created from a repository with 'Analyze Changes'."
      />
      <Card>
        <AnalysisHistoryList
          sectionPath={section}
          emptyAction={
            <Link
              to="/repositories"
              className="inline-flex items-center rounded-lg bg-indigo-500 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-400"
            >
              Go to Repositories
            </Link>
          }
        />
      </Card>
    </div>
  );
};
