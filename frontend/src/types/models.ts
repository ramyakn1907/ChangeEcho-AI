export type AnalysisStatus =
  | 'pending'
  | 'running'
  | 'completed'
  | 'partially_completed'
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

export interface AnalysisSummary {
  analysis_id: number;
  repository_id: number;
  repository_name?: string | null;
  status: AnalysisStatus;
  base_commit?: string | null;
  target_commit?: string | null;
  current_stage?: string | null;
  progress_percentage: number;
  changed_file_count: number;
  started_at?: string | null;
  completed_at?: string | null;
  created_at?: string | null;
}

export interface AnalysisListResponse {
  total: number;
  skip: number;
  limit: number;
  items: AnalysisSummary[];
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
  graph_statistics?: GraphStatistics;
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

export type ImpactLevel = 'informational' | 'low' | 'medium' | 'high' | 'critical' | string;

export type EvidenceStrength =
  | 'strong'
  | 'moderate'
  | 'weak'
  | 'insufficient'
  | 'conflicting'
  | string;

export interface ImpactEvidence {
  id?: number | null;
  source_type: string;
  source_reference: string;
  content: string;
  confidence: number;
  metadata: Record<string, unknown>;
  created_at?: string | null;
}

export interface ImpactPath {
  origin_node_id?: string | null;
  affected_node_id?: string | null;
  path_nodes: string[];
  relationship_types: string[];
  source_file_paths: string[];
  depth: number;
  changed_symbol: Record<string, unknown>;
}

export interface ImpactFinding {
  id: number;
  analysis_id: number;
  origin_node_id?: string | null;
  affected_node_id?: string | null;
  affected_component: string;
  affected_file_path?: string | null;
  affected_symbol?: string | null;
  impact_score: number;
  severity: ImpactLevel;
  impact_type: string;
  dependency_distance: number;
  confidence: number;
  explanation: string;
  evidence_reference?: string | null;
  impact_path: ImpactPath;
  metadata: Record<string, unknown>;
  created_at?: string | null;
}

export interface ImpactStatistics {
  total_impacted_components: number;
  direct_impacts: number;
  indirect_impacts: number;
  findings_by_severity: Record<string, number>;
  findings_by_file: Record<string, number>;
  findings_by_symbol_type: Record<string, number>;
  average_impact_score: number;
  highest_impact_score: number;
  maximum_dependency_depth: number;
  resolved_relationships: number;
  unresolved_relationships: number;
  findings_with_incomplete_evidence: number;
}

export interface ImpactWarning {
  file_path: string;
  message: string;
}

export interface ImpactAnalysisResponse {
  analysis_id: number;
  total_findings: number;
  statistics: ImpactStatistics;
  findings: ImpactFinding[];
  warnings: ImpactWarning[];
}

export interface DependencyEvidenceReference {
  reference_id: string;
  source_type: string;
  file_path?: string | null;
  description: string;
}

export interface DependencyPath {
  origin_node_id: string;
  impacted_node_id: string;
  path_nodes: string[];
  relationship_types: string[];
  path_length: number;
  is_direct: boolean;
  resolution_status: string;
  evidence_references: string[];
}

export interface DependencyImpactFinding {
  node_id: string;
  name: string;
  qualified_name: string;
  node_type: string;
  file_path?: string | null;
  impact_type: string;
  path_length: number;
  distinct_paths_count: number;
  relationship_types: string[];
  existing_impact_score?: number | null;
  evidence_confidence?: number | null;
  priority_score: number;
  resolution_status: string;
  impact_finding_id?: number | null;
}

export interface BlastRadiusSummary {
  changed_nodes_count: number;
  direct_dependents_count: number;
  transitive_dependents_count: number;
  impacted_files_count: number;
  impacted_symbols_count: number;
  unresolved_dependencies_count: number;
  affected_by_relationship_type: Record<string, number>;
  highest_exposure_components: string[];
  calculation_method: string;
}

export interface ImpactReasoningConclusion {
  conclusion_text: string;
  category: string;
  confidence_score: number;
  supporting_graph_nodes: string[];
  supporting_graph_edges: string[];
  impact_finding_ids: number[];
  evidence_record_ids: number[];
  dependency_path: string[];
  verification_status: string;
}

export interface DependencyImpactOutput {
  executive_summary: string;
  analysis_mode: string;
  changed_components: string[];
  direct_dependents: DependencyImpactFinding[];
  transitive_dependents: DependencyImpactFinding[];
  dependency_paths: DependencyPath[];
  highest_exposure_components: DependencyImpactFinding[];
  blast_radius_summary: BlastRadiusSummary;
  unresolved_dependencies: DependencyImpactFinding[];
  conclusions: ImpactReasoningConclusion[];
  evidence_references: DependencyEvidenceReference[];
  confidence_assessment: number;
  investigation_recommendations: string[];
  limitations: string[];
}

export interface DependencyImpactReport {
  analysis_id: number;
  agent_name: string;
  agent_version: string;
  execution_status: string;
  model_used?: string | null;
  confidence_score: number;
  total_direct_dependents: number;
  total_transitive_dependents: number;
  total_dependency_paths: number;
  output: DependencyImpactOutput;
}

export interface EvidenceIssue {
  issue_type: string;
  description: string;
  finding_id?: number | null;
  evidence_ids: number[];
  importance: string;
  suggested_investigation: string;
}

export interface EvidenceQuality {
  finding_id: number;
  affected_component: string;
  strength: EvidenceStrength;
  confidence_score: number;
  total_records: number;
  unique_records: number;
  duplicate_records: number;
  summary: string;
  issues: EvidenceIssue[];
  assessed_at?: string | null;
}

export interface EvidenceAssessmentResponse {
  analysis_id: number;
  total_findings: number;
  average_confidence_score: number;
  evidence_quality_distribution: Record<string, number>;
  total_issues: number;
  low_confidence_finding_ids: number[];
  assessments: EvidenceQuality[];
  issues: EvidenceIssue[];
}

export interface RiskFactor {
  factor_type: string;
  description: string;
  weight: number;
  severity: string;
}

export interface RiskFinding {
  finding_id: number;
  affected_component: string;
  affected_file_path?: string | null;
  impact_score: number;
  evidence_confidence_score: number;
  evidence_strength: EvidenceStrength;
  risk_score: number;
  risk_level: ImpactLevel;
  risk_factors: RiskFactor[];
  risk_explanation: string;
  recommendations: string[];
  low_confidence_warning?: string | null;
  assessed_at?: string | null;
}

export interface RiskStatistics {
  total_findings: number;
  risk_distribution: Record<string, number>;
  evidence_quality_distribution: Record<string, number>;
  average_risk_score: number;
  highest_risk_score: number;
  average_evidence_confidence: number;
  low_confidence_findings_count: number;
}

export interface RiskWarning {
  finding_id?: number | null;
  message: string;
}

export interface RiskReportResponse {
  analysis_id: number;
  assessed_at?: string | null;
  total_findings: number;
  statistics: RiskStatistics;
  highest_risk_findings: RiskFinding[];
  low_confidence_findings: RiskFinding[];
  missing_evidence_summary: Record<string, number>;
  conflicting_evidence_summary: Record<string, number>;
  recommended_actions: string[];
  findings: RiskFinding[];
  warnings: RiskWarning[];
}

export interface RiskMitigationRecommendation {
  action: string;
  priority: string;
  target_component?: string | null;
  rationale: string;
}

export interface RiskItem {
  risk_id: string;
  title: string;
  description: string;
  risk_category: string;
  severity: ImpactLevel;
  confidence: string;
  confidence_score: number;
  affected_files: string[];
  affected_symbols: string[];
  related_impact_finding_ids: number[];
  related_dependency_paths: string[][];
  evidence_references: string[];
  potential_consequences: string[];
  recommended_mitigations: RiskMitigationRecommendation[];
  human_review_required: boolean;
  traceable_explanation: string;
}

export interface RiskAssessmentSummary {
  overall_risk_level: ImpactLevel;
  existing_average_risk_score: number;
  existing_highest_risk_score: number;
  critical_count: number;
  high_count: number;
  medium_count: number;
  low_count: number;
  informational_count: number;
  high_confidence_concerns_count: number;
  low_confidence_concerns_count: number;
  unresolved_dependencies_count: number;
  required_mitigations: string[];
  human_review_recommendations: string[];
  release_blockers: string[];
  release_readiness_note: string;
}

export interface RiskAssessmentOutput {
  executive_summary: string;
  analysis_mode: string;
  risk_items: RiskItem[];
  evidence_references: Array<{
    reference_id: string;
    source_type: string;
    file_path?: string | null;
    description: string;
  }>;
  release_readiness: RiskAssessmentSummary;
  confidence_assessment: number;
  limitations: string[];
}

export interface RiskAssessmentReport {
  analysis_id: number;
  agent_name: string;
  agent_version: string;
  execution_status: string;
  model_used?: string | null;
  confidence_score: number;
  total_risk_items: number;
  filtered_risk_items: number;
  output: RiskAssessmentOutput;
}

export type TestCategory =
  | 'UNIT'
  | 'INTEGRATION'
  | 'REGRESSION'
  | 'API'
  | 'DATABASE'
  | 'CONTRACT'
  | 'SECURITY'
  | 'PERFORMANCE'
  | 'END_TO_END'
  | 'MANUAL_REVIEW'
  | string;

export type TestPriority = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW' | 'NOT_SELECTED' | string;

export type TestFramework =
  | 'pytest'
  | 'unittest'
  | 'jest'
  | 'vitest'
  | 'playwright'
  | 'pattern_only'
  | 'unknown'
  | string;

export type CoverageStatus =
  | 'NO_TEST_FOUND'
  | 'SYMBOL_NOT_COVERED'
  | 'HIGH_RISK_UNTESTED'
  | 'INDIRECT_TEST_COVERAGE'
  | 'EXECUTION_NOT_VERIFIED'
  | 'LOW_MEASURED_COVERAGE'
  | 'COVERAGE_UNKNOWN'
  | string;

export interface TestRecommendation {
  recommendation_id: string;
  title: string;
  description: string;
  test_type: TestCategory;
  priority: TestPriority;
  priority_score: number;
  priority_explanation: string;
  affected_files: string[];
  affected_symbols: string[];
  related_impact_finding_ids: number[];
  related_risk_item_ids: string[];
  dependency_paths: string[][];
  evidence_references: string[];
  reason_for_recommendation: string;
  expected_validation_outcome: string;
  human_review_required: boolean;
}

export interface TestStrategyCoverageGap {
  gap_id: string;
  component: string;
  file_path?: string | null;
  gap_status: string;
  description: string;
  evidence_references: string[];
  recommended_action: string;
}

export interface TestStrategySummary {
  total_recommendations: number;
  recommendations_by_priority: Record<string, number>;
  recommendations_by_type: Record<string, number>;
  total_scenarios: number;
  total_coverage_gaps: number;
  human_review_required_count: number;
  prioritization_formula: string;
}

export interface TestStrategy {
  analysis_id: number;
  agent_name: string;
  agent_version: string;
  execution_status: string;
  model_used?: string | null;
  confidence_score: number;
  analysis_mode: string;
  strategy_summary: TestStrategySummary;
  total_recommendations: number;
  filtered_recommendations: number;
  recommendations: TestRecommendation[];
  coverage_gaps: TestStrategyCoverageGap[];
}

export interface DiscoveredTest {
  test_identifier: string;
  test_file_path: string;
  function_or_class_name: string;
  framework: TestFramework;
  language: string;
  test_type: string;
  related_source_files: string[];
  related_source_symbols: string[];
  discovery_method: string;
  evidence_references: string[];
  confidence: number;
  previously_executed: boolean;
  execution_status: string;
}

export interface TestSourceMapping {
  mapping_id: string;
  test_identifier: string;
  test_file_path: string;
  source_file?: string | null;
  source_symbol?: string | null;
  mapping_method: string;
  confidence_score: number;
  evidence_references: string[];
}

export interface CoverageGap {
  gap_id: string;
  category: CoverageStatus;
  priority: string;
  component_file: string;
  component_symbol?: string | null;
  description: string;
  recommended_test_type: string;
  related_discovered_tests: string[];
  related_impact_finding_ids: number[];
  risk_level?: string | null;
  measured_coverage_available: boolean;
  measured_coverage_percent?: number | null;
  evidence_references: string[];
  human_review_required: boolean;
}

export interface TestDiscoverySummary {
  total_discovered_tests: number;
  tests_by_framework: Record<string, number>;
  tests_by_language: Record<string, number>;
  tests_by_discovery_method: Record<string, number>;
  direct_mappings_count: number;
  indirect_mappings_count: number;
  unmapped_tests_count: number;
  changed_components_with_tests: string[];
  changed_components_without_tests: string[];
  high_risk_components_without_tests: string[];
  execution_verification_counts: Record<string, number>;
  measured_coverage_available: boolean;
  coverage_status_note: string;
  coverage_gap_breakdown: Record<string, number>;
}

export interface TestDiscoveryResult {
  report_id: number;
  analysis_id: number;
  repository_id: number;
  discovery_mode: string;
  human_review_required: boolean;
  summary: TestDiscoverySummary;
  created_at: string;
  output: {
    executive_summary: string;
    discovery_mode: string;
    summary: TestDiscoverySummary;
    discovered_tests: DiscoveredTest[];
    mappings: TestSourceMapping[];
    coverage_gaps: CoverageGap[];
    recommendations: string[];
    confidence_score: number;
    human_review_required: boolean;
    limitations: string[];
  };
}

export interface PrioritizedTest {
  test_identifier: string;
  test_name: string;
  test_file_path?: string | null;
  test_framework: string;
  test_source: 'discovered' | 'generated' | 'manual' | string;
  related_changed_files: string[];
  related_changed_symbols: string[];
  related_impact_findings: number[];
  related_risk_findings: string[];
  dependency_paths: string[][];
  dependency_distance?: number | null;
  evidence_confidence: number;
  evidence_strength: string;
  is_direct_relationship: boolean;
  previous_execution_status?: string | null;
  estimated_duration_seconds?: number | null;
  priority_score: number;
  priority_category: TestPriority;
  selection_reasons: Array<{
    reason_code: string;
    description: string;
    score_delta: number;
    evidence_references: string[];
  }>;
  evidence_references: string[];
  human_review_required: boolean;
}

export type SelectedTest = PrioritizedTest;

export interface ExcludedTest {
  test_identifier: string;
  test_name: string;
  test_framework: string;
  test_source: string;
  priority_score: number;
  priority_category: TestPriority;
  exclusion_reason: string;
  constraint_applied: string;
}

export interface TestSelectionConstraints {
  max_tests?: number | null;
  max_estimated_duration_seconds?: number | null;
  min_priority_category?: TestPriority | null;
  include_frameworks?: string[];
  exclude_frameworks?: string[];
  include_paths?: string[];
  exclude_paths?: string[];
  include_previously_failing?: boolean;
  include_generated?: boolean;
  include_manual?: boolean;
}

export interface PrioritizeTestsRequest {
  selection_mode?: 'TARGETED' | 'IMPACT_BASED' | 'RISK_BASED' | 'FULL_REGRESSION' | 'CUSTOM' | string;
  constraints?: TestSelectionConstraints;
}

export interface RegressionPlanSummary {
  total_eligible_tests: number;
  total_selected_tests: number;
  total_excluded_tests: number;
  tests_by_priority_category: Record<string, number>;
  tests_by_framework: Record<string, number>;
  tests_by_source_type: Record<string, number>;
  selection_mode: string;
  selection_confidence_summary: number;
  estimated_execution_duration_seconds?: number | null;
  tests_associated_with_changed_files: number;
  tests_associated_with_changed_symbols: number;
  tests_associated_with_high_risk: number;
  tests_with_unknown_relevance: number;
  exclusion_reasons: string[];
  human_review_required: boolean;
}

export interface RegressionPlan {
  plan_id: number;
  analysis_id: number;
  selection_mode: string;
  prioritization_mode: string;
  human_review_required: boolean;
  summary: RegressionPlanSummary;
  created_at: string;
  plan: {
    executive_summary: string;
    prioritization_mode: string;
    selection_mode: string;
    constraints: TestSelectionConstraints;
    summary: RegressionPlanSummary;
    prioritized_tests: PrioritizedTest[];
    selected_tests: SelectedTest[];
    excluded_tests: ExcludedTest[];
    evidence_references: string[];
    human_review_required: boolean;
    limitations: string[];
  };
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

export interface TestCasePrecondition {
  description: string;
}

export interface TestCaseStep {
  step_number: number;
  action: string;
  expected_observation?: string | null;
}

export interface TestCaseExpectedResult {
  description: string;
  assertion_target?: string | null;
}

export interface TestCaseDataRequirement {
  name: string;
  description: string;
  constraints?: string | null;
}

export interface TestCaseTraceability {
  related_files: string[];
  related_symbols: string[];
  related_recommendation_ids: string[];
  related_impact_finding_ids: number[];
  related_risk_item_ids: string[];
  evidence_references: string[];
}

export interface GeneratedTestCase {
  test_case_id: string;
  title: string;
  description?: string;
  objective: string;
  test_category: string;
  test_type?: string;
  priority: string;
  status?: 'draft' | 'validated' | 'needs_review' | 'rejected' | string;
  preconditions?: TestCasePrecondition[];
  test_data_requirements?: TestCaseDataRequirement[];
  test_steps?: TestCaseStep[];
  expected_results?: TestCaseExpectedResult[];
  related_files: string[];
  related_symbols: string[];
  related_recommendation_ids?: string[];
  related_impact_finding_ids?: number[];
  related_risk_item_ids?: string[];
  evidence_references?: string[];
  insufficient_evidence?: boolean;
  human_review_required: boolean;
  generation_mode: string;
}

export interface TestCaseGenerationRequest {
  analysis_id: number;
  include_negative_cases?: boolean;
  include_boundary_cases?: boolean;
  max_test_cases?: number;
}

export interface TestCaseGenerationSummary {
  total_test_cases: number;
  cases_by_category: Record<string, number>;
  cases_by_priority: Record<string, number>;
  human_review_required_count: number;
  insufficient_evidence_count: number;
  rejected_or_downgraded_count: number;
}

export interface GeneratedTestCasesResponse {
  analysis_id: number;
  agent_name: string;
  agent_version: string;
  execution_status: string;
  model_used?: string | null;
  confidence_score: number;
  generation_mode: string;
  summary: TestCaseGenerationSummary;
  total_test_cases: number;
  filtered_test_cases: number;
  test_cases: GeneratedTestCase[];
}

export interface TestCodeValidationFinding {
  validation_status: string;
  severity: string;
  line_number?: number | null;
  explanation: string;
  recommended_correction: string;
}

export interface GeneratedCodeValidation {
  syntax_valid: boolean;
  static_safe: boolean;
  status: 'generated' | 'needs_review' | 'template_incomplete' | 'rejected_unsafe' | string;
  findings: TestCodeValidationFinding[];
}

export interface TestCodeArtifact {
  generated_code_id: string;
  test_case_id: string;
  recommendation_id?: string | null;
  language: string;
  framework: string;
  file_name: string;
  source_code: string;
  test_function_names?: string[];
  imported_modules?: string[];
  required_fixtures?: string[];
  dependencies?: string[];
  evidence_references?: string[];
  syntax_validation_status?: string;
  static_validation_status?: string;
  validation?: GeneratedCodeValidation;
  status: string;
  missing_implementation_details?: string[];
  generation_mode: string;
  human_review_required: boolean;
}

export type GeneratedTestCode = TestCodeArtifact;

export interface TestCodeGenerationRequest {
  analysis_id: number;
  language?: string;
  framework?: string;
  max_code_artifacts?: number;
}

export interface TestCodeGenerationSummary {
  total_artifacts: number;
  valid_count: number;
  template_count: number;
  rejected_unsafe_count: number;
  human_review_required_count: number;
}

export interface GeneratedTestCodeResponse {
  analysis_id: number;
  agent_name: string;
  agent_version: string;
  execution_status: string;
  model_used?: string | null;
  confidence_score: number;
  generation_mode: string;
  summary: TestCodeGenerationSummary;
  total_artifacts: number;
  filtered_artifacts: number;
  artifacts: TestCodeArtifact[];
}

export type SandboxHealth = SandboxHealthStatus;

export type ExecutionReadiness = SandboxHealthStatus;

export type ExecutionStatus =
  | 'pending'
  | 'approved'
  | 'queued'
  | 'preparing'
  | 'running'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'rejected'
  | 'timed_out'
  | string;

export interface TestApprovalGrant {
  test_identifier: string;
  code_identifier: string;
  explicit_approval: boolean;
  approved_by?: string | null;
  review_acknowledged: boolean;
  expected_code_sha256?: string | null;
}

export interface TestApprovalRequest {
  generated_code_ids: string[];
  explicit_approval: boolean;
  approved_by?: string | null;
  approval_notes?: string | null;
  review_acknowledged: boolean;
}

export interface TestExecutionConfiguration {
  language: string;
  framework: string;
  timeout_seconds: number;
  max_test_count: number;
}

export interface TestExecutionRequest {
  generated_code_ids: string[];
  explicit_approval: boolean;
  approved_by?: string | null;
  approval_notes?: string | null;
  review_acknowledged: boolean;
  language?: string;
  framework?: string;
  timeout_seconds?: number;
  max_test_count?: number;
  metadata?: Record<string, unknown>;
}

export interface TestExecutionSummary {
  total_selected: number;
  total_tests: number;
  passed: number;
  failed: number;
  skipped: number;
  errors: number;
  execution_enabled: boolean;
  sandbox_mode: string;
  note: string;
}

export interface ExecutionLog {
  timestamp: string;
  level: string;
  stage: string;
  message: string;
}

export interface TestExecution {
  execution_id: number;
  analysis_id: number;
  selected_code_ids: string[];
  configuration?: TestExecutionConfiguration;
  explicit_approval: boolean;
  approved_by?: string | null;
  approval_notes?: string | null;
  execution_status: ExecutionStatus;
  created_at: string;
  approved_at?: string | null;
  queued_at?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  summary?: TestExecutionSummary;
  error_details?: string | null;
  container_id?: string | null;
  exit_code?: number | null;
  stdout?: string | null;
  stderr?: string | null;
  output_truncated?: boolean;
  timed_out?: boolean;
  execution_enabled: boolean;
}

export type TestExecutionResponse = TestExecution;
export type TestApprovalResponse = TestExecution;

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

export interface TestExecutionResultsResponse {
  execution_id: number;
  analysis_id: number;
  execution_status: ExecutionStatus;
  summary: TestExecutionSummary;
  results: ExecutionResult[];
  logs: ExecutionLog[];
  error_details?: string | null;
  exit_code?: number | null;
  stdout?: string | null;
  stderr?: string | null;
  output_truncated: boolean;
  timed_out: boolean;
}

export interface ExecutionConcurrencyConfig {
  max_concurrency: number;
  batch_size: number;
  concurrent_within_batch: boolean;
  per_test_timeout_seconds: number;
  max_total_execution_seconds: number;
}

export interface ExecutionRetryPolicy {
  policy: 'NONE' | 'RETRY_FAILED' | 'RETRY_TRANSIENT_ONLY' | string;
  max_retries: number;
}

export interface ExecutionOrchestrationRequest {
  execution_mode: 'SEQUENTIAL' | 'PARALLEL' | 'BATCHED' | string;
  concurrency?: ExecutionConcurrencyConfig;
  retry_policy?: ExecutionRetryPolicy;
  stop_on_first_failure?: boolean;
  test_approvals: TestApprovalGrant[];
}

export interface OrchestratedTest {
  test_identifier: string;
  code_identifier?: string | null;
  execution_id?: number | null;
  approved: boolean;
  blocked: boolean;
  block_reason?: string | null;
  priority_score: number;
  retry_attempt: number;
}

export interface ExecutionBatch {
  batch_id: number;
  orchestration_id: number;
  sequence_number: number;
  execution_ids: number[];
  status: string;
  started_at?: string | null;
  completed_at?: string | null;
  success_count: number;
  failure_count: number;
  skipped_count: number;
  error_summary?: string | null;
}

export interface ExecutionProgress {
  orchestration_id: number;
  status: string;
  total_tests: number;
  approved_tests: number;
  blocked_tests: number;
  pending_tests: number;
  running_tests: number;
  completed_tests: number;
  passed_tests: number;
  failed_tests: number;
  skipped_tests: number;
  cancelled_tests: number;
  current_batch?: number | null;
  progress_percentage: number;
  started_at?: string | null;
  completed_at?: string | null;
  elapsed_duration_seconds?: number | null;
}

export interface ExecutionOrchestration {
  orchestration_id: number;
  analysis_id: number;
  regression_plan_id: number;
  execution_mode: string;
  status: string;
  concurrency?: ExecutionConcurrencyConfig;
  retry_policy?: ExecutionRetryPolicy;
  stop_on_first_failure?: boolean;
  progress: ExecutionProgress;
  orchestrated_tests?: OrchestratedTest[];
  blocked_tests?: OrchestratedTest[];
  batches?: ExecutionBatch[];
  sandbox_ready: boolean;
  sandbox_detail: string;
  error_summary?: string | null;
  created_at: string;
}

export type ExecutionOrchestrationResponse = ExecutionOrchestration;

export interface ExecutionCancellationResponse {
  orchestration_id: number;
  status: string;
  cancelled_executions: number;
  preserved_completed_executions: number;
  message: string;
}

export type AnalyticsPeriod =
  | 'LAST_7_DAYS'
  | 'LAST_30_DAYS'
  | 'LAST_90_DAYS'
  | 'ALL_TIME'
  | 'CUSTOM'
  | string;

export interface AnalyticsTimeRange {
  period: AnalyticsPeriod;
  start_date?: string | null;
  end_date?: string | null;
}

export interface ExecutionAnalyticsSummary {
  period: AnalyticsPeriod;
  time_range_start?: string | null;
  time_range_end?: string | null;
  sample_size: number;
  unique_tests_count: number;
  total_executions: number;
  passed_executions: number;
  failed_executions: number;
  skipped_executions: number;
  cancelled_executions: number;
  pass_rate_denominator: number;
  pass_rate?: number | null;
  failure_rate?: number | null;
  pass_rate_note?: string;
  average_duration_seconds?: number | null;
  median_duration_seconds?: number | null;
  duration_sample_size: number;
  data_available: boolean;
}

export type HistoricalExecutionSummary = ExecutionAnalyticsSummary;

export interface ExecutionHistoryPoint {
  label?: string;
  bucket?: string;
  timestamp?: string;
  total?: number;
  passed?: number;
  failed?: number;
  skipped?: number;
  failure_rate?: number | null;
  pass_rate?: number | null;
  average_duration_seconds?: number | null;
  [key: string]: unknown;
}

export interface ExecutionTrend {
  trend: 'INCREASING' | 'DECREASING' | 'STABLE' | 'INSUFFICIENT_DATA' | string;
  sample_size: number;
  time_range_start?: string | null;
  time_range_end?: string | null;
  earlier_failure_rate?: number | null;
  recent_failure_rate?: number | null;
  bucket_points: ExecutionHistoryPoint[];
  rationale: string;
}

export interface TestReliabilityMetric {
  test_identifier: string;
  total_observations: number;
  passed_count: number;
  failed_count: number;
  skipped_count: number;
  retry_count: number;
  pass_rate?: number | null;
  reliability_score?: number | null;
  reliability_category: 'RELIABLE' | 'MOSTLY_RELIABLE' | 'UNSTABLE' | 'INSUFFICIENT_DATA' | string;
  confidence_score: number;
  time_range_start?: string | null;
  time_range_end?: string | null;
  rationale: string;
}

export interface FlakyTestCandidate {
  test_identifier: string;
  total_completed_observations: number;
  passed_count: number;
  failed_count: number;
  outcome_transition_count: number;
  flakiness_indicator: number;
  classification: 'POTENTIAL_FLAKY' | 'NOT_ENOUGH_EVIDENCE' | 'NO_FLAKINESS_DETECTED' | string;
  failure_pattern_type: string;
  supporting_execution_ids: number[];
  failure_categories: string[];
  confidence: number;
  human_review_required: boolean;
  time_range_start?: string | null;
  time_range_end?: string | null;
}

export interface RegressionPattern {
  pattern_id: string;
  pattern_type: string;
  description: string;
  affected_tests: string[];
  related_source_components: string[];
  historical_execution_ids: number[];
  related_analysis_ids: number[];
  failure_categories: string[];
  evidence_strength: string;
  confidence: number;
  human_review_required: boolean;
  sample_size: number;
  time_range_start?: string | null;
  time_range_end?: string | null;
}

export interface ExecutionDurationMetric {
  sample_size: number;
  time_range_start?: string | null;
  time_range_end?: string | null;
  mean_duration_seconds?: number | null;
  median_duration_seconds?: number | null;
  min_duration_seconds?: number | null;
  max_duration_seconds?: number | null;
  duration_stddev_seconds?: number | null;
  duration_trend: string;
  slowest_tests: Array<Record<string, unknown>>;
  duration_spike_tests: Array<Record<string, unknown>>;
}

export interface RegressionComparison {
  baseline_label: string;
  current_label: string;
  baseline_sample_size: number;
  current_sample_size: number;
  baseline_pass_rate?: number | null;
  current_pass_rate?: number | null;
  pass_rate_delta?: number | null;
  baseline_failure_rate?: number | null;
  current_failure_rate?: number | null;
  failure_rate_delta?: number | null;
  newly_failing_tests: string[];
  recovered_tests: string[];
  recurring_failures: string[];
  new_failure_categories: string[];
  baseline_mean_duration_seconds?: number | null;
  current_mean_duration_seconds?: number | null;
  duration_delta_seconds?: number | null;
  newly_detected_flaky_tests: string[];
  population_difference_note?: string | null;
}

export interface ComparePeriodsRequest {
  baseline_analysis_id?: number | null;
  current_analysis_id?: number | null;
  baseline_orchestration_id?: number | null;
  current_orchestration_id?: number | null;
  baseline_start_date?: string | null;
  baseline_end_date?: string | null;
  current_start_date?: string | null;
  current_end_date?: string | null;
}

export interface ExecutionAnalytics {
  executive_summary: string;
  analytics_mode: string;
  repository_id?: number | null;
  analysis_id?: number | null;
  summary: ExecutionAnalyticsSummary;
  reliability_metrics?: TestReliabilityMetric[];
  reliability_distribution?: Record<string, number>;
  failure_frequency?: {
    sample_size: number;
    failures_by_category: Record<string, number>;
    failures_by_test: Record<string, number>;
  };
  failure_trend?: ExecutionTrend;
  flaky_test_candidates: FlakyTestCandidate[];
  regression_patterns?: RegressionPattern[];
  duration_metrics?: ExecutionDurationMetric;
  historical_comparison?: RegressionComparison | null;
  recommendations?: Array<{
    recommendation_id: string;
    category: string;
    priority: string;
    title: string;
    description: string;
    evidence_references: string[];
    human_review_required: boolean;
  }>;
  human_review_required: boolean;
  limitations?: string[];
}

export interface AnalyticsReportPersistedResponse {
  report_id: number;
  repository_id?: number | null;
  analysis_id?: number | null;
  analytics_mode: string;
  human_review_required: boolean;
  created_at: string;
  analytics: ExecutionAnalytics;
}

export interface AgentExecutionRecord {
  id: number;
  analysis_id: number;
  agent_name: string;
  agent_version: string;
  execution_status: string;
  input_metadata: Record<string, unknown>;
  structured_output: Record<string, unknown>;
  confidence_score: number;
  warnings: string[];
  errors: string[];
  model_used?: string | null;
  token_usage?: Record<string, unknown> | null;
  execution_duration: number;
  started_at?: string | null;
  completed_at?: string | null;
}

export interface ConsolidatedAnalysisReport {
  analysisId: number;
  repository: Repository | null;
  diffAnalysis: DiffAnalysisResponse | null;
  pipelineStatus: PipelineStatusResponse | null;
  completeAnalysis: CompleteAnalysisResponse | null;
  impactAnalysis: ImpactAnalysisResponse | null;
  riskReport: RiskReportResponse | null;
  riskAssessment: RiskAssessmentReport | null;
  evidenceAssessment: EvidenceAssessmentResponse | null;
  testDiscoverySummary: TestDiscoverySummary | null;
  testStrategy: TestStrategy | null;
  generatedTestCases: GeneratedTestCasesResponse | null;
  executions: TestExecution[];
  agentExecutions: AgentExecutionRecord[];
  flakyCandidates: FlakyTestCandidate[];
}

export interface AggregatedEvidenceItem {
  evidence_id: string;
  numeric_id?: number | null;
  analysis_id: number;
  finding_id: number;
  affected_component: string;
  affected_file_path?: string | null;
  source_type: string;
  source_reference: string;
  content: string;
  confidence: number;
  classification: EvidenceStrength;
  created_at?: string | null;
  metadata: Record<string, unknown>;
  issues: EvidenceIssue[];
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
