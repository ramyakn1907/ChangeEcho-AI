# ChangeEcho AI Frontend

React + TypeScript + Vite + Tailwind CSS dashboard for ChangeEcho AI.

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
