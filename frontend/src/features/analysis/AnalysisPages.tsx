import React, { Suspense } from 'react';
import { Card } from '../../components/common/Card';
import { PageHeader } from '../../components/common/PageHeader';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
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

const LazyAnalysisReportPage = React.lazy(() =>
  import('../reports/AnalysisReportPage').then((m) => ({
    default: m.AnalysisReportPage,
  })),
);

const LazyEvidenceExplorerPage = React.lazy(() =>
  import('../evidence/EvidenceExplorerPage').then((m) => ({
    default: m.EvidenceExplorerPage,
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

export const AnalysisReportPage: React.FC = () => (
  <Suspense
    fallback={
      <Card>
        <SkeletonLoader lines={6} />
      </Card>
    }
  >
    <LazyAnalysisReportPage />
  </Suspense>
);

export const EvidenceReportsPage: React.FC = () => (
  <Suspense
    fallback={
      <Card>
        <SkeletonLoader lines={6} />
      </Card>
    }
  >
    <LazyEvidenceExplorerPage />
  </Suspense>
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
