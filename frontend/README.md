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

## Repository Analysis & Change Detection Workflow

1. Navigate to `/repositories` and open a repository (`/repositories/:repositoryId`).
2. Ensure ingestion has completed (`completed` status), then click **Analyze Changes**.
3. Configure supported options in the confirmation dialog:
   - GitHub repositories: `base_commit`, `target_commit`, `include_unchanged`
   - ZIP repositories: `baseline_repository_id`, `include_unchanged`
4. Submit to run `POST /api/v1/repositories/{repository_id}/analyze-changes` and automatically navigate to `/analysis/:analysisId`.
5. Inspect detected file changes, unified diffs, AST symbol changes, and aggregate statistics across the analysis tabs.

## Routes

- `/` — System Overview dashboard
- `/repositories` — Repository registration, ZIP upload, ingestion, and management
- `/repositories/:repositoryId` — Repository metadata, discovered files, and analysis trigger
- `/analysis/:analysisId` — Analysis overview & change statistics
- `/analysis/:analysisId/files` — Searchable/filterable changed files explorer
- `/analysis/:analysisId/diff` — Unified diff viewer with line numbers and warnings
- `/analysis/:analysisId/symbols` — AST changed symbols table with signature diffs

## Integrated Analysis Endpoints

- `POST /api/v1/repositories/{repository_id}/analyze-changes`
- `GET /api/v1/analyses/{analysis_id}/changes`
- `GET /api/v1/analyses/{analysis_id}/diff`
- `GET /api/v1/analyses/{analysis_id}/statistics`
- `GET /api/v1/analyses/{analysis_id}/status`
- `GET /api/v1/analyses/{analysis_id}/complete`
