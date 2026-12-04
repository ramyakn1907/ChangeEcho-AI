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

### ZIP Repository Upload

Upload a `.zip` source archive directly via `POST /api/v1/repositories/upload-zip`:

```bash
curl -X POST http://localhost:8000/api/v1/repositories/upload-zip \
  -F "name=my-zip-project" \
  -F "file=@/path/to/my-zip-project.zip"
```

**Supported formats & security restrictions:**
- Only valid `.zip` archives with verified ZIP magic bytes are accepted (empty or malformed files are rejected).
- All archive entries are inspected before extraction to block ZIP Slip (`../`), absolute/drive-letter paths, symbolic links, duplicate/conflicting paths, and excessive compression ratios (ZIP bombs).
- Configurable limits in `.env`: `MAX_ZIP_UPLOAD_SIZE_MB` (default `50`), `MAX_ZIP_ENTRIES` (default `5000`), `MAX_ZIP_EXTRACTED_SIZE_MB` (default `250`), `MAX_ZIP_COMPRESSION_RATIO` (default `100.0`), and `ZIP_INGESTION_WORKSPACE_DIR`.

### Change Detection & AST Diff Analysis

ChangeEcho AI compares repository versions at the file, line, and Python AST symbol levels:
- **GitHub diff workflow:** Clones the repository, verifies that `base_commit` (default `HEAD~1`) and `target_commit` (default `HEAD`) exist in Git history (failing explicitly on shallow clones missing history), computes unified diffs (`git diff --name-status -M`), and parses Python files with `ast`.
- **ZIP snapshot workflow:** Compares a baseline ZIP repository snapshot (`baseline_repository_id`) against a target ZIP repository snapshot by relative path, detecting added, modified, deleted, renamed, and unchanged files without requiring Git history.
- **AST capabilities:** Detects added/modified/deleted functions, async functions, methods, nested functions, classes, decorators, imports, and distinguishes signature changes from body-only changes without executing any source code.

**Endpoints:**
- `POST /api/v1/repositories/{repository_id}/analyze-changes`
- `GET /api/v1/analyses/{analysis_id}/changes`
- `GET /api/v1/analyses/{analysis_id}/diff`
- `GET /api/v1/analyses/{analysis_id}/statistics`

```bash
curl -X POST http://localhost:8000/api/v1/repositories/2/analyze-changes \
  -H "Content-Type: application/json" \
  -d '{"baseline_repository_id": 1}'
```

**Known limitations:**
- AST symbol-level diffing currently supports Python (`.py`) files only; other languages receive file/line-level diffs and a non-fatal unsupported-language note.
- GitHub shallow clones (`--depth 1`) only contain the latest commit unless a deeper history is available.

### Code Dependency Graph Engine

ChangeEcho AI builds a directed dependency graph (`networkx.MultiDiGraph`) over repository snapshots and persists nodes and edges per analysis:
- **Node types:** `Repository`, `File`, `Module`, `Class`, `Function`, `Method`, `Import`, `Symbol`.
- **Edge relationships:** `CONTAINS`, `IMPORTS`, `CALLS`, `INHERITS`, `REFERENCES`, `DEFINES` (each tracking `resolution_status`: `resolved`, `external`, or `unresolved`).
- **Circular dependency detection:** Identifies non-trivial strongly connected import cycles (`cycle_length > 1`).
- **Traversal & metrics:** Supports direct/transitive dependencies and dependents, depth bounds, relationship-type filtering, graph density, and connected component counts.

**Graph Endpoints:**
- `POST /api/v1/analyses/{analysis_id}/build-graph`
- `GET /api/v1/analyses/{analysis_id}/graph`
- `GET /api/v1/analyses/{analysis_id}/graph/statistics`
- `GET /api/v1/analyses/{analysis_id}/graph/cycles`
- `GET /api/v1/analyses/{analysis_id}/graph/nodes/{node_id}`
- `GET /api/v1/analyses/{analysis_id}/graph/nodes/{node_id}/dependencies`
- `GET /api/v1/analyses/{analysis_id}/graph/nodes/{node_id}/dependents`

**Language support & limitations:**
- **Python:** Full AST extraction (modules, classes, inheritance, functions/async functions, methods, nested functions, imports, calls, and references). Unresolved dynamic calls are preserved honestly as `unresolved` nodes/edges.
- **JavaScript/TypeScript:** File/module nodes and basic `import`/`require` extraction with an advisory warning.
- **Other languages:** File/module nodes with an unsupported-language warning.

### Evidence-Based Code Impact Analysis

ChangeEcho AI traces how file and AST symbol changes propagate through the persisted NetworkX dependency graph:
- **Direct vs. Indirect vs. Unresolved:** 1-hop dependents are classified as `direct`, multi-hop dependents as `indirect`, and dynamic/unverified edges as `unresolved`.
- **Impact paths:** Every finding records the exact graph path (e.g., `payment.process_payment -> order.create_order -> checkout.submit_order`), relationship types, and source files.
- **Deterministic scoring (0–100):** Combines relationship weight (`CALLS`: 45, `INHERITS`: 42, `IMPORTS`: 32, `REFERENCES`: 25), changed symbol type weight, signature-change bonus (+7), distance decay, multi-path bonus (capped at +10), circular-dependency bonus (+8), and resolution multiplier (`resolved`: 1.0, `external`: 0.75, `unresolved`: 0.55).
- **Severity thresholds:** `CRITICAL` (>= 80 and `resolved`), `HIGH` (>= 60), `MEDIUM` (>= 40), `LOW` (>= 20), `INFORMATIONAL` (< 20).
- **Evidence traceability:** Each `ImpactFinding` persists linked `EvidenceRecord` rows referencing changed files, symbols, line ranges, and graph paths.

**Impact Endpoints:**
- `POST /api/v1/analyses/{analysis_id}/analyze-impact`
- `GET /api/v1/analyses/{analysis_id}/impact`
- `GET /api/v1/analyses/{analysis_id}/impact/statistics`
- `GET /api/v1/analyses/{analysis_id}/impact/{finding_id}`
- `GET /api/v1/analyses/{analysis_id}/impact/{finding_id}/evidence`
- `GET /api/v1/analyses/{analysis_id}/impact/{finding_id}/path`

**Known limitations:**
- Requires both change analysis (`analyze-changes`) and dependency graph construction (`build-graph`) to be completed beforehand.
- Dynamic/runtime dispatch and non-Python call graphs are marked `unresolved` rather than inferred.

### Evidence Quality Assessment & Risk Analysis

ChangeEcho AI evaluates the reliability of supporting evidence separately from impact severity and computes deterministic risk scores:
- **Evidence classification:** `STRONG` (>= 80), `MODERATE` (>= 55), `WEAK` (>= 30), `INSUFFICIENT` (< 30 or no unique support), and `CONFLICTING` (contradictory statuses/relationships). Duplicate records are excluded from independent support.
- **Confidence formula (`0–100`):** Combines relationship resolution (`30` resolved / `15` external / `5` unresolved), complete path (`25`), changed symbol (`15`), source file (`15`), valid line range (`10`), and finding relevance (`5`), minus penalties for missing/invalid items (`-5` each, max `-20`) and conflicts (`-30`).
- **Risk score formula (`0–100`):** `impact_score * 0.55 + sum(risk_factor_weights) + evidence_confidence * 0.10`, clamped to `[0, 100]` (deterministic exposure metric, not a calibrated probability).
- **Risk thresholds:** `CRITICAL` (>= 80), `HIGH` (>= 60), `MEDIUM` (>= 40), `LOW` (>= 20), `INFORMATIONAL` (< 20). High-impact findings with low evidence confidence retain their risk classification alongside an explicit low-confidence warning.

