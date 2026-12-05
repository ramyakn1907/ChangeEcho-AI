# ChangeEcho AI Frontend

React + TypeScript + Vite + Tailwind CSS dashboard for ChangeEcho AI.

## Local Full-Stack Integration & Smoke Test

1. Configure `.env` from `.env.example` (ensure `CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173` and `VITE_API_BASE_URL=http://127.0.0.1:8000`).
2. Start the FastAPI backend:
   ```powershell
   cd backend
   .\.venv\Scripts\Activate.ps1
   python -m uvicorn app.main:app --reload
   ```
3. Start the Vite frontend in another terminal:
   ```powershell
   cd frontend
   npm run dev
   ```
4. Verify in the browser (`http://localhost:5173`):
   - Overview health badge reports `ok`
   - `/repositories` loads and supports GitHub registration / ZIP upload
   - Analysis routes (`/analysis/:id`, `/dependencies`, `/impact`, `/tests`, `/executions`, `/report`), `/analytics`, and `/evidence` load without CORS or console errors
   - Stopping the backend triggers clean error states with retry buttons.

## Running the Frontend

```bash
cd frontend
npm install
npm run dev
```

By default the frontend expects the FastAPI backend at `http://localhost:8000` (configurable via `VITE_API_BASE_URL`).

## Test and Build Commands

```bash
# TypeScript strict check
.\node_modules\.bin\tsc.cmd -b

# Unit & component tests (Vitest + React Testing Library)
npm test

# Production build
npm run build
```

## New Dependencies

- `@xyflow/react`: Interactive node-and-edge graph canvas with zoom, pan, fit-to-view, minimap, and custom dark-themed node rendering.

## Repository Analysis & Change Detection Workflow

1. Navigate to `/repositories` and open a repository (`/repositories/:repositoryId`).
2. Ensure ingestion has completed (`completed` status), then click **Analyze Changes**.
3. Configure supported options in the confirmation dialog:
   - GitHub repositories: `base_commit`, `target_commit`, `include_unchanged`
   - ZIP repositories: `baseline_repository_id`, `include_unchanged`
4. Submit to run `POST /api/v1/repositories/{repository_id}/analyze-changes` and automatically navigate to `/analysis/:analysisId`.
5. Inspect detected file changes, unified diffs, AST symbol changes, and aggregate statistics across the analysis tabs.

## Dependency Graph Visualization Architecture

- `DependencyGraphPage` (`/analysis/:analysisId/dependencies`): Orchestrates graph loading, build/rebuild actions, search, node/relationship filtering, statistics, cycle inspection, and node details.
- `DependencyGraphCanvas`: Uses `@xyflow/react` with a deterministic tiered layout by `node_type`, legend, connected-edge highlighting, and a 250-node canvas cap notice for large graphs.
- `GraphNodeDetailsPanel`: Fetches node metadata, direct dependencies/dependents, and on-demand transitive traversals.
- `GraphStatisticsPanel` & `GraphCyclesPanel`: Render backend graph metrics and NetworkX-detected circular import cycles.

## Impact Analysis, Risk & Evidence Inspection Architecture

- `ImpactAnalysisPage` (`/analysis/:analysisId/impact`): Coordinates impact analysis, evidence quality assessment, deterministic risk scoring, and AI agent outputs (`dependency_impact`, `risk_assessment`).
- `ImpactScorePanel` & `ImpactFindingsPanel`: Display heuristic impact score distributions and searchable, filterable findings with client-side pagination.
- `ImpactFindingDetailsPanel`: Fetches finding detail, traced dependency path, and confirmed evidence records while highlighting low-confidence/unresolved findings requiring human review.
- `DependencyImpactPanel`: Visualizes `dependency_impact` agent blast radius, direct/transitive dependents, and `existing_impact_score` vs `priority_score`.
- `RiskAnalysisPanel` & `RiskAssessmentPanel`: Keep deterministic `RiskFinding` records clearly separated from `risk_assessment` agent reports, release blockers, and mitigations.
- `EvidenceQualityPanel`: Displays evidence strength distribution (`strong`, `moderate`, `weak`, `insufficient`, `conflicting`) and flagged evidence issues.

