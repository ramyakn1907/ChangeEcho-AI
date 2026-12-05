import React from 'react';
import { Route, Routes } from 'react-router-dom';
import { AppLayout, type AppLayoutProps } from '../../components/layout/AppLayout';
import { AnalysisDetailPage } from '../../features/analysis/AnalysisDetailPage';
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
      <Route path="/analysis/:analysisId" element={<AnalysisOverviewPage />} />
      <Route path="/analysis/:analysisId/files" element={<AnalysisDetailPage section="files" />} />
      <Route path="/analysis/:analysisId/diff" element={<AnalysisDetailPage section="diff" />} />
      <Route path="/analysis/:analysisId/symbols" element={<AnalysisDetailPage section="symbols" />} />
      <Route path="/analysis/:analysisId/dependencies" element={<DependencyGraphPage />} />
      <Route path="/analysis/:analysisId/impact" element={<ImpactAnalysisPage />} />
      <Route path="/analysis/:analysisId/tests" element={<TestDiscoveryPage />} />
      <Route path="/analysis/:analysisId/executions" element={<TestExecutionPage />} />
      <Route path="/analysis/:analysisId/report" element={<AnalysisReportPage />} />
      <Route path="/analytics" element={<ExecutionAnalyticsPage />} />
      <Route path="/evidence" element={<EvidenceReportsPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Route>
  </Routes>
);