**Evidence & Risk Endpoints:**
- `POST /api/v1/analyses/{analysis_id}/assess-evidence`
- `GET /api/v1/analyses/{analysis_id}/evidence-quality`
- `GET /api/v1/analyses/{analysis_id}/evidence-issues`
- `POST /api/v1/analyses/{analysis_id}/analyze-risk`
- `GET /api/v1/analyses/{analysis_id}/risk`
- `GET /api/v1/analyses/{analysis_id}/risk/statistics`
- `GET /api/v1/analyses/{analysis_id}/risk/{finding_id}`

### Analysis Orchestration Engine

The centralized orchestration engine coordinates all 7 deterministic pipeline stages in sequence using FastAPI `BackgroundTasks` with isolated per-task SQLAlchemy sessions:

1. `validate_readiness`
2. `diff_analysis`
3. `dependency_graph`
4. `impact_analysis`
5. `evidence_assessment`
6. `risk_analysis`
7. `generate_report`

**Orchestration Endpoints:**
- `POST /api/v1/repositories/{repository_id}/run-analysis` (`202 Accepted`) — Starts the pipeline.
- `GET /api/v1/analyses/{analysis_id}/status` — Returns overall status (`pending`, `running`, `completed`, `partially_completed`, `failed`), current stage, progress percentage, stage breakdown, and warnings.
- `GET /api/v1/analyses/{analysis_id}/complete` — Returns consolidated diff, graph, impact, evidence, risk, and persisted `AnalysisReport` data.
- `POST /api/v1/analyses/{analysis_id}/retry` (`202 Accepted`) — Resumes a `failed` or `partially_completed` analysis from its first incomplete stage while preserving already-completed stages.

```bash
curl -X POST http://localhost:8000/api/v1/repositories/2/run-analysis \
  -H "Content-Type: application/json" \
  -d '{"baseline_repository_id": 1}'
```

**Failure & retry behavior:**
- Concurrent runs on the same repository or active analysis are rejected with `409 Conflict`.
- If a stage fails after earlier analysis stages completed, the pipeline is marked `partially_completed` and preserves completed results; otherwise it is marked `failed`.
- Execution runs in-process via FastAPI `BackgroundTasks` (no Celery/Redis required for initial deployment); long-running tasks do not survive server restarts.

### AI Multi-Agent Framework Foundation

ChangeEcho AI provides a reusable, vendor-neutral multi-agent framework under `backend/app/agents/` and `backend/app/services/agent_execution_service.py`:
- **`BaseAgent`:** Abstract async interface (`execute(context, task_input, config) -> AgentResult`) with `agent_name`, `agent_description`, `agent_version`, `supported_task_types`, and `invoke_llm()` using `LLMProvider` (`MockLLMProvider` by default).
- **`AnalysisContext`:** Session-free, JSON-serializable shared context holding repository metadata, diffs, symbols, graph summary, impact/risk findings, evidence, and previous agent results (prevents silent result overwrites).
- **`AgentRegistry`:** Validates and indexes agents by unique name and supports task-type filtering.
- **`AgentOrchestrator`:** Executes agents sequentially or in bounded parallel (`max_concurrency` via `asyncio.Semaphore`), enforces per-agent timeouts, respects `depends_on` ordering, and applies `stop_on_failure` or continue-on-failure policies.

**Agent Endpoints:**
- `GET /api/v1/agents`
- `GET /api/v1/agents/{agent_name}`
- `GET /api/v1/analyses/{analysis_id}/agents`
- `POST /api/v1/analyses/{analysis_id}/agents/execute`

```bash
curl -X POST http://localhost:8000/api/v1/analyses/1/agents/execute \
  -H "Content-Type: application/json" \
  -d '{
    "requests": [{"agent_name": "context_diagnostic", "task_input": {"task_type": "diagnostic_summary"}}],
    "policy": {"sequential": true, "stop_on_failure": true, "timeout_seconds": 30.0, "max_concurrency": 3}
  }'
```

### Change Understanding Agent

The `change_understanding` agent (`v1.0.0`) analyzes changed files, AST symbols, diffs, dependency impact findings, and evidence records to explain what changed and its potential behavioral implications:
- **Supported task types:** `change_understanding`, `change_summary`, `behavioral_analysis`.
- **LLM & deterministic fallback:** Invokes the configured `LLMProvider` with bounded, secret-free context. When `MockLLMProvider` is active or the LLM times out / returns malformed output, it falls back to deterministic rule-based conclusions (`analysis_mode="deterministic_fallback"`).
- **Evidence grounding:** Every conclusion cites persisted `changed_file`, `changed_symbol`, or `evidence_record` references without inventing line numbers or IDs.
- **Retrieval endpoint:** `GET /api/v1/analyses/{analysis_id}/change-understanding` (supports `limit` and `offset` pagination).

```bash
curl -X POST http://localhost:8000/api/v1/analyses/1/agents/execute \
  -H "Content-Type: application/json" \
  -d '{
    "requests": [{
      "agent_name": "change_understanding",
      "task_input": {
        "task_type": "change_understanding",
        "parameters": {"analysis_depth": "standard", "include_evidence": true}
      }
    }]
  }'
```

### Risk Assessment Agent

The `risk_assessment` agent (`v1.0.0`) interprets existing deterministic risk scores, impact findings, evidence quality, Change Understanding output, and Dependency Impact output without overwriting persisted `ImpactFinding.risk_score` or `risk_level` fields:
- **Supported task types:** `risk_assessment`, `release_risk_analysis`, `risk_mitigation`.
- **Risk categories:** `REGRESSION`, `DEPENDENCY`, `DATA_INTEGRITY`, `SECURITY`, `PERFORMANCE`, `INTEGRATION`, `TEST_COVERAGE`, `EVIDENCE_QUALITY`, `RELEASE_READINESS`.
- **Evidence traceability & LLM validation:** Every risk item references persisted finding/evidence/risk IDs; LLM responses referencing unknown files or finding IDs are rejected in favor of `deterministic_fallback`.
- **Retrieval endpoint:** `GET /api/v1/analyses/{analysis_id}/risk-assessment` (supports `severity`, `risk_category`, `confidence`, `human_review_required`, `limit`, and `offset`).

### Test Strategy Agent

The `test_strategy` agent (`v1.0.0`) converts changed files, symbols, dependency paths, impact findings, and risk assessments into prioritized test recommendations, concrete scenarios, and coverage gap analyses (without executing tests):
- **Supported task types:** `test_strategy`, `regression_test_planning`, `test_coverage_analysis`.
- **Supported test types:** `UNIT`, `INTEGRATION`, `REGRESSION`, `API`, `DATABASE`, `CONTRACT`, `SECURITY`, `PERFORMANCE`, `END_TO_END`, `MANUAL_REVIEW`.
- **Prioritization formula (`0–100`):** `impact_score * 0.45 + risk_score * 0.30 + distance_weight + evidence_confidence * 0.15` (`CRITICAL >= 80`, `HIGH >= 60`, `MEDIUM >= 40`, `LOW < 40`).
- **Coverage gap classifications:** `confirmed_coverage_gap`, `potential_coverage_gap`, `unknown_coverage_status`.
- **Retrieval endpoint:** `GET /api/v1/analyses/{analysis_id}/test-strategy` (supports `priority`, `test_type`, `human_review_required`, `gap_status`, `limit`, and `offset`).