## Test Strategy, Discovery, Coverage & Regression Planning Architecture

- `TestDiscoveryPage` (`/analysis/:analysisId/tests`): Organizes Test Strategy, Test Discovery, Coverage Gaps, Test Prioritization, and Regression Planning into dedicated tabs with `TestIntelligenceSummary`.
- `TestStrategyPanel`: Displays prioritized test recommendations, heuristic priority explanations, and human-review indicators.
- `TestDiscoveryPanel` & `TestSourceMappingPanel`: Lists discovered repository tests (distinct from executed tests) and distinguishes direct AST/import mappings from naming-convention or unmapped tests.
- `CoverageGapPanel`: Displays backend coverage gap categories (`NO_TEST_FOUND`, `HIGH_RISK_UNTESTED`, `COVERAGE_UNKNOWN`, etc.) without treating missing coverage data as `0%`.
- `TestPrioritizationPanel` & `RegressionPlanPanel`: Displays backend priority scores and builds regression plans (`POST /api/v1/analyses/{analysis_id}/prioritize-tests`) as planning artifacts only, without auto-approving or executing tests.
- `TestCaseGenerationPanel` & `TestCaseDetailsPanel`: Lists generated test cases with preconditions, ordered steps, expected results, traceability, and human-review indicators.
- `TestCodeGenerationPanel` & `GeneratedCodeValidationPanel`: Displays generated pytest code as escaped read-only text (never executed in the browser), copy/download actions, syntax/static validation findings, and explicitly separates the 4 lifecycle states: **Code Generated**, **AST/Syntax Validated**, **Human Reviewed**, and **Executed**.

## Test Execution, Human Approval & Docker Readiness Architecture

- `TestExecutionPage` (`/analysis/:analysisId/executions`): Organizes **Approval**, **Execution Readiness**, **Configuration**, **Execution Monitor**, **Logs**, and **Results**.
- `ExecutionReadinessPanel`: Queries `GET /api/v1/health/sandbox` and disables Docker execution whenever `ready === false`, never falling back to host execution.
- `TestApprovalPanel`: Requires explicit user confirmation (`explicit_approval`) and human review acknowledgement (`review_acknowledged`) before queueing any generated test code.
- `ExecutionConfigurationPanel` & `ExecutionMonitorPanel`: Supports direct single-execution runs (`POST /api/v1/test-executions/{execution_id}/run`) and regression plan orchestrations (`SEQUENTIAL`, `PARALLEL`, `BATCHED`) with automatic polling only while non-terminal.
- `ExecutionLogsPanel` & `ExecutionResultsPanel`: Renders lifecycle logs, `stdout`/`stderr`, and test outcomes as escaped plain text.

## Historical Execution Analytics & Regression Intelligence Architecture

- `ExecutionAnalyticsPage` (`/analytics`, lazy-loaded): Organizes **Overview**, **Execution Trends**, **Flaky Tests**, **Regression Intelligence**, **Test Reliability**, and **Historical Comparison** with repository and time-window filters (`ALL_TIME`, `LAST_7_DAYS`, `LAST_30_DAYS`, `LAST_90_DAYS`, `CUSTOM`).
- `ExecutionAnalyticsDashboard` & `ExecutionTrendCharts`: Display pass/fail/skip metrics and duration statistics while keeping missing durations as `Unavailable` (never `0s`).
- `FlakyTestAnalysisPanel` & `TestReliabilityPanel`: Surface flaky-test candidates (requiring `min_observations`) and per-test reliability categories (`RELIABLE`, `MOSTLY_RELIABLE`, `UNSTABLE`, `INSUFFICIENT_DATA`).
- `RegressionIntelligencePanel` & `HistoricalComparisonPanel`: Display correlated regression patterns and repository-scoped historical comparisons (`POST /api/v1/repositories/{repository_id}/execution-analytics/compare`).
- **Bundle & Code Splitting**: `DependencyGraphPage` (`@xyflow/react`) and `ExecutionAnalyticsPage` are lazy-loaded via `React.lazy` + `Suspense` so React Flow is isolated to its own chunk and not loaded on unrelated routes.

