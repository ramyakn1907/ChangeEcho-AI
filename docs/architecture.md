# ChangeEcho AI Architecture

ChangeEcho AI is organized as a modular monorepo with strict separation of concerns:

- `frontend/`: React + TypeScript + Vite + Tailwind CSS application shell and UI components.
- `backend/`: Python + FastAPI service handling API routing, AST parsing, NetworkX dependency graphs, replaceable LLM provider adapters, and SQLAlchemy persistence.
- `sandbox/`: Isolated Docker-based runner for executing regression and generated tests with network disabled and non-root privileges.
- `docs/`: Architecture and developer documentation.

## Core Data Flow (Planned)

1. **Repository Ingestion**: GitHub URL or ZIP archive is validated and staged.
2. **AST & Graph Engine**: Python AST parser extracts symbols and imports; NetworkX builds the dependency graph to identify affected components.
3. **AI Impact Assessment**: Replaceable LLM adapter evaluates change impact and recommends/generates regression tests.
4. **Isolated Execution**: `sandbox` container runs pytest against affected/generated tests.
5. **Evidence-Backed Reporting**: Results are persisted via SQLAlchemy and surfaced in the frontend dashboard.