### Test Case Generation Agent

The `test_case_generation` agent (`v1.0.0`) converts Test Strategy recommendations into structured, reviewable test cases (without executing tests):
- **Supported task types:** `test_case_generation`, `regression_test_case_generation`, `api_test_case_generation`, `integration_test_case_generation`.
- **Supported categories:** `POSITIVE`, `NEGATIVE`, `BOUNDARY`, `REGRESSION`, `INTEGRATION`, `API`, `DATABASE`, `SECURITY`, `MANUAL_INVESTIGATION`.
- **Quality validation & deduplication:** Validates every referenced file, symbol, recommendation ID, finding ID, and risk ID against `AnalysisContext`; consolidates duplicates while preserving all supporting references; flags incomplete cases for human review.
- **Persistence:** Persists generated test cases into `test_suggestions` (`source_agent="test_case_generation"`) without overwriting manual suggestions or `TestExecution` results.
- **Retrieval endpoint:** `GET /api/v1/analyses/{analysis_id}/generated-test-cases` (supports `test_category`, `priority`, `human_review_required`, `generation_mode`, `limit`, and `offset`).

### Test Code Generation Agent (`test_code_generation`)

- **Purpose:** Converts persisted generated test cases (`test_case_generation`) into reviewable, AST-validated `pytest` test code artifacts (and clearly marked review templates when implementation details are missing).
- **Language & Framework:** Python (`python`) with `pytest`.
- **Static & AST Validation:** Every generated artifact is parsed with Python `ast.parse` (never executed) to verify syntax, extract `def test_*` functions, imports, and fixtures, and reject unsafe calls or imports (`eval`, `exec`, `compile`, `__import__`, `subprocess`, `os.system`, `shutil.rmtree`, `socket`, `requests`, `httpx`, `os.getenv`).
- **Unsafe / Hallucinated LLM Fallback:** LLM code overrides that fail AST syntax, trigger safety rules, or reference ungrounded files/test case IDs are rejected with warnings and fall back to deterministic validated artifacts.
- **Persistence & Non-Destructive Guarantees:** Persists `GeneratedTestCodeRecord` rows (`generated_test_codes`) linked to `AgentExecution` without overwriting manual `TestSuggestion` rows or existing `TestExecution`/`TestResult` records.
- **Retrieval endpoints:**
  - `GET /api/v1/analyses/{analysis_id}/generated-test-code` (supports `language`, `framework`, `validation_status`, `generation_mode`, `human_review_required`, `limit`, and `offset`).
  - `GET /api/v1/analyses/{analysis_id}/generated-test-code/{code_id}` (returns a single generated test code artifact).
- **Limitations:** Generated code is statically AST-validated only and is never automatically executed; templates missing concrete module signatures require human completion before running in CI.

## Test Execution Engine Foundation

ChangeEcho AI provides a controlled Test Execution Engine foundation that validates, approves, queues, and tracks generated test execution requests without executing generated code directly.

- **Explicit Approval Workflow:**
  - Generated code existence never implies execution approval.
  - Execution requests require `explicit_approval=true` and a non-empty `approved_by` identity.
  - Artifacts flagged `human_review_required=true` or `needs_review` additionally require `review_acknowledged=true`.
  - Ownership, AST syntax/safety, language/framework (`python`/`pytest`), timeout (`5..600s`), `max_test_count` (`1..200`), and duplicate active request checks are enforced before queueing.
- **Execution Lifecycle & State Transitions:**
  - `PENDING` -> `APPROVED` | `REJECTED` | `CANCELLED`
  - `APPROVED` -> `QUEUED`
  - `QUEUED` -> `PREPARING` | `CANCELLED`
  - `PREPARING` -> `RUNNING` | `FAILED` | `TIMED_OUT`
  - `RUNNING` -> `COMPLETED` | `FAILED` | `CANCELLED` | `TIMED_OUT`
- **API Endpoints:**
  - `POST /api/v1/analyses/{analysis_id}/test-executions` — validate approval/safety and queue a test execution request.
  - `GET /api/v1/analyses/{analysis_id}/test-executions` — retrieve execution history with `status`, `limit`, and `offset` filters.
  - `GET /api/v1/test-executions/{execution_id}` — retrieve execution lifecycle details.
  - `POST /api/v1/test-executions/{execution_id}/cancel` — cancel an eligible `pending` or `queued` execution.
  - `GET /api/v1/test-executions/{execution_id}/results` — retrieve persisted `TestResult` items and lifecycle logs.
- **Current Limitations & Future Docker Sandbox Integration:**
  - By default, `SANDBOX_ENABLED=false` so execution requests remain in `preparation_only` mode (`queued`) without running code.
  - When `SANDBOX_ENABLED=true`, approved and queued requests can be executed inside isolated Docker containers via `POST /api/v1/test-executions/{execution_id}/run`.

## Docker Sandbox Execution Engine

ChangeEcho AI integrates a restricted Docker-based execution runner (`app/sandbox/`) for explicitly approved, AST-validated Python `pytest` artifacts. **Generated test code is never executed on the FastAPI host machine.**

- **Architecture:**
  - `app/sandbox/config.py` — Loads bounded sandbox configuration strictly from `Settings` (never from API request payloads).
  - `app/sandbox/workspace_manager.py` — Creates isolated temporary workspaces containing only approved artifacts for the target `analysis_id`, enforcing safe filenames, symlink rejection, and file/workspace size caps.
  - `app/sandbox/docker_runner.py` — Runs the fixed command `python -m pytest -q --tb=short /workspace/tests` inside a restricted container, capturing bounded stdout/stderr and enforcing timeouts and container cleanup.
  - `app/sandbox/execution_engine.py` — Coordinates pre-execution AST revalidation, `QUEUED -> PREPARING -> RUNNING -> COMPLETED | FAILED | TIMED_OUT | CANCELLED` transitions, conservative pytest result parsing, and cleanup.
  - `app/sandbox/health.py` — Readiness check (`GET /api/v1/health/sandbox`) verifying configuration, Docker daemon connectivity, and local image availability without auto-pulling images.
- **Container Security Restrictions:**
  - `network_mode="none"` (no outbound or host networking)
  - `read_only=True` root filesystem with bounded `tmpfs` for `/tmp` and `/workspace`
  - `cap_drop=["ALL"]`, `security_opt=["no-new-privileges:true"]`, `privileged=False`
  - Non-root container user (`SANDBOX_USER=65534:65534`)
  - `mem_limit`, `nano_cpus`, and `pids_limit` enforcement
  - No host bind mounts, no Docker socket mount, and no host environment variables or secrets passed to the container