## Consolidated Analysis Report & Evidence Explorer Architecture

- `AnalysisReportPage` (`/analysis/:analysisId/report`, lazy-loaded): Consolidates `ExecutiveSummaryPanel`, `ChangeSummaryPanel`, `RiskSummaryPanel`, `TestQualitySummaryPanel`, `AgentInsightsPanel`, `ReportEvidencePanel`, and `ReportMetadataPanel` using verified backend endpoints.
- **Client-Side Export**: Since no backend report export endpoint exists, `reportExport.ts` provides safe client-side **JSON** export and **HTML-escaped printable HTML** export (`escapeHtml`), never executing or injecting untrusted HTML.
- `EvidenceExplorerPage` (`/evidence`, lazy-loaded): Aggregates per-finding evidence records, evidence quality classifications (`strong`, `moderate`, `weak`, `insufficient`, `conflicting`), and `EvidenceIssue` warnings with source-type (`GIT_SOURCE_CODE`, `AZURE_DEVOPS`, `DOCUMENTATION`), confidence range, and search filters.

## Routes

- `/` — System Overview dashboard
- `/repositories` — Repository registration, ZIP upload, ingestion, and management
- `/repositories/:repositoryId` — Repository metadata, discovered files, and analysis trigger
- `/analysis/:analysisId` — Analysis overview & change statistics
- `/analysis/:analysisId/files` — Searchable/filterable changed files explorer
- `/analysis/:analysisId/diff` — Unified diff viewer with line numbers and warnings
- `/analysis/:analysisId/symbols` — AST changed symbols table with signature diffs
- `/analysis/:analysisId/dependencies` — Interactive dependency graph visualization
- `/analysis/:analysisId/impact` — Impact, dependency reasoning, risk & evidence analysis
- `/analysis/:analysisId/tests` — Test strategy, discovery, coverage gaps, prioritization & regression planning
- `/analysis/:analysisId/executions` — Human approval, Docker readiness, execution orchestration, logs & results
- `/analysis/:analysisId/report` — Consolidated analysis report & safe JSON/HTML export
- `/analytics` — Historical execution analytics, flaky tests, reliability & regression comparison
- `/evidence` — Evidence explorer, provenance, quality classifications & conflicts

## Integrated Endpoints

