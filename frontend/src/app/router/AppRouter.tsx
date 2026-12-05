import React from 'react';
import { Route, Routes } from 'react-router-dom';
import { AppLayout, type AppLayoutProps } from '../../components/layout/AppLayout';
import { AnalysisDetailPage } from '../../features/analysis/AnalysisDetailPage';
import { AnalysisRouteGuard } from '../../features/analysis/AnalysisRouteGuard';
import { AnalysisSelectorPage } from '../../features/analysis/AnalysisSelectorPage';
import {
  AnalysisOverviewPage,
  AnalysisReportPage,
  DependencyGraphPage,
  EvidenceReportsPage,
  ExecutionAnalyticsPage,
  ImpactAnalysisPage,
  NotFoundPage,
  TestDiscoveryPage,
  TestExecutionPage,
} from '../../features/analysis/AnalysisPages';
import { OverviewPage } from '../../features/dashboard/OverviewPage';
import { RepositoriesPage } from '../../features/repositories/RepositoriesPage';
import { RepositoryDetailPage } from '../../features/repositories/RepositoryDetailPage';

export const AppRoutes: React.FC<AppLayoutProps> = (layoutProps) => (
  <Routes>
    <Route element={<AppLayout {...layoutProps} />}>
      <Route path="/" element={<OverviewPage />} />
      <Route path="/repositories" element={<RepositoriesPage />} />
      <Route path="/repositories/:repositoryId" element={<RepositoryDetailPage />} />
      <Route path="/analysis" element={<AnalysisSelectorPage />} />
      <Route path="/analysis/:analysisId" element={<AnalysisRouteGuard />}>
        <Route index element={<AnalysisOverviewPage />} />
        <Route path="files" element={<AnalysisDetailPage section="files" />} />
        <Route path="diff" element={<AnalysisDetailPage section="diff" />} />
        <Route path="symbols" element={<AnalysisDetailPage section="symbols" />} />
        <Route path="dependencies" element={<DependencyGraphPage />} />
        <Route path="impact" element={<ImpactAnalysisPage />} />
        <Route path="tests" element={<TestDiscoveryPage />} />
        <Route path="executions" element={<TestExecutionPage />} />
        <Route path="report" element={<AnalysisReportPage />} />
      </Route>
      <Route path="/analytics" element={<ExecutionAnalyticsPage />} />
      <Route path="/evidence" element={<EvidenceReportsPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Route>
  </Routes>
);