- **Configuration Variables (`.env.example`):**
  - `SANDBOX_ENABLED` (default `false`), `SANDBOX_IMAGE` (`changeecho-sandbox:latest`), `SANDBOX_TIMEOUT_SECONDS` (`60`), `SANDBOX_MAX_TIMEOUT_SECONDS` (`300`), `SANDBOX_MEMORY_LIMIT` (`512m`), `SANDBOX_CPU_LIMIT` (`1.0`), `SANDBOX_PID_LIMIT` (`64`), `SANDBOX_MAX_ARTIFACT_BYTES` (`65536`), `SANDBOX_MAX_WORKSPACE_BYTES` (`524288`), `SANDBOX_MAX_OUTPUT_BYTES` (`65536`), `SANDBOX_USER` (`65534:65534`), `SANDBOX_TMPFS_SIZE` (`64m`), `SANDBOX_CLEANUP_CONTAINERS` (`true`), `DOCKER_BASE_URL` (optional).
- **Preparing the Local Sandbox Image & Running:**
  1. Build or tag a minimal Python + pytest image locally as `changeecho-sandbox:latest` (e.g., `python:3.12-slim` with `pytest` installed and a non-root user).
  2. Set `SANDBOX_ENABLED=true` in `.env` and verify readiness via `GET /api/v1/health/sandbox`.
  3. Create & approve an execution via `POST /api/v1/analyses/{analysis_id}/test-executions`, trigger execution via `POST /api/v1/test-executions/{execution_id}/run`, and inspect logs/results via `GET /api/v1/test-executions/{execution_id}/results`.
- **Security & Operational Limitations:**
  - Actual isolation depends on the Docker daemon, host kernel, image trustworthiness, and deployment configuration. Docker alone is not an absolute security boundary.
  - API authentication/authorization is not yet implemented; production deployments should place these endpoints behind authenticated access controls.
  - Automated unit tests use mocked Docker clients and do not require a running Docker daemon.

## Execution Results Analysis & Intelligent Test Reporting Agent (`execution_results`)

The final agent in the ChangeEcho AI pipeline (`execution_results`, version `1.0.0`) interprets persisted Docker sandbox execution records, classifies failures, correlates them with changed components and dependency impact findings, and generates evidence-grounded reports (`AnalysisReport` with `report_type="execution_analysis"`).

- **Supported Failure Categories:** `ASSERTION_FAILURE`, `IMPORT_ERROR`, `FIXTURE_ERROR`, `SETUP_ERROR`, `TEARDOWN_ERROR`, `TIMEOUT`, `ENVIRONMENT_ERROR`, `DEPENDENCY_ERROR`, `SYNTAX_ERROR`, `COLLECTION_ERROR`, `UNKNOWN`.
- **Change Correlation & Confidence Model:**
  - Matches failure context and generated test artifacts against `ChangedFile`, `ChangedSymbol`, `ImpactFinding` dependency paths, and `RiskFinding`.
  - Assigns confidence levels (`HIGH`, `MEDIUM`, `LOW`, `INSUFFICIENT`) grounded in direct or dependency evidence — correlation is never presented as confirmed causality.
- **Evidence & Human Review Policy:**
  - Distinguishes `confirmed_execution_fact`, `direct_code_evidence`, `dependency_association`, `inferred_hypothesis`, and `insufficient_evidence`.
  - Every `RootCauseHypothesis` carries `confirmed_root_cause=False` and `human_review_required=True`.
- **Deterministic Fallback:** When the LLM provider is unavailable, times out, returns malformed JSON, or references ungrounded files/failure IDs/hypothesis IDs, the agent falls back to `deterministic_fallback` without altering raw execution logs.
- **API Endpoints:**
  - `POST /api/v1/test-executions/{execution_id}/analyze` — Run `execution_results` analysis and persist an `ExecutionReport`.
  - `GET /api/v1/test-executions/{execution_id}/analysis` — Retrieve the latest `ExecutionReport` for an execution.
  - `GET /api/v1/analyses/{analysis_id}/execution-reports` — List paginated execution reports for an analysis.
  - `GET /api/v1/execution-reports/{report_id}` — Retrieve a complete report.
  - `GET /api/v1/execution-reports/{report_id}/failures` — Retrieve failure analyses and classifications.
  - `GET /api/v1/execution-reports/{report_id}/recommendations` — Retrieve actionable recommendations.
- **Known Limitations:** Root cause hypotheses are inferred from available logs and static change/impact evidence; truncated or unparsed pytest output marks `parsing_uncertain=true` and requires manual log inspection.

## Advanced Test Discovery & Coverage Gap Detection Agent (`test_discovery`)

Discovers existing tests inside ingested repositories without executing repository code, maps them to application source files and symbols, integrates execution history, and identifies coverage gaps.

- **Supported Frameworks & Languages:**
  - **Python (AST-verified):** `pytest` (`test_*` functions/classes, `@pytest.fixture` identification) and `unittest` (`unittest.TestCase` subclasses and `test_*` methods).
  - **JavaScript / TypeScript (pattern-based):** `jest`, `vitest`, and `playwright` (`*.test.*`, `*.spec.*`).
  - **Other languages (conservative pattern-only):** Java, Go, Rust, Ruby, C#, PHP filename/directory patterns (`framework="pattern_only"`, `ast_verified=false`).
- **Source-to-Test Mapping Methods:** `DIRECT_IMPORT`, `SYMBOL_REFERENCE`, `GRAPH_RELATIONSHIP`, `NAMING_CONVENTION`, and `UNKNOWN` (unmapped tests are retained without fabricating links).
- **Coverage Gap Categories:** `NO_TEST_FOUND`, `SYMBOL_NOT_COVERED`, `HIGH_RISK_UNTESTED`, `INDIRECT_TEST_COVERAGE`, `EXECUTION_NOT_VERIFIED`, `LOW_MEASURED_COVERAGE`, and `COVERAGE_UNKNOWN`.
- **Measured vs. Inferred Coverage:** When no actual coverage report has been ingested, `measured_coverage_available` is `false` and coverage is reported as `UNKNOWN` (never `0%`). Discovered tests are clearly separated from generated tests.
- **Execution History Integration:** Associates persisted `TestExecution` and `TestResult` outcomes (`never_executed`, `passed`, `failed`, `skipped`, `unknown`) read-only without modifying execution records.
- **API Endpoints:**
  - `POST /api/v1/analyses/{analysis_id}/discover-tests`
  - `GET /api/v1/analyses/{analysis_id}/discovered-tests` (filters: `framework`, `language`, `discovery_method`, `limit`, `offset`)
  - `GET /api/v1/analyses/{analysis_id}/test-mappings` (`limit`, `offset`)
  - `GET /api/v1/analyses/{analysis_id}/coverage-gaps` (filters: `category`, `priority`, `limit`, `offset`)
  - `GET /api/v1/analyses/{analysis_id}/test-discovery-summary`
- **Known Limitations:** Static discovery cannot verify runtime test pass/fail or branch coverage; no discovered test in the analyzed snapshot does not prove tests do not exist externally.

## Test Prioritization & Intelligent Regression Selection Agent (`test_prioritization`)

Prioritizes discovered, generated, and manual tests using evidence-backed impact, risk, dependency paths, and execution history, and produces an explainable regression selection plan without executing tests.

