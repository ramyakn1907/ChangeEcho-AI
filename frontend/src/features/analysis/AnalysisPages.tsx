import React, { Suspense } from 'react';
import { useParams } from 'react-router-dom';
import { Card } from '../../components/common/Card';
import { PageHeader } from '../../components/common/PageHeader';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';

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

import { AnalysisDetailPage } from './AnalysisDetailPage';
import { ImpactAnalysisPage as LiveImpactAnalysisPage } from '../impact/ImpactAnalysisPage';
import { TestDiscoveryPage as LiveTestDiscoveryPage } from '../tests/TestDiscoveryPage';
import { TestExecutionPage as LiveTestExecutionPage } from '../execution/TestExecutionPage';

const LazyDependencyGraphPage = React.lazy(() =>
  import('./DependencyGraphPage').then((m) => ({ default: m.DependencyGraphPage })),
);

const LazyExecutionAnalyticsPage = React.lazy(() =>
  import('../analytics/ExecutionAnalyticsPage').then((m) => ({
    default: m.ExecutionAnalyticsPage,
  })),
);

export const AnalysisOverviewPage: React.FC = () => <AnalysisDetailPage section="overview" />;

export const DependencyGraphPage: React.FC = () => (
  <Suspense
    fallback={
      <Card>
        <SkeletonLoader lines={6} />
      </Card>
    }
  >
    <LazyDependencyGraphPage />
  </Suspense>
);

export const ImpactAnalysisPage: React.FC = () => <LiveImpactAnalysisPage />;

export const TestDiscoveryPage: React.FC = () => <LiveTestDiscoveryPage />;

export const TestExecutionPage: React.FC = () => <LiveTestExecutionPage />;

export const ExecutionAnalyticsPage: React.FC = () => (
  <Suspense
    fallback={
      <Card>
        <SkeletonLoader lines={6} />
      </Card>
    }
  >
    <LazyExecutionAnalyticsPage />
  </Suspense>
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
