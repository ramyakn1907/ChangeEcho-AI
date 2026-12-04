import React from 'react';
import { useParams } from 'react-router-dom';
import { Card } from '../../components/common/Card';
import { PageHeader } from '../../components/common/PageHeader';
import { EmptyState } from '../../components/feedback/FeedbackStates';

const ScopedPlaceholder: React.FC<{ title: string; description: string }> = ({
  title,
  description,
}) => {
  const { analysisId } = useParams();
  return (
    <div className="space-y-6">
      <PageHeader
        title={analysisId ? `${title} (Analysis #${analysisId})` : title}
        description={description}
      />
      <Card>
        <EmptyState
          title={`${title} workspace ready`}
          description="Select an analysis run or trigger this stage from the backend API to inspect live data."
        />
      </Card>
    </div>
  );
};

export const AnalysisOverviewPage: React.FC = () => (
  <ScopedPlaceholder
    title="Analysis Overview"
    description="Summary of diff changes, dependency graph, impact findings, and agent runs."
  />
);

export const DependencyGraphPage: React.FC = () => (
  <ScopedPlaceholder
    title="Dependency Graph"
    description="Interactive NetworkX module and symbol dependency visualization."
  />
);

export const ImpactAnalysisPage: React.FC = () => (
  <ScopedPlaceholder
    title="Impact Analysis"
    description="Direct and transitive blast radius, evidence confidence, and risk findings."
  />
);

export const TestDiscoveryPage: React.FC = () => (
  <ScopedPlaceholder
    title="Test Discovery & Prioritization"
    description="Discovered tests, coverage gaps, generated test code, and regression plans."
  />
);

export const TestExecutionPage: React.FC = () => (
  <ScopedPlaceholder
    title="Test Execution"
    description="Approved test execution batches, Docker sandbox status, and live logs."
  />
);

export const ExecutionAnalyticsPage: React.FC = () => (
  <ScopedPlaceholder
    title="Historical Execution Analytics"
    description="Pass-rate trends, reliability scores, flaky-test candidates, and regression patterns."
  />
);

export const EvidenceReportsPage: React.FC = () => (
  <ScopedPlaceholder
    title="Evidence & Reports"
    description="Traceable evidence records and intelligent execution analysis reports."
  />
);

export const NotFoundPage: React.FC = () => (
  <div className="space-y-6">
    <PageHeader title="Page Not Found" description="The requested route does not exist." />
    <Card>
      <EmptyState
        title="404 — Route not found"
        description="Use the sidebar navigation to return to the ChangeEcho AI dashboard."
      />
    </Card>
  </div>
);