- **Deterministic Scoring Model (0–100, no double counting):**
  - Directly tests a changed file: `+25`
  - Directly tests a changed symbol: `+20`
  - Covers an impacted component: up to `+20` (`HIGH`/`CRITICAL`: `+20`, `MEDIUM`: `+10`, `LOW`: `+5`)
  - Covers a risk-assessed component: up to `+15` (`HIGH`/`CRITICAL`: `+15`, `MEDIUM`: `+8`, `LOW`: `+4`)
  - Dependency graph path / distance relation: `+10`
  - Previously failed relevant test: `+10`; recently passed relevant test: `+5`
  - Weak/indirect source mapping penalty: `-10` (floored at `1.0`)
  - Unmapped tests receive `0.0` (`NOT_SELECTED`) and are never falsely assigned change relevance.
- **Priority Categories:** `CRITICAL` (`80–100`), `HIGH` (`60–79`), `MEDIUM` (`40–59`), `LOW` (`1–39`), `NOT_SELECTED` (`0` / no defensible relation).
- **Regression Selection Modes:** `TARGETED`, `IMPACT_BASED`, `RISK_BASED`, `FULL_REGRESSION`, `CUSTOM`.
- **Execution Budget & Constraints:** `max_tests`, `max_estimated_duration_seconds`, `min_priority_category`, `include_frameworks`, `exclude_frameworks`, `include_paths`, `exclude_paths`, `include_previously_failing`, `include_generated`, and `include_manual` (manual tests excluded unless explicitly requested). Excluded tests are returned with explicit reasons.
- **Explainability & Evidence Traceability:** Every prioritized test includes `selection_reasons`, `evidence_references`, `dependency_paths`, `evidence_strength`, and `estimated_duration_seconds` (`null` when no historical duration exists).
- **API Endpoints:**
  - `POST /api/v1/analyses/{analysis_id}/prioritize-tests`
  - `GET /api/v1/analyses/{analysis_id}/prioritized-tests` (filters: `category`, `framework`, `limit`, `offset`)
  - `GET /api/v1/analyses/{analysis_id}/regression-plans` (`limit`, `offset`)
  - `GET /api/v1/regression-plans/{plan_id}`
  - `GET /api/v1/regression-plans/{plan_id}/selected-tests` (`limit`, `offset`)
  - `GET /api/v1/regression-plans/{plan_id}/excluded-tests` (`limit`, `offset`)
- **Known Limitations:** Prioritization does not execute tests; estimated execution duration is `null` when historical `TestResult.duration` records are absent.

## Test Execution Orchestration & Parallel Execution Management

Coordinates approved regression plans into controlled execution batches using `ExecutionApprovalService`, `TestExecutionService`, and `SandboxExecutionEngine`. **Selecting a regression plan never automatically authorizes test execution.**

- **Execution Modes:** `SEQUENTIAL` (1 test per batch), `PARALLEL` (grouped by `max_concurrency`, max 8), `BATCHED` (configurable `batch_size`, optional `concurrent_within_batch`).
- **Approval & Integrity Validation:**
  - Every test requires an explicit `TestApprovalGrant` (`explicit_approval=true`, non-empty `approved_by`, `review_acknowledged=true` when flagged).
  - Verifies `expected_code_sha256` (blocks code changed after approval) and re-runs AST syntax/safety validation.
  - Verifies Docker sandbox readiness (`check_sandbox_readiness`) before starting execution.
- **Controlled Concurrency & Isolation:** Uses bounded `ThreadPoolExecutor` workers where each worker opens an independent SQLAlchemy session and an isolated temporary workspace via `SandboxWorkspaceManager`.
- **Retry Policies:** `NONE`, `RETRY_FAILED`, and `RETRY_TRANSIENT_ONLY` (bounded by `max_retries`, never retrying cancelled, approval, safety, or invalid-code failures; links retries via `parent_execution_id` without overwriting original history).
- **Cancellation & Progress:** Idempotent cancellation stops pending batches, cancels eligible executions, cleans up workspaces, and preserves completed results. Progress percentages are computed strictly from persisted `TestExecution` records.
- **API Endpoints:**
  - `POST /api/v1/regression-plans/{plan_id}/orchestrate`
  - `POST /api/v1/orchestrations/{orchestration_id}/start`
  - `GET /api/v1/orchestrations/{orchestration_id}`
  - `GET /api/v1/orchestrations/{orchestration_id}/status`
  - `GET /api/v1/orchestrations/{orchestration_id}/batches`
  - `POST /api/v1/orchestrations/{orchestration_id}/cancel`
  - `POST /api/v1/orchestrations/{orchestration_id}/retry-failed`
  - `GET /api/v1/analyses/{analysis_id}/orchestrations`
- **Known Limitations:** Real execution requires Docker daemon readiness (`SANDBOX_ENABLED=true` and local sandbox image present); automated tests use mocked Docker clients.

### Dependency & Impact Reasoning Agent

The `dependency_impact` agent (`v1.0.0`) traces direct and transitive downstream dependents over the persisted NetworkX dependency graph, computes deduplicated blast-radius metrics, and prioritizes exposed components:
- **Supported task types:** `dependency_analysis`, `impact_reasoning`, `blast_radius_analysis`.
- **Direct vs. transitive reasoning:** 1-hop incoming dependency edges (`CALLS`, `INHERITS`, `IMPORTS`, `REFERENCES`) are classified as `direct`; multi-hop reachable nodes (cycle-safe BFS up to `traversal_depth`) are `transitive`; unresolved edges are tracked separately.
- **Blast-radius calculation:** Counts unique impacted `node_id`s, files, symbols, and relationship types without double-counting nodes reachable via multiple paths.
- **Prioritization:** Preserves existing `ImpactFinding.impact_score` values and ranks components deterministically using impact score, path length, distinct paths count, evidence confidence, and resolution status.
- **Retrieval endpoint:** `GET /api/v1/analyses/{analysis_id}/dependency-impact` (supports `limit` and `offset` pagination).

```bash
curl -X POST http://localhost:8000/api/v1/analyses/1/agents/execute \
  -H "Content-Type: application/json" \
  -d '{
    "requests": [{
      "agent_name": "dependency_impact",
      "task_input": {
        "task_type": "blast_radius_analysis",
        "parameters": {"traversal_depth": 3, "include_direct": true, "include_transitive": true}
      }
    }]
  }'
```

### Risk Assessment Agent

The `risk_assessment` agent (`v1.0.0`) interprets existing deterministic risk scores, impact findings, evidence quality, Change Understanding output, and Dependency Impact output without overwriting persisted `ImpactFinding.risk_score` or `risk_level` fields:
- **Supported task types:** `risk_assessment`, `release_risk_analysis`, `risk_mitigation`.
- **Risk categories:** `REGRESSION`, `DEPENDENCY`, `DATA_INTEGRITY`, `SECURITY`, `PERFORMANCE`, `INTEGRATION`, `TEST_COVERAGE`, `EVIDENCE_QUALITY`, `RELEASE_READINESS`.
- **Evidence traceability & LLM validation:** Every risk item references persisted finding/evidence/risk IDs; LLM responses referencing unknown files or finding IDs are rejected in favor of `deterministic_fallback`.
- **Retrieval endpoint:** `GET /api/v1/analyses/{analysis_id}/risk-assessment` (supports `severity`, `risk_category`, `confidence`, `human_review_required`, `limit`, and `offset`).

### Test Strategy Agent

