export type AnalysisStatus =
  | 'pending'
  | 'running'
  | 'completed'
  | 'failed'
  | string;

export interface APIError {
  status: number;
  message: string;
  detail?: unknown;
  isNetworkError?: boolean;
  isTimeout?: boolean;
}

export interface HealthStatus {
  status: 'ok' | 'degraded' | string;
  service: string;
  environment: string;
  database: string;
  llm_provider: string;
}

export interface SandboxHealthStatus {
  ready: boolean;
  sandbox_enabled: boolean;
  config_valid: boolean;
  docker_available: boolean;
  image_available: boolean;
  image_name: string;
  detail: string;
}

export interface Repository {
  id: number;
  name: string;
  source_type: 'github' | 'zip' | string;
  repository_url?: string | null;
  default_branch: string;
  ingestion_status: string;
  last_ingested_at?: string | null;
  ingestion_error?: string | null;
  ingestion_metadata?: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface RepositoryListResponse {
  items: Repository[];
  total: number;
  skip?: number;
  limit?: number;
}

export interface DiscoveredFile {
  relative_path: string;
  extension: string;
  language?: string | null;
  size_bytes: number;
}

export interface GitHubMetadata {
  repository_name: string;
  owner: string;
  remote_url: string;
  default_branch: string;
  commit_sha: string;
  latest_commit_message: string;
  latest_commit_timestamp: string;
  commit_author: string;
  branch_count: number;
  file_count: number;
}

export interface ZipMetadata {
  project_name: string;
  detected_project_root: string;
  total_file_count: number;
  total_extracted_size_bytes: number;
  extensions: string[];
  languages: string[];
  present_project_files: string[];
}

export interface RepositoryIngestionResponse {
  repository_id: number;
  ingestion_status: string;
  last_ingested_at?: string | null;
  metadata: GitHubMetadata;
  discovered_files_count: number;
}

export interface RepositoryFilesResponse {
  repository_id: number;
  total: number;
  files: DiscoveredFile[];
}

export interface ZipRepositoryIngestionResponse {
  repository_id: number;
  name: string;
  source_type: string;
  ingestion_status: string;
  last_ingested_at?: string | null;
  metadata: ZipMetadata;
  discovered_files_count: number;
  files: DiscoveredFile[];
}

export interface Analysis {
  id: number;
  repository_id: number;
  status: AnalysisStatus;
  base_commit?: string | null;
  target_commit?: string | null;
  current_stage?: string | null;
  progress_percentage: number;
  retry_count: number;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
  updated_at: string;
}

export type FileChangeType = 'added' | 'modified' | 'deleted' | 'renamed' | 'unchanged' | string;

export interface AnalyzeChangesRequest {
  base_commit?: string | null;
  target_commit?: string;
  baseline_repository_id?: number | null;
  include_unchanged?: boolean;
}

export interface LineRange {
  start: number;
  end: number;
}

export interface ChangedLineDetails {
  added_lines: number[];
  deleted_lines: number[];
  modified_line_ranges: LineRange[];
  context_ranges: LineRange[];
  total_additions: number;
  total_deletions: number;
}

export interface ChangedSymbol {
  id?: number | null;
  symbol_name: string;
  qualified_name: string;
  symbol_type: string;
  symbol_change_type: string;
  old_start_line?: number | null;
  old_end_line?: number | null;
  start_line?: number | null;
  end_line?: number | null;
  signature_changed: boolean;
  old_signature?: string | null;
  new_signature?: string | null;
}

export interface DiffWarning {
  file_path: string;
  message: string;
}

export interface FileChange {
  file_path: string;
  previous_file_path?: string | null;
  change_type: FileChangeType;
  language?: string | null;
  added_lines: number;
  deleted_lines: number;
  unified_diff: string;
  changed_lines: ChangedLineDetails;
  symbols: ChangedSymbol[];
  warnings: DiffWarning[];
}

export interface DiffStatistics {
  total_files: number;
  added_files: number;
  modified_files: number;
  deleted_files: number;
  renamed_files: number;
  unchanged_files: number;
  total_additions: number;
  total_deletions: number;
  total_symbol_changes: number;
  languages: string[];
}

export interface DiffAnalysisResponse {
  analysis_id: number;
  repository_id: number;
  status: AnalysisStatus;
  base_commit?: string | null;
  target_commit?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  statistics: DiffStatistics;
  files: FileChange[];
  warnings: DiffWarning[];
}

export interface StageExecution {
  stage_name: string;
  status: string;
  started_at?: string | null;
  completed_at?: string | null;
  duration_seconds?: number | null;
  error?: string | null;
}

export interface PipelineStatusResponse {
  analysis_id: number;
  repository_id: number;
  status: AnalysisStatus;
  current_stage?: string | null;
  progress_percentage: number;
  retry_count: number;
  completed_stages: string[];
  pending_stages: string[];
  failed_stages: string[];
  skipped_stages: string[];
  stages: StageExecution[];
  warnings: Array<Record<string, unknown>>;
  started_at?: string | null;
  completed_at?: string | null;
}

export interface CompleteAnalysisResponse {
  analysis_id: number;
  repository_id: number;
  status: AnalysisStatus;
  progress_percentage: number;
  change_statistics: DiffStatistics;
  changed_files: FileChange[];
  total_changed_files: number;
  warnings: Array<Record<string, unknown>>;
}

export interface ChangedFile {
  id: number;
  file_path: string;
  previous_file_path?: string | null;
  change_type: string;
  language?: string | null;
  added_lines: number;
  deleted_lines: number;
  diff_summary?: string | null;
}

export interface GraphNode {
  node_id: string;
  node_type: string;
  name: string;
  qualified_name: string;
  file_path?: string | null;
  language?: string | null;
  start_line?: number | null;
  end_line?: number | null;
  depth?: number | null;
  metadata: Record<string, unknown>;
}

export interface GraphEdge {
  source_id: string;
  target_id: string;
  relationship_type: string;
  file_path?: string | null;
  line_number?: number | null;
  confidence: number;
  resolution_status: string;
  metadata: Record<string, unknown>;
}

export interface GraphWarning {
  file_path: string;
  message: string;
}

export interface GraphStatistics {
  total_nodes: number;
  total_edges: number;
  nodes_by_type: Record<string, number>;
  edges_by_relationship: Record<string, number>;
  files_analyzed: number;
  functions: number;
  classes: number;
  modules: number;
  external_dependencies: number;
  unresolved_relationships: number;
  circular_dependency_count: number;
  graph_density: number;
  connected_components: number;
}

export interface CircularDependencyNode {
  node_id: string;
  name: string;
  file_path?: string | null;
}

export interface CircularDependency {
  cycle_length: number;
  node_ids: string[];
  nodes: CircularDependencyNode[];
}

export interface GraphResponse {
  analysis_id: number;
  nodes: GraphNode[];
  edges: GraphEdge[];
  total_nodes: number;
  total_edges: number;
  statistics: GraphStatistics;
  cycles: CircularDependency[];
  warnings: GraphWarning[];
}

export interface GraphTraversalResponse {
  analysis_id: number;
  node_id: string;
  direction: 'dependencies' | 'dependents' | string;
  transitive: boolean;
  max_depth: number;
  relationship_types: string[];
  total: number;
  nodes: GraphNode[];
}

export interface DependencyNode {
  id: string;
  label?: string;
  node_type?: string;
  file_path?: string | null;
  metadata?: Record<string, unknown>;
}

export interface DependencyEdge {
  source: string;
  target: string;
  edge_type?: string;
  weight?: number;
}

export interface ImpactFinding {
  id: number;
  analysis_id: number;
  impact_level: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL' | string;
  title: string;
  affected_component: string;
  explanation: string;
  evidence_reference?: string | null;
  origin_node_id?: string | null;
  affected_node_id?: string | null;
  affected_file_path?: string | null;
  affected_symbol?: string | null;
  impact_score: number;
  impact_type: string;
  dependency_distance: number;
  evidence_strength?: string | null;
  evidence_confidence_score?: number | null;
  risk_score?: number | null;
  risk_level?: string | null;
}

export interface RiskFinding {
  finding_id: number;
  affected_component: string;
  affected_file_path?: string | null;
  risk_score: number;
  risk_level: string;
  evidence_confidence_score?: number | null;
  evidence_strength?: string | null;
  risk_factors: string[];
  recommendations: string[];
  low_confidence_warning?: string | null;
}

export interface TestSuggestion {
  id: number;
  analysis_id: number;
  test_name: string;
  test_type: string;
  description: string;
  priority: string;
  status: string;
  case_identifier?: string | null;
  source_agent?: string | null;
}

export interface GeneratedTestCase {
  test_case_id: string;
  title: string;
  objective: string;
  test_category: string;
  priority: string;
  related_files: string[];
  related_symbols: string[];
  human_review_required: boolean;
  generation_mode: string;
}

export interface GeneratedTestCode {
  generated_code_id: string;
  test_case_id: string;
  language: string;
  framework: string;
  file_name: string;
  source_code: string;
  status: string;
  generation_mode: string;
  human_review_required: boolean;
}

export interface TestExecution {
  execution_id: number;
  analysis_id: number;
  selected_code_ids: string[];
  explicit_approval: boolean;
  approved_by?: string | null;
  execution_status: string;
  created_at: string;
  approved_at?: string | null;
  queued_at?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  error_details?: string | null;
  execution_enabled: boolean;
}

export interface ExecutionResult {
  id: number;
  test_name: string;
  status: string;
  output?: string | null;
  error_message?: string | null;
  sanitized_traceback?: string | null;
  code_identifier?: string | null;
  duration?: number | null;
}

export interface ExecutionOrchestration {
  orchestration_id: number;
  analysis_id: number;
  regression_plan_id: number;
  execution_mode: string;
  status: string;
  sandbox_ready: boolean;
  sandbox_detail: string;
  created_at: string;
}

export interface ExecutionAnalytics {
  executive_summary: string;
  analytics_mode: string;
  repository_id?: number | null;
  analysis_id?: number | null;
  summary: {
    total_executions: number;
    unique_tests_count: number;
    pass_rate?: number | null;
    failure_rate?: number | null;
    data_available: boolean;
  };
  flaky_test_candidates: Array<{
    test_identifier: string;
    classification: string;
    total_completed_observations: number;
    confidence: number;
  }>;
  human_review_required: boolean;
}

export interface EvidenceRecord {
  id: number;
  analysis_id: number;
  source_file: string;
  line_start?: number | null;
  line_end?: number | null;
  evidence_type: string;
  description: string;
  quality_status?: string | null;
  assessed_confidence?: number | null;
}

export interface AnalysisReport {
  id: number;
  analysis_id: number;
  report_type: string;
  analysis_mode: string;
  human_review_required: boolean;
  summary: string;
  risk_score: number;
  created_at: string;
}