- `POST /api/v1/repositories/{repository_id}/analyze-changes`
- `GET /api/v1/analyses/{analysis_id}/changes`
- `GET /api/v1/analyses/{analysis_id}/diff`
- `GET /api/v1/analyses/{analysis_id}/statistics`
- `GET /api/v1/analyses/{analysis_id}/status`
- `GET /api/v1/analyses/{analysis_id}/complete`
- `POST /api/v1/analyses/{analysis_id}/build-graph`
- `GET /api/v1/analyses/{analysis_id}/graph`
- `GET /api/v1/analyses/{analysis_id}/graph/statistics`
- `GET /api/v1/analyses/{analysis_id}/graph/cycles`
- `GET /api/v1/analyses/{analysis_id}/graph/nodes/{node_id}`
- `GET /api/v1/analyses/{analysis_id}/graph/nodes/{node_id}/dependencies`
- `GET /api/v1/analyses/{analysis_id}/graph/nodes/{node_id}/dependents`
- `POST /api/v1/analyses/{analysis_id}/analyze-impact`
- `GET /api/v1/analyses/{analysis_id}/impact`
- `GET /api/v1/analyses/{analysis_id}/impact/statistics`
- `GET /api/v1/analyses/{analysis_id}/impact/{finding_id}`
- `GET /api/v1/analyses/{analysis_id}/impact/{finding_id}/evidence`
- `GET /api/v1/analyses/{analysis_id}/impact/{finding_id}/path`
- `GET /api/v1/analyses/{analysis_id}/dependency-impact`
- `POST /api/v1/analyses/{analysis_id}/assess-evidence`
- `GET /api/v1/analyses/{analysis_id}/evidence-quality`
- `GET /api/v1/analyses/{analysis_id}/evidence-issues`
- `POST /api/v1/analyses/{analysis_id}/analyze-risk`
- `GET /api/v1/analyses/{analysis_id}/risk`
- `GET /api/v1/analyses/{analysis_id}/risk/statistics`
- `GET /api/v1/analyses/{analysis_id}/risk/{finding_id}`
- `GET /api/v1/analyses/{analysis_id}/risk-assessment`
- `GET /api/v1/analyses/{analysis_id}/test-strategy`
- `GET /api/v1/analyses/{analysis_id}/generated-test-cases`
- `POST /api/v1/analyses/{analysis_id}/discover-tests`
- `GET /api/v1/analyses/{analysis_id}/discovered-tests`
- `GET /api/v1/analyses/{analysis_id}/test-mappings`
- `GET /api/v1/analyses/{analysis_id}/coverage-gaps`
- `GET /api/v1/analyses/{analysis_id}/test-discovery-summary`
- `POST /api/v1/analyses/{analysis_id}/prioritize-tests`
- `GET /api/v1/analyses/{analysis_id}/prioritized-tests`
- `GET /api/v1/analyses/{analysis_id}/regression-plans`
- `GET /api/v1/regression-plans/{plan_id}`
- `GET /api/v1/regression-plans/{plan_id}/selected-tests`
- `GET /api/v1/regression-plans/{plan_id}/excluded-tests`
- `POST /api/v1/analyses/{analysis_id}/agents/execute` (`test_case_generation`, `test_code_generation`)
- `GET /api/v1/analyses/{analysis_id}/generated-test-code`
- `GET /api/v1/analyses/{analysis_id}/generated-test-code/{code_id}`
- `GET /api/v1/health/sandbox`
- `POST /api/v1/analyses/{analysis_id}/test-executions`
- `GET /api/v1/analyses/{analysis_id}/test-executions`
- `GET /api/v1/test-executions/{execution_id}`
- `POST /api/v1/test-executions/{execution_id}/run`
- `POST /api/v1/test-executions/{execution_id}/cancel`
- `GET /api/v1/test-executions/{execution_id}/results`
- `POST /api/v1/regression-plans/{plan_id}/orchestrate`
- `POST /api/v1/orchestrations/{orchestration_id}/start`
- `GET /api/v1/orchestrations/{orchestration_id}/status`
- `POST /api/v1/orchestrations/{orchestration_id}/cancel`
- `POST /api/v1/orchestrations/{orchestration_id}/retry-failed`
- `GET /api/v1/analyses/{analysis_id}/orchestrations`
- `GET /api/v1/repositories/{repository_id}/execution-analytics`
- `POST /api/v1/analyses/{analysis_id}/execution-analytics`
- `GET /api/v1/analyses/{analysis_id}/execution-analytics`
- `GET /api/v1/execution-analytics/{report_id}`
- `GET /api/v1/repositories/{repository_id}/flaky-tests`
- `GET /api/v1/repositories/{repository_id}/regression-patterns`
- `GET /api/v1/repositories/{repository_id}/test-reliability`
- `GET /api/v1/repositories/{repository_id}/execution-trends`
- `POST /api/v1/repositories/{repository_id}/execution-analytics/compare`
- `GET /api/v1/analyses/{analysis_id}/agents`
- `GET /api/v1/analyses/{analysis_id}/impact/{finding_id}/evidence`