The `test_strategy` agent (`v1.0.0`) converts changed files, symbols, dependency paths, impact findings, and risk assessments into prioritized test recommendations, concrete scenarios, and coverage gap analyses (without executing tests):
- **Supported task types:** `test_strategy`, `regression_test_planning`, `test_coverage_analysis`.
- **Supported test types:** `UNIT`, `INTEGRATION`, `REGRESSION`, `API`, `DATABASE`, `CONTRACT`, `SECURITY`, `PERFORMANCE`, `END_TO_END`, `MANUAL_REVIEW`.
- **Prioritization formula (`0–100`):** `impact_score * 0.45 + risk_score * 0.30 + distance_weight + evidence_confidence * 0.15` (`CRITICAL >= 80`, `HIGH >= 60`, `MEDIUM >= 40`, `LOW < 40`).
- **Coverage gap classifications:** `confirmed_coverage_gap`, `potential_coverage_gap`, `unknown_coverage_status`.
- **Retrieval endpoint:** `GET /api/v1/analyses/{analysis_id}/test-strategy` (supports `priority`, `test_type`, `human_review_required`, `gap_status`, `limit`, and `offset`).

### Test Case Generation Agent

The `test_case_generation` agent (`v1.0.0`) converts Test Strategy recommendations into structured, reviewable test cases (without executing tests):
- **Supported task types:** `test_case_generation`, `regression_test_case_generation`, `api_test_case_generation`, `integration_test_case_generation`.
- **Supported categories:** `POSITIVE`, `NEGATIVE`, `BOUNDARY`, `REGRESSION`, `INTEGRATION`, `API`, `DATABASE`, `SECURITY`, `MANUAL_INVESTIGATION`.
- **Quality validation & deduplication:** Validates every referenced file, symbol, recommendation ID, finding ID, and risk ID against `AnalysisContext`; consolidates duplicates while preserving all supporting references; flags incomplete cases for human review.
- **Persistence:** Persists generated test cases into `test_suggestions` (`source_agent="test_case_generation"`) without overwriting manual suggestions or `TestExecution` results.
- **Retrieval endpoint:** `GET /api/v1/analyses/{analysis_id}/generated-test-cases` (supports `test_category`, `priority`, `human_review_required`, `generation_mode`, `limit`, and `offset`).

### Test Code Generation Agent (`test_code_generation`)

- **Purpose:** Converts persisted generated test cases (`test_case_generation`) into reviewable, AST-validated `pytest` test code artifacts (and clearly marked review templates when implementation details are missing).
- **Language & Framework:** Python (`python`) with `pytest`.
- **Static & AST Validation:** Every generated artifact is parsed with Python `ast.parse` (never executed) to verify syntax, extract `def test_*` functions, imports, and fixtures, and reject unsafe calls or imports (`eval`, `exec`, `compile`, `__import__`, `subprocess`, `os.system`, `shutil.rmtree`, `socket`, `requests`, `httpx`, `os.getenv`).
- **Unsafe / Hallucinated LLM Fallback:** LLM code overrides that fail AST syntax, trigger safety rules, or reference ungrounded files/test case IDs are rejected with warnings and fall back to deterministic validated artifacts.
- **Persistence & Non-Destructive Guarantees:** Persists `GeneratedTestCodeRecord` rows (`generated_test_codes`) linked to `AgentExecution` without overwriting manual `TestSuggestion` rows or existing `TestExecution`/`TestResult` records.
- **Retrieval endpoints:**
  - `GET /api/v1/analyses/{analysis_id}/generated-test-code` (supports `language`, `framework`, `validation_status`, `generation_mode`, `human_review_required`, `limit`, and `offset`).
  - `GET /api/v1/analyses/{analysis_id}/generated-test-code/{code_id}` (returns a single generated test code artifact).
- **Limitations:** Generated code is statically AST-validated only and is never automatically executed; templates missing concrete module signatures require human completion before running in CI.

## Test Execution Engine Foundation

ChangeEcho AI provides a controlled Test Execution Engine foundation that validates, approves, queues, and tracks generated test execution requests without executing generated code directly.

- **Explicit Approval Workflow:**
  - Generated code existence never implies execution approval.
  - Execution requests require `explicit_approval=true` and a non-empty `approved_by` identity.
  - Artifacts flagged `human_review_required=true` or `needs_review` additionally require `review_acknowledged=true`.
  - Ownership, AST syntax/safety, language/framework (`python`/`pytest`), timeout (`5..600s`), `max_test_count` (`1..200`), and duplicate active request checks are enforced before queueing.
- **Execution Lifecycle & State Transitions:**
  - `PENDING` -> `APPROVED` | `REJECTED` | `CANCELLED`
  - `APPROVED` -> `QUEUED`
  - `QUEUED` -> `PREPARING` | `CANCELLED`
  - `PREPARING` -> `RUNNING` | `FAILED` | `TIMED_OUT`
  - `RUNNING` -> `COMPLETED` | `FAILED` | `CANCELLED` | `TIMED_OUT`
- **API Endpoints:**
  - `POST /api/v1/analyses/{analysis_id}/test-executions` — validate approval/safety and queue a test execution request.
  - `GET /api/v1/analyses/{analysis_id}/test-executions` — retrieve execution history with `status`, `limit`, and `offset` filters.
  - `GET /api/v1/test-executions/{execution_id}` — retrieve execution lifecycle details.
  - `POST /api/v1/test-executions/{execution_id}/cancel` — cancel an eligible `pending` or `queued` execution.
  - `GET /api/v1/test-executions/{execution_id}/results` — retrieve persisted `TestResult` items and lifecycle logs.
- **Current Limitations & Future Docker Sandbox Integration:**
  - By default, `SANDBOX_ENABLED=false` so execution requests remain in `preparation_only` mode (`queued`) without running code.
  - When `SANDBOX_ENABLED=true`, approved and queued requests can be executed inside isolated Docker containers via `POST /api/v1/test-executions/{execution_id}/run`.

## Docker Sandbox Execution Engine

ChangeEcho AI integrates a restricted Docker-based execution runner (`app/sandbox/`) for explicitly approved, AST-validated Python `pytest` artifacts. **Generated test code is never executed on the FastAPI host machine.**

- **Architecture:**
  - `app/sandbox/config.py` — Loads bounded sandbox configuration strictly from `Settings` (never from API request payloads).
  - `app/sandbox/workspace_manager.py` — Creates isolated temporary workspaces containing only approved artifacts for the target `analysis_id`, enforcing safe filenames, symlink rejection, and file/workspace size caps.
  - `app/sandbox/docker_runner.py` — Runs the fixed command `python -m pytest -q --tb=short /workspace/tests` inside a restricted container, capturing bounded stdout/stderr and enforcing timeouts and container cleanup.
  - `app/sandbox/execution_engine.py` — Coordinates pre-execution AST revalidation, `QUEUED -> PREPARING -> RUNNING -> COMPLETED | FAILED | TIMED_OUT | CANCELLED` transitions, conservative pytest result parsing, and cleanup.
  - `app/sandbox/health.py` — Readiness check (`GET /api/v1/health/sandbox`) verifying configuration, Docker daemon connectivity, and local image availability without auto-pulling images.
