<<<<<<< HEAD
# ChangeEcho AI (`changeecho-ai`)

ChangeEcho AI analyzes software repository changes, identifies potentially affected components, builds dependency graphs, uses AI agents to assess impact, recommends and generates regression tests, and produces evidence-backed reports.

## Architecture & Tech Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS (`frontend/`)
- **Backend:** Python, FastAPI, SQLAlchemy (SQLite), Python AST, NetworkX, replaceable LLM provider adapter (`backend/`)
- **Testing:** pytest (`backend/tests/`)
- **Execution Sandbox:** Isolated Docker-based runner (`sandbox/`)
- **Documentation:** Architecture & design notes (`docs/`)

## Prerequisites

- **Node.js** >= 20 and **npm** >= 10
- **Python** >= 3.11
- **Docker** & **Docker Compose** (optional, for containerized execution and sandbox runner)

## Environment Configuration

Copy `.env.example` to `.env` at the repository root and update values as needed:

```bash
cp .env.example .env
```

Never commit `.env` or real API keys. By default, `LLM_PROVIDER=mock` is configured for local development without external API keys.

### GitHub Private Repository Permissions

Public GitHub repositories are ingested without credentials. For private repositories, set `GITHUB_TOKEN` in `.env` using a Personal Access Token with read-only repository contents access:
- **Fine-grained PAT:** Select target repositories and grant **Contents: Read-only**.
- **Classic PAT:** Grant the `repo` scope.

## Local Installation & Startup

### 1. Backend (FastAPI)

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment:
- **Windows (PowerShell):** `.venv\Scripts\Activate.ps1`
- **macOS / Linux:** `source .venv/bin/activate`

Install dependencies and start the API server:

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Verify the health endpoint:
- `GET http://localhost:8000/api/v1/health`
- Interactive OpenAPI docs: `http://localhost:8000/docs`

Run backend tests:

```bash
pytest
```

### 2. Frontend (React + Vite + Tailwind CSS)

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser. Vite proxies `/api/*` requests to `http://localhost:8000` (configurable via `VITE_API_BASE_URL`).

## Docker Compose

Build and start the backend and frontend services:

```bash
docker compose up --build
```

Build the isolated sandbox runner image:

```bash
docker compose --profile sandbox build sandbox
```
=======
# ChangeEcho-AI
AI-powered code change impact analysis, risk assessment, dependency mapping, and intelligent test generation.
>>>>>>> 6e45880626f9f7d2dc5f18bc729ada7e9f82af19