- **Container Security Restrictions:**
  - `network_mode="none"` (no outbound or host networking)
  - `read_only=True` root filesystem with bounded `tmpfs` for `/tmp` and `/workspace`
  - `cap_drop=["ALL"]`, `security_opt=["no-new-privileges:true"]`, `privileged=False`
  - Non-root container user (`SANDBOX_USER=65534:65534`)
  - `mem_limit`, `nano_cpus`, and `pids_limit` enforcement
  - No host bind mounts, no Docker socket mount, and no host environment variables or secrets passed to the container
- **Configuration Variables (`.env.example`):**
  - `SANDBOX_ENABLED` (default `false`), `SANDBOX_IMAGE` (`changeecho-sandbox:latest`), `SANDBOX_TIMEOUT_SECONDS` (`60`), `SANDBOX_MAX_TIMEOUT_SECONDS` (`300`), `SANDBOX_MEMORY_LIMIT` (`512m`), `SANDBOX_CPU_LIMIT` (`1.0`), `SANDBOX_PID_LIMIT` (`64`), `SANDBOX_MAX_ARTIFACT_BYTES` (`65536`), `SANDBOX_MAX_WORKSPACE_BYTES` (`524288`), `SANDBOX_MAX_OUTPUT_BYTES` (`65536`), `SANDBOX_USER` (`65534:65534`), `SANDBOX_TMPFS_SIZE` (`64m`), `SANDBOX_CLEANUP_CONTAINERS` (`true`), `DOCKER_BASE_URL` (optional).
- **Preparing the Local Sandbox Image & Running:**
  1. Build or tag a minimal Python + pytest image locally as `changeecho-sandbox:latest` (e.g., `python:3.12-slim` with `pytest` installed and a non-root user).
  2. Set `SANDBOX_ENABLED=true` in `.env` and verify readiness via `GET /api/v1/health/sandbox`.
  3. Create & approve an execution via `POST /api/v1/analyses/{analysis_id}/test-executions`, trigger execution via `POST /api/v1/test-executions/{execution_id}/run`, and inspect logs/results via `GET /api/v1/test-executions/{execution_id}/results`.
- **Security & Operational Limitations:**
  - Actual isolation depends on the Docker daemon, host kernel, image trustworthiness, and deployment configuration. Docker alone is not an absolute security boundary.
  - API authentication/authorization is not yet implemented; production deployments should place these endpoints behind authenticated access controls.
  - Automated unit tests use mocked Docker clients and do not require a running Docker daemon.

## Execution Results Analysis & Intelligent Test Reporting Agent (`execution_results`)

The final agent in the ChangeEcho AI pipeline (`execution_results`, version `1.0.0`) interprets persisted Docker sandbox execution records, classifies failures, correlates them with changed components and dependency impact findings, and generates evidence-grounded reports (`AnalysisReport` with `report_type="execution_analysis"`).

- **Supported Failure Categories:** `ASSERTION_FAILURE`, `IMPORT_ERROR`, `FIXTURE_ERROR`, `SETUP_ERROR`, `TEARDOWN_ERROR`, `TIMEOUT`, `ENVIRONMENT_ERROR`, `DEPENDENCY_ERROR`, `SYNTAX_ERROR`, `COLLECTION_ERROR`, `UNKNOWN`.
- **Change Correlation & Confidence Model:**
  - Matches failure context and generated test artifacts against `ChangedFile`, `ChangedSymbol`, `ImpactFinding` dependency paths, and `RiskFinding`.
  - Assigns confidence levels (`HIGH`, `MEDIUM`, `LOW`, `INSUFFICIENT`) grounded in direct or dependency evidence — correlation is never presented as confirmed causality.
- **Evidence & Human Review Policy:**
  - Distinguishes `confirmed_execution_fact`, `direct_code_evidence`, `dependency_association`, `inferred_hypothesis`, and `insufficient_evidence`.
  - Every `RootCauseHypothesis` carries `confirmed_root_cause=False` and `human_review_required=True`.
- **Deterministic Fallback:** When the LLM provider is unavailable, times out, returns malformed JSON, or references ungrounded files/failure IDs/hypothesis IDs, the agent falls back to `deterministic_fallback` without altering raw execution logs.
- **API Endpoints:**
  - `POST /api/v1/test-executions/{execution_id}/analyze` — Run `execution_results` analysis and persist an `ExecutionReport`.
  - `GET /api/v1/test-executions/{execution_id}/analysis` — Retrieve the latest `ExecutionReport` for an execution.
  - `GET /api/v1/analyses/{analysis_id}/execution-reports` — List paginated execution reports for an analysis.
  - `GET /api/v1/execution-reports/{report_id}` — Retrieve a complete report.
  - `GET /api/v1/execution-reports/{report_id}/failures` — Retrieve failure analyses and classifications.
  - `GET /api/v1/execution-reports/{report_id}/recommendations` — Retrieve actionable recommendations.
- **Known Limitations:** Root cause hypotheses are inferred from available logs and static change/impact evidence; truncated or unparsed pytest output marks `parsing_uncertain=true` and requires manual log inspection.

## Advanced Test Discovery & Coverage Gap Detection Agent (`test_discovery`)

Discovers existing tests inside ingested repositories without executing repository code, maps them to application source files and symbols, integrates execution history, and identifies coverage gaps.

- **Supported Frameworks & Languages:**
  - **Python (AST-verified):** `pytest` (`test_*` functions/classes, `@pytest.fixture` identification) and `unittest` (`unittest.TestCase` subclasses and `test_*` methods).
  - **JavaScript / TypeScript (pattern-based):** `jest`, `vitest`, and `playwright` (`*.test.*`, `*.spec.*`).
  - **Other languages (conservative pattern-only):** Java, Go, Rust, Ruby, C#, PHP filename/directory patterns (`framework="pattern_only"`, `ast_verified=false`).
- **Source-to-Test Mapping Methods:** `DIRECT_IMPORT`, `SYMBOL_REFERENCE`, `GRAPH_RELATIONSHIP`, `NAMING_CONVENTION`, and `UNKNOWN` (unmapped tests are retained without fabricating links).
- **Coverage Gap Categories:** `NO_TEST_FOUND`, `SYMBOL_NOT_COVERED`, `HIGH_RISK_UNTESTED`, `INDIRECT_TEST_COVERAGE`, `EXECUTION_NOT_VERIFIED`, `LOW_MEASURED_COVERAGE`, and `COVERAGE_UNKNOWN`.
- **Measured vs. Inferred Coverage:** When no actual coverage report has been ingested, `measured_coverage_available` is `false` and coverage is reported as `UNKNOWN` (never `0%`). Discovered tests are clearly separated from generated tests.
- **Execution History Integration:** Associates persisted `TestExecution` and `TestResult` outcomes (`never_executed`, `passed`, `failed`, `skipped`, `unknown`) read-only without modifying execution records.
- **API Endpoints:**
  - `POST /api/v1/analyses/{analysis_id}/discover-tests`
  - `GET /api/v1/analyses/{analysis_id}/discovered-tests` (filters: `framework`, `language`, `discovery_method`, `limit`, `offset`)
  - `GET /api/v1/analyses/{analysis_id}/test-mappings` (`limit`, `offset`)
  - `GET /api/v1/analyses/{analysis_id}/coverage-gaps` (filters: `category`, `priority`, `limit`, `offset`)
  - `GET /api/v1/analyses/{analysis_id}/test-discovery-summary`
- **Known Limitations:** Static discovery cannot verify runtime test pass/fail or branch coverage; no discovered test in the analyzed snapshot does not prove tests do not exist externally.

## Test Prioritization & Intelligent Regression Selection Agent (`test_prioritization`)

Prioritizes discovered, generated, and manual tests using evidence-backed impact, risk, dependency paths, and execution history, and produces an explainable regression selection plan without executing tests.

- **Deterministic Scoring Model (0–100, no double counting):**
  - Directly tests a changed file: `+25`
  - Directly tests a changed symbol: `+20`
  - Covers an impacted component: up to `+20` (`HIGH`/`CRITICAL`: `+20`, `MEDIUM`: `+10`, `LOW`: `+5`)
  - Covers a risk-assessed component: up to `+15` (`HIGH`/`CRITICAL`: `+15`, `MEDIUM`: `+8`, `LOW`: `+4`)
  - Dependency graph path / distance relation: `+10`
  - Previously failed relevant test: `+10`; recently passed relevant test: `+5`
  - Weak/indirect source mapping penalty: `-10` (floored at `1.0`)
  - Unmapped tests receive `0.0` (`NOT_SELECTED`) and are never falsely assigned change relevance.
- **Priority Categories:** `CRITICAL` (`80–100`), `HIGH` (`60–79`), `MEDIUM` (`40–59`), `LOW` (`1–39`), `NOT_SELECTED` (`0` / no defensible relation).
- **Regression Selection Modes:** `TARGETED`, `IMPACT_BASED`, `RISK_BASED`, `FULL_REGRESSION`, `CUSTOM`.
- **Execution Budget & Constraints:** `max_tests`, `max_estimated_duration_seconds`, `min_priority_category`, `include_frameworks`, `exclude_frameworks`, `include_paths`, `exclude_paths`, `include_previously_failing`, `include_generated`, and `include_manual` (manual tests excluded unless explicitly requested). Excluded tests are returned with explicit reasons.
- **Explainability & Evidence Traceability:** Every prioritized test includes `selection_reasons`, `evidence_references`, `dependency_paths`, `evidence_strength`, and `estimated_duration_seconds` (`null` when no historical duration exists).
- **API Endpoints:**
  - `POST /api/v1/analyses/{analysis_id}/prioritize-tests`
  - `GET /api/v1/analyses/{analysis_id}/prioritized-tests` (filters: `category`, `framework`, `limit`, `offset`)
  - `GET /api/v1/analyses/{analysis_id}/regression-plans` (`limit`, `offset`)
  - `GET /api/v1/regression-plans/{plan_id}`
  - `GET /api/v1/regression-plans/{plan_id}/selected-tests` (`limit`, `offset`)
  - `GET /api/v1/regression-plans/{plan_id}/excluded-tests` (`limit`, `offset`)
- **Known Limitations:** Prioritization does not execute tests; estimated execution duration is `null` when historical `TestResult.duration` records are absent.

## Test Execution Orchestration & Parallel Execution Management

Coordinates approved regression plans into controlled execution batches using `ExecutionApprovalService`, `TestExecutionService`, and `SandboxExecutionEngine`. **Selecting a regression plan never automatically authorizes test execution.**

- **Execution Modes:** `SEQUENTIAL` (1 test per batch), `PARALLEL` (grouped by `max_concurrency`, max 8), `BATCHED` (configurable `batch_size`, optional `concurrent_within_batch`).
- **Approval & Integrity Validation:**
  - Every test requires an explicit `TestApprovalGrant` (`explicit_approval=true`, non-empty `approved_by`, `review_acknowledged=true` when flagged).
  - Verifies `expected_code_sha256` (blocks code changed after approval) and re-runs AST syntax/safety validation.
  - Verifies Docker sandbox readiness (`check_sandbox_readiness`) before starting execution.
- **Controlled Concurrency & Isolation:** Uses bounded `ThreadPoolExecutor` workers where each worker opens an independent SQLAlchemy session and an isolated temporary workspace via `SandboxWorkspaceManager`.
- **Retry Policies:** `NONE`, `RETRY_FAILED`, and `RETRY_TRANSIENT_ONLY` (bounded by `max_retries`, never retrying cancelled, approval, safety, or invalid-code failures; links retries via `parent_execution_id` without overwriting original history).
- **Cancellation & Progress:** Idempotent cancellation stops pending batches, cancels eligible executions, cleans up workspaces, and preserves completed results. Progress percentages are computed strictly from persisted `TestExecution` records.
- **API Endpoints:**
  - `POST /api/v1/regression-plans/{plan_id}/orchestrate`
  - `POST /api/v1/orchestrations/{orchestration_id}/start`
  - `GET /api/v1/orchestrations/{orchestration_id}`
  - `GET /api/v1/orchestrations/{orchestration_id}/status`
  - `GET /api/v1/orchestrations/{orchestration_id}/batches`
  - `POST /api/v1/orchestrations/{orchestration_id}/cancel`
  - `POST /api/v1/orchestrations/{orchestration_id}/retry-failed`
  - `GET /api/v1/analyses/{analysis_id}/orchestrations`
- **Known Limitations:** Real execution requires Docker daemon readiness (`SANDBOX_ENABLED=true` and local sandbox image present); automated tests use mocked Docker clients.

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

## Execution Analytics & Historical Regression Intelligence (`execution_analytics`)

Analyzes persisted historical `TestExecution`, `TestResult`, `ExecutionOrchestration`, `ChangedFile`, and `ImpactFinding` records to compute reliability, flakiness, duration trends, and regression patterns without fabricating data or automatically modifying tests.

- **Historical Metrics & Pass/Failure Rates:** Excludes cancelled, skipped, and incomplete executions from pass/failure-rate denominators; returns `null` when denominators are zero or durations are missing.
- **Reliability Scoring (0–100):** Combines historical pass rate (`75%`), outcome consistency (`25%`), failure recency penalty (`-10`), and retry penalty (`-2.5` per retry, max `-10`). Sample-size-aware confidence classifies tests with `< min_reliability_observations` as `INSUFFICIENT_DATA`.
- **Flaky-Test Detection:** Requires `>= min_flaky_observations` (default `5`) completed observations; distinguishes `POTENTIAL_FLAKY` (intermittent pass/fail transitions), `NO_FLAKINESS_DETECTED` (consistent pass or consistent deterministic failure), and `NOT_ENOUGH_EVIDENCE`.
- **Regression Pattern Detection & Comparison:** Correlates recurring/new failures with changed/impacted files (`UNKNOWN` when unavailable) and compares two runs/orchestrations/periods with explicit sample sizes and population difference notes.
- **API Endpoints:**
  - `POST /api/v1/analyses/{analysis_id}/execution-analytics`
  - `GET /api/v1/analyses/{analysis_id}/execution-analytics`
  - `GET /api/v1/execution-analytics/{report_id}`
  - `GET /api/v1/repositories/{repository_id}/execution-analytics`
  - `GET /api/v1/repositories/{repository_id}/flaky-tests`
  - `GET /api/v1/repositories/{repository_id}/regression-patterns`
  - `GET /api/v1/repositories/{repository_id}/test-reliability`
  - `GET /api/v1/repositories/{repository_id}/execution-trends`
  - `POST /api/v1/repositories/{repository_id}/execution-analytics/compare`
- **Statistical Limitations:** Historical correlations and flakiness indicators require human review and do not prove causation.
