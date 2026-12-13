/**
 * API Client - Communication with the Aivenir backend
 */

import axios, { AxiosInstance } from "axios";
import { API_CONFIG, API_TIMEOUTS } from "./config";

// ============================================================================
// Types
// ============================================================================

export interface Project {
  id: string;
  name: string;
  context: string;
  reasoning_mode?: string; // "end_state_first" | "linear"
  linear_input?: unknown;
  created_at: string;
  updated_at: string;
}

export interface Stakeholder {
  id: string;
  project_id: string;
  name: string;
  leverage: number; // 0-10
  resistance: number; // 0-10
  relationship: number; // 0-10
  hidden_agenda?: string;
}

export interface EndState {
  id: string;
  project_id: string;
  label: string;
  description: string;
  probability: number; // 0-1
  desirability?: number; // 0-1
  time_to_reach?: string;
  key_indicators?: string[];
}

export interface ProjectDetail extends Project {
  stakeholders: Stakeholder[];
  end_states: EndState[];
  node_count: number;
  edge_count: number;
}

// ============================================================================
// Source:
// ============================================================================

export type SourceType = 'news_api' | 'search_engine' | 'official' | 'user';
// google_search and the other legacy values remain readable for old snapshots.
// New searches are configured as Tavily (default) or Exa.
export type SourceProvider = 'tavily' | 'exa' | 'google_search' | 'newsapi_org' | 'perplexity' | 'initialization';

export interface Source {
  id: string;
  sourceType: SourceType;
  provider: SourceProvider;
  url: string;
  title: string;
  sourceName?: string;
  publishedAt?: string;
  snippet?: string;
  relevanceScore: number;
}

export interface SourceConfig {
  enabledProviders: SourceProvider[];
  searchLanguage: 'zh' | 'en';
  searchRegion: string;
}

// ============================================================================
// Node Types
// ============================================================================

export interface Node {
  id: string;
  label: string;
  description: string;
  node_type: string;
  probability?: number;
  path_id?: string;
  step_number?: number;
  end_state_id?: string;
  reality_status?: "pending" | "happened" | "excluded";
  position?: { x?: number; y?: number };
  metadata?: Record<string, unknown>;
  // Time information
  predicted_time?: string;  // Predicted occurrence time (YYYY-MM or YYYY-MM-DD)
  actual_time?: string;     // Actual occurrence time (YYYY-MM-DD)
  // Source citation
  sources?: Source[];
}

export interface Edge {
  id: string;
  source: string;
  target: string;
  action_label?: string;
  probability?: number;
  // Circular edge markers
  is_cycle_edge?: boolean;
  cycle_info?: {
    cycle_path: string[];
    cycle_type: 'self_loop' | 'feedback' | 'iteration';
  };
}

export interface GraphStats {
  has_cycles: boolean;
  cycle_edges_count: number;
}

export interface SimulationResponse {
  success: boolean;
  project_id: string;
  version_id?: string;
  end_states_count: number;
  paths_count: number;
  total_tokens?: number;
  total_cost_usd?: number;
  message: string;
}

// ============================================================================
// Version Types
// ============================================================================

export interface GraphVersion {
  id: string;
  parent_version_id?: string;
  tree_id: string;
  tree_number: number;
  version_number: number;
  label?: string;
  source: "simulation" | "restructure" | "mark_reality" | "regenerate";
  version_metadata?: string;
  created_at: string;
  has_children: boolean;
}

export interface VersionTree {
  tree_id: string;
  tree_number: number;
  versions: GraphVersion[];
}

export interface VersionTreeResponse {
  project_id: string;
  current_version_id?: string;
  trees: VersionTree[];
}

export interface RestructureResponse {
  success: boolean;
  project_id: string;
  source_version_id: string;
  new_version_id?: string;
  nodes_before: number;
  nodes_after: number;
  merge_groups_count: number;
  edges_remapped: number;
  message: string;
}

export interface SimulationStatus {
  has_simulation: boolean;
  end_states_count: number;
  nodes_count: number;
  edges_count: number;
}

export interface LLMUsageStats {
  project_id: string;
  total_calls: number;
  total_input_tokens: number;
  total_output_tokens: number;
  by_stage: Record<string, { calls: number; input_tokens: number; output_tokens: number }>;
  by_model: Record<string, { calls: number; input_tokens: number; output_tokens: number }>;
}

export interface MarkRealityRequest {
  // End State First mode: better, expected, worse, different
  // Linear mode: confirmed, modified, rejected
  outcome_type: "better" | "expected" | "worse" | "different" | "confirmed" | "modified" | "rejected";
  actual_outcome?: string;
  user_notes?: string;
  new_facts?: string[];
  actual_date?: string;
}

// ============================================================================
// Linear Reasoning Types
// ============================================================================

export interface LinearConfig {
  id: string;
  project_id: string;
  max_total_steps: number;
  max_branches_per_step: number;
  search_budget: number;
  merge_frequency: number;
  merge_confidence_threshold: number;
  current_step: number;
  is_public_info_mode: boolean;
  topic: string | null;
}

export interface LinearNode {
  extra_data?: Record<string, unknown>;
  metadata?: Record<string, unknown>;
  id: string;
  label: string;
  description: string;
  node_type: string;  // 'initial', 'step'.
  probability: number;
  reasoning_step: number;
  is_frontier: boolean;
  merged_from_ids?: string[];
  reality_status?: "pending" | "happened" | "excluded";
  predicted_time?: string;  // Predicted occurrence time (ISO format)
  actual_time?: string;     // Actual occurrence time (ISO format)
  actual_outcome?: string | null; // The actual results recorded in the real-time marking
  sources?: Source[];       // Source citation
}

export interface LinearEdge {
  id: string;
  source_id: string;  // Backend returns source_id.
  target_id: string;  // Backend returns target_id.
  source?: string;    // Compatible with Edge interface (front end standardized and filled)
  target?: string;    // Compatible with Edge interface (front end standardized and filled)
  probability?: number;
}

export interface LinearStartRequest {
  initial_description?: string;
  config?: {
    max_total_steps?: number;
    max_branches_per_step?: number;
    merge_frequency?: number;
  };
}

export interface LinearStartResponse {
  success: boolean;
  project_id: string;
  initial_node_id: string;
  config: LinearConfig;
  message: string;
}

export interface LinearAdvanceRequest {
  frontier_node_ids?: string[];
  steps?: number;
}

export interface LinearStepResult {
  step_number: number;
  new_nodes: LinearNode[];
  new_edges: LinearEdge[];
  merged_nodes_count: number;
  frontier_node_ids: string[];
  llm_calls: number;
}

export interface LinearAdvanceResponse {
  success: boolean;
  step_number: number;
  new_nodes: LinearNode[];
  new_edges: LinearEdge[];
  new_frontier: string[];  // Node IDs
  merged_count: number;
  total_tokens: number;
  errors: string[];
}

export interface LinearFrontierResponse {
  project_id: string;
  current_step: number;
  frontier_nodes: LinearNode[];
}

export interface LinearStatusResponse {
  project_id: string;
  reasoning_mode: string;
  is_initialized: boolean;  // Has initialised linear reasoning
  current_step: number;
  total_nodes: number;
  total_edges: number;
  frontier_count: number;
  can_advance: boolean;  // Can we continue to move forward?
  max_steps_reached: boolean;
  config?: LinearConfig;  // Configuration information (returns when is_initialized=true)
}

export interface LinearGraphResponse {
  knowledge_graph?: unknown;
  uncertainties?: Record<string, unknown>[];
  project_id: string;
  nodes: LinearNode[];
  edges: LinearEdge[];
  frontier_node_ids: string[];
  current_step: number;
}

// ============================================================================
// Forecast Types
// ============================================================================

export interface ForecastScenario {
  id: string;
  title: string;
  description: string;
  probability: number;
  time_horizon: string;
  key_drivers: string[];
  early_signals: string[];
  impact_assessment: string;
}

export interface ForecastRequest {
  num_scenarios?: number;
}

export interface ForecastResponse {
  success: boolean;
  forecast_id: string;
  project_id: string;
  generated_at: string;
  scenarios: ForecastScenario[];
  analysis_summary: string;
  methodology_note: string;
  tokens_used: number;
  cost_usd: number;
}

export interface MarkRealityResponse {
  success: boolean;
  node_id: string;
  reality_checkpoint_id: string;
  excluded_nodes_count: number;
  excluded_paths: string[];
  message: string;
  new_version_id?: string;  // New created version ID
  auto_advanced?: boolean;
  auto_advance_status?: "advanced" | "rate_limited" | "max_steps_reached" | "failed" | "not_attempted" | "awaiting_confirmation";
  new_nodes?: Record<string, unknown>[];
  new_frontier?: string[];
}

export interface RealityCheckpoint {
  id: string;
  node_id: string;
  node_label: string;
  marked_at: string;
  actual_date?: string;
  outcome_type: string;
  user_notes?: string;
  new_facts: string[];
}

export interface NodePositionUpdate {
  node_id: string;
  x: number;
  y: number;
}

// ============================================================================
// Reality Watcher Types
// ============================================================================

export interface WatcherConfig {
  automatic_available?: boolean;
  id: string;
  project_id: string;
  is_enabled: boolean;
  schedule_type: "interval" | "cron";
  interval_hours: number;
  cron_expression?: string;
  confidence_threshold: number;
  search_keywords?: string[];
  search_language: string;
  monthly_budget_usd: number;
  current_month_cost: number;
  last_run_at?: string;
  next_run_at?: string;
  total_runs: number;
  total_marks: number;
  total_branches_added: number;
}

export interface WatcherConfigUpdate {
  schedule_type?: "interval" | "cron";
  interval_hours?: number;
  cron_expression?: string;
  confidence_threshold?: number;
  search_keywords?: string[];
  search_language?: string;
  monthly_budget_usd?: number;
}

export interface WatcherSearchSource {
  id?: string;
  title?: string;
  label?: string;
  url?: string | null;
  published_date?: string | null;
  snippet?: string;
}

export interface WatcherSearchEvent {
  id: string;
  node_id: string;
  input?: { candidate_id?: string; query?: string; search_window?: { start: string; end: string }; max_results?: number };
  output?: {
    searches?: { node_id: string; query: string; search_window: { start: string; end: string }; search_results: WatcherSearchSource[] }[];
    selected?: WatcherSearchSource[];
    error?: string;
  };
}

export interface WatcherRun {
  id: string;
  project_id: string;
  status: "pending" | "running" | "completed" | "failed";
  started_at: string;
  completed_at?: string;
  frontier_count: number;
  tokens_used: number;
  cost_usd: number;
  action?: "marked" | "marked_and_advanced" | "suggestion_added" | "added_branch" | "no_action" | "validated" | "no_important_update" | "error";
  marked_node_id?: string;
  added_node_id?: string;
  suggestion_id?: string;
  reason?: string;
  error_message?: string;
  auto_advance_status?: "advanced" | "rate_limited" | "max_steps_reached" | "failed" | "not_attempted" | "awaiting_confirmation" | "horizon_reached" | null;
  run_data?: { candidate_counts?: { current: number; previous: number }; events?: WatcherSearchEvent[] } | null;
}

export type JudgmentMode = "llm" | "jev" | "compare";

export interface RuntimeModelSettings {
  provider: "openrouter";
  generation_model: string;
  judgment_model: string;
  jev_model: string;
  judgment_mode: JudgmentMode;
  updated_at: string | null;
}

export interface ParameterDefinition { title: string; type: string; minimum: number; maximum: number; default: number; }

export interface RuntimeSettingsResponse {
  search: { provider: "tavily" | "exa"; choices: ("tavily" | "exa")[]; api_key_configured: boolean };
  linear: { values: Record<string, number>; definitions: Record<string, ParameterDefinition> };
  models: RuntimeModelSettings;
  connection: {
    provider: "openrouter";
    api_key_configured: boolean;
    generation_model_configured: boolean;
  };
  judgment: {
    mode: JudgmentMode;
    mode_is_active_in_project_workflows: boolean;
  };
  safeguards: {
    max_requests_per_process: number;
    max_reported_cost_usd_per_process: number;
    max_concurrency: number;
    max_input_chars: number;
    max_output_tokens: number;
    automatic_retries: boolean;
    transient_retry_attempts: number;
    transient_retry_delay_seconds: number;
    max_uncertain_charge_events_per_process: number;
  };
  write_access: boolean;
}

export type RuntimeSettingsUpdate = { linear?: Record<string, number>; search_provider?: "tavily" | "exa" } & Pick<
  RuntimeModelSettings,
  "generation_model" | "judgment_model" | "jev_model" | "judgment_mode"
>;

// Relevant type of recommendation
export interface WatcherSuggestion {
  id: string;
  project_id: string;
  run_id: string;
  suggestion_type: "add_node" | "update_node";
  suggested_label: string;
  suggested_description?: string;
  search_evidence?: Array<{ content: string; fetched_at: string }>;
  related_node_ids?: string[];
  status: "pending" | "accepted" | "ignored";
  resolved_at?: string;
  created_at: string;
}

export interface AcceptSuggestionRequest {
  label?: string;
  description?: string;
}

export interface AcceptSuggestionResponse {
  success: boolean;
  suggestion_id: string;
  created_node_id: string;
  message: string;
}

export interface IgnoreSuggestionResponse {
  success: boolean;
  suggestion_id: string;
  message: string;
}

export interface WatcherTriggerResponse {
  success: boolean;
  run_id: string;
  message: string;
}

export interface UpdateNodePositionsResponse {
  success: boolean;
  updated_count: number;
  message: string;
}

// ============================================================================
// Time Machine Types
// ============================================================================

export interface TimeMachineStartRequest {
  topic: string;
  context?: string;
  start_date: string;
  end_date?: string;
  step_interval_days: number;
  max_branches_per_step: number;
  confidence_threshold: number;
  search_language: "zh" | "en";
}

export interface TimeMachineStartResponse {
  success: boolean;
  run_id: string;
  project_id: string;
  total_steps: number;
  message: string;
}

export interface TimeMachineStepLog {
  step_number: number;
  time_window_start: string;
  time_window_end: string;
  action: string | null;  // marked_and_advanced | reality_injected | no_match_advanced | skipped | error
  matched_node_id: string | null;
  match_confidence: number;
  search_summary: string | null;
  reasoning: string | null;
  new_nodes_count: number;
  frontier_count: number;
}

export interface TimeMachineRunInfo {
  run_id: string;
  project_id: string;
  status: string;
  total_steps: number;
  completed_steps: number;
  total_marks: number;
  total_no_match: number;
  error_message?: string | null;
}

// ============================================================================
// API Client
// ============================================================================

class ApiClient {
  private client: AxiosInstance;

  constructor(baseURL?: string) {
    // Using unified configuration (lib/config.ts)
    this.client = axios.create({
      baseURL: baseURL || API_CONFIG.BASE_URL,
      headers: {
        "Content-Type": "application/json",
      },
      timeout: API_CONFIG.DEFAULT_TIMEOUT, // Default timeout (general operation)
    });

    // Response interceptor.
    this.client.interceptors.response.use(
      (response) => response,
      (error) => {
        console.error("API Error:", error.response?.data || error.message);
        return Promise.reject(error);
      }
    );
  }

  // ========== Health ==========

  async getHealth() {
    const response = await this.client.get("/health");
    return response.data;
  }

  // ========== Runtime settings ==========

  async getRuntimeSettings(): Promise<RuntimeSettingsResponse> {
    const response = await this.client.get("/settings/runtime");
    return response.data;
  }

  async updateRuntimeSettings(
    data: RuntimeSettingsUpdate
  ): Promise<RuntimeSettingsResponse> {
    const response = await this.client.put("/settings/runtime", data);
    return response.data;
  }

  // ========== Projects ==========

  async listProjects(): Promise<Project[]> {
    const response = await this.client.get("/projects");
    return response.data;
  }

  async getProject(projectId: string): Promise<ProjectDetail> {
    const response = await this.client.get(`/projects/${projectId}`);
    return response.data;
  }

  async createProject(data: {
    name: string;
    context: string;
    reasoning_mode: "end_state_first" | "linear";
    stakeholders: Omit<Stakeholder, "id" | "project_id">[];
    // Public information mode (linear mode is valid only)
    is_public_info_mode?: boolean;
    topic?: string;
  }): Promise<Project> {
    const response = await this.client.post("/projects", data);
    return response.data;
  }

  async updateProject(
    projectId: string,
    data: {
      name?: string;
      context?: string;
      stakeholders?: Omit<Stakeholder, "id" | "project_id">[];
    }
  ): Promise<Project> {
    const response = await this.client.patch(`/projects/${projectId}`, data);
    return response.data;
  }

  async deleteProject(projectId: string): Promise<void> {
    await this.client.delete(`/projects/${projectId}`);
  }

  async deleteProjectsBatch(
    projectIds: string[]
  ): Promise<{ deleted_count: number; failed_ids: string[] }> {
    const response = await this.client.post("/projects/batch/delete", {
      project_ids: projectIds,
    });
    return response.data;
  }

  // ========== Stakeholders ==========

  async getStakeholders(projectId: string): Promise<Stakeholder[]> {
    const response = await this.client.get(
      `/projects/${projectId}/stakeholders`
    );
    return response.data;
  }

  // ========== Simulation ==========

  async runSimulation(
    projectId: string,
    llmParams?: {
      temperature?: number;
      max_tokens?: number;
      end_states_count?: number;
      mode?: "end_state_first" | "linear";
    }
  ): Promise<SimulationResponse> {
    // Using a unified configuration timeout (lib/config.ts)
    const response = await this.client.post(
      `/projects/${projectId}/simulate`,
      llmParams || {},
      {
        timeout: API_TIMEOUTS.RUN_SIMULATION, // 10 minutes (including multiple LLM calls)
      }
    );
    return response.data;
  }

  async getSimulationStatus(projectId: string): Promise<SimulationStatus> {
    const response = await this.client.get(
      `/projects/${projectId}/simulation/status`
    );
    return response.data;
  }

  async estimateSimulationCost(projectId: string) {
    const response = await this.client.get(
      `/projects/${projectId}/simulation/estimate`
    );
    return response.data;
  }

  async getEndStates(projectId: string): Promise<EndState[]> {
    const response = await this.client.get(
      `/projects/${projectId}/end-states`
    );
    return response.data.end_states || [];
  }

  async getGraph(
    projectId: string,
    versionId?: string
  ): Promise<{
    nodes: Node[];
    edges: Edge[];
    knowledge_graph?: unknown;
    current_version_id?: string;
    end_states?: EndState[];
    context?: string;
    stakeholders?: Stakeholder[];
    reasoning_mode?: string;
    frontier_node_ids?: string[];
  }> {
    const params = versionId ? { version_id: versionId } : {};
    const response = await this.client.get(`/projects/${projectId}/paths`, {
      params,
    });
    return {
      knowledge_graph: response.data.knowledge_graph,
      nodes: response.data.nodes || [],
      edges: response.data.edges || [],
      current_version_id: response.data.current_version_id,
      end_states: response.data.end_states,
      context: response.data.context,
      stakeholders: response.data.stakeholders,
      reasoning_mode: response.data.reasoning_mode,
      frontier_node_ids: response.data.frontier_node_ids,
    };
  }

  async clearSimulation(projectId: string): Promise<void> {
    await this.client.delete(`/projects/${projectId}/simulation`);
  }

  // ========== Versions ==========

  async getVersionTrees(projectId: string): Promise<VersionTreeResponse> {
    const response = await this.client.get(`/projects/${projectId}/versions`);
    return response.data;
  }

  async checkoutVersion(projectId: string, versionId: string): Promise<void> {
    await this.client.post(
      `/projects/${projectId}/versions/${versionId}/checkout`
    );
  }

  async updateVersionLabel(
    projectId: string,
    versionId: string,
    label: string
  ): Promise<GraphVersion> {
    const response = await this.client.patch(
      `/projects/${projectId}/versions/${versionId}`,
      { label }
    );
    return response.data;
  }

  async deleteVersion(
    projectId: string,
    versionId: string
  ): Promise<{
    success: boolean;
    deleted_count: number;
    message: string;
    new_current_version_id?: string;
  }> {
    const response = await this.client.delete(
      `/projects/${projectId}/versions/${versionId}`
    );
    return response.data;
  }

  async deleteVersionTree(
    projectId: string,
    treeId: string
  ): Promise<{
    success: boolean;
    deleted_count: number;
    message: string;
    new_current_version_id?: string;
  }> {
    const response = await this.client.delete(
      `/projects/${projectId}/trees/${treeId}`
    );
    return response.data;
  }

  // ========== Restructure ==========

  async runRestructure(
    projectId: string,
    options?: {
      source_version_id?: string;
      confidence_threshold?: number;
    }
  ): Promise<RestructureResponse> {
    const response = await this.client.post(
      `/projects/${projectId}/restructure`,
      options || {},
      {
        timeout: API_TIMEOUTS.RUN_SIMULATION, // Use the same timeout
      }
    );
    return response.data;
  }

  // ========== Reality Marking ==========

  async markNodeAsReality(
    projectId: string,
    nodeId: string,
    data: MarkRealityRequest
  ): Promise<MarkRealityResponse> {
    const response = await this.client.post(
      `/projects/${projectId}/nodes/${nodeId}/mark-reality`,
      data
    );
    return response.data;
  }

  async getRealityCheckpoints(projectId: string): Promise<{
    project_id: string;
    checkpoints: RealityCheckpoint[];
  }> {
    const response = await this.client.get(
      `/projects/${projectId}/reality-checkpoints`
    );
    return response.data;
  }

  async regenerateFromReality(
    projectId: string,
    mode: "none" | "probability" | "paths" | "full" = "none"
  ): Promise<{
    success: boolean;
    project_id: string;
    mode: string;
    new_version_id?: string;
    updated_end_states_count?: number;
    new_paths_count?: number;
    errors?: string[];
    message?: string;
  }> {
    // Using a unified configuration timeout (lib/config.ts)
    const response = await this.client.post(
      `/projects/${projectId}/regenerate-from-reality`,
      { mode },
      {
        timeout: API_TIMEOUTS.REGENERATE_FROM_REALITY, // 5 min
      }
    );
    return response.data;
  }

  // ========== Node Positions ==========

  async updateNodePositions(
    projectId: string,
    positions: NodePositionUpdate[]
  ): Promise<UpdateNodePositionsResponse> {
    const response = await this.client.patch(
      `/projects/${projectId}/nodes/positions`,
      { positions }
    );
    return response.data;
  }

  async resetNodePositions(
    projectId: string
  ): Promise<UpdateNodePositionsResponse> {
    const response = await this.client.post(
      `/projects/${projectId}/nodes/positions/reset`
    );
    return response.data;
  }

  // ========== LLM Usage ==========

  async getLLMUsage(projectId: string): Promise<LLMUsageStats> {
    const response = await this.client.get(
      `/projects/${projectId}/llm-usage`
    );
    return response.data;
  }

  // ========== Linear Reasoning ==========

  async linearStart(
    projectId: string,
    data?: LinearStartRequest
  ): Promise<LinearStartResponse> {
    const response = await this.client.post(
      `/projects/${projectId}/linear/start`,
      data || {},
      {
        timeout: API_TIMEOUTS.RUN_SIMULATION,
      }
    );
    return response.data;
  }

  async linearAdvance(
    projectId: string,
    data?: LinearAdvanceRequest
  ): Promise<LinearAdvanceResponse> {
    const response = await this.client.post(
      `/projects/${projectId}/linear/advance`,
      data || {},
      {
        timeout: API_TIMEOUTS.RUN_SIMULATION,
      }
    );
    // Standardize the format of edges: ensure that the source/target field exists (mapped from source_id/target_id)
    const result = response.data as LinearAdvanceResponse;
    if (result.new_edges) {
      result.new_edges = result.new_edges.map(edge => ({
        ...edge,
        source: edge.source || edge.source_id,
        target: edge.target || edge.target_id,
      }));
    }
    return result;
  }

  async getLinearFrontier(projectId: string): Promise<LinearFrontierResponse> {
    const response = await this.client.get(
      `/projects/${projectId}/linear/frontier`
    );
    return response.data;
  }

  async getLinearStatus(projectId: string): Promise<LinearStatusResponse> {
    const response = await this.client.get(
      `/projects/${projectId}/linear/status`
    );
    return response.data;
  }

  async getLinearParameterDefinitions(projectId: string): Promise<{fields: Record<string, ParameterDefinition>; brief: {step_scale: string; as_of: string; horizon: string}}> {
    return (await this.client.get(`/projects/${projectId}/linear/parameter-definitions`)).data;
  }

  async updateLinearConfig(
    projectId: string,
    config: Partial<LinearConfig>
  ): Promise<LinearConfig> {
    const response = await this.client.put(
      `/projects/${projectId}/linear/config`,
      config
    );
    return response.data;
  }

  async getLinearGraph(projectId: string): Promise<LinearGraphResponse> {
    const response = await this.client.get(
      `/projects/${projectId}/linear/graph`
    );
    // Standardized Data Format
    const data = response.data as LinearGraphResponse;

    // Standardize the format of edges: ensure that the source/target field exists (mapped from source_id/target_id)
    if (data.edges) {
      data.edges = data.edges.map(edge => ({
        ...edge,
        source: edge.source || edge.source_id,
        target: edge.target || edge.target_id,
      }));
    }

    // Standardize the sources field of nodes: snake_case -> camelCase.
    if (data.nodes) {
      data.nodes = data.nodes.map(node => {
        node.metadata = { ...node.extra_data, ...node.metadata };
        if (node.sources && Array.isArray(node.sources)) {
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          node.sources = node.sources.map((source: any) => ({
            id: source.id,
            sourceType: source.source_type || source.sourceType || 'search_engine',
            provider: source.provider || 'tavily',
            url: source.url || '',
            title: source.title || '',
            sourceName: source.source_name || source.sourceName,
            publishedAt: source.published_at || source.publishedAt,
            snippet: source.snippet,
            relevanceScore: source.relevance_score ?? source.relevanceScore ?? 0,
          }));
        }
        return node;
      });
    }

    return data;
  }

  // ========== Forecast ==========

  async generateForecast(
    projectId: string,
    numScenarios: number = 5
  ): Promise<ForecastResponse> {
    const response = await this.client.post(
      `/projects/${projectId}/linear/forecast`,
      { num_scenarios: numScenarios },
      {
        timeout: API_TIMEOUTS.RUN_SIMULATION,
      }
    );
    return response.data;
  }

  // ========== Reality Watcher ==========

  async getWatcherConfig(projectId: string): Promise<WatcherConfig> {
    const response = await this.client.get(
      `/projects/${projectId}/watcher/config`
    );
    return response.data;
  }

  async updateWatcherConfig(
    projectId: string,
    config: WatcherConfigUpdate
  ): Promise<WatcherConfig> {
    const response = await this.client.post(
      `/projects/${projectId}/watcher/config`,
      config
    );
    return response.data;
  }

  async setWatcherEnabled(projectId: string, enabled: boolean): Promise<void> {
    await this.client.post(`/projects/${projectId}/watcher/${enabled ? "enable" : "disable"}`);
  }

  async triggerWatcher(projectId: string): Promise<WatcherTriggerResponse> {
    const response = await this.client.post(
      `/projects/${projectId}/watcher/trigger`,
      {},
      {
        timeout: API_TIMEOUTS.RUN_SIMULATION,
      }
    );
    return response.data;
  }

  async getWatcherRuns(
    projectId: string,
    limit: number = 20,
    offset: number = 0
  ): Promise<WatcherRun[]> {
    const response = await this.client.get(
      `/projects/${projectId}/watcher/runs`,
      { params: { limit, offset } }
    );
    return response.data;
  }

  async getWatcherRunDetail(
    projectId: string,
    runId: string
  ): Promise<WatcherRun> {
    const response = await this.client.get(
      `/projects/${projectId}/watcher/runs/${runId}`
    );
    return response.data;
  }

  // ========== Watcher Suggestions ==========

  async getWatcherSuggestions(
    projectId: string,
    status?: "pending" | "accepted" | "ignored",
    limit: number = 20
  ): Promise<WatcherSuggestion[]> {
    const params: Record<string, unknown> = { limit };
    if (status) {
      params.status = status;
    }
    const response = await this.client.get(
      `/projects/${projectId}/watcher/suggestions`,
      { params }
    );
    return response.data;
  }

  async acceptWatcherSuggestion(
    projectId: string,
    suggestionId: string,
    request?: AcceptSuggestionRequest
  ): Promise<AcceptSuggestionResponse> {
    const response = await this.client.post(
      `/projects/${projectId}/watcher/suggestions/${suggestionId}/accept`,
      request || {},
      {
        timeout: API_TIMEOUTS.RUN_SIMULATION,
      }
    );
    return response.data;
  }

  async ignoreWatcherSuggestion(
    projectId: string,
    suggestionId: string
  ): Promise<IgnoreSuggestionResponse> {
    const response = await this.client.post(
      `/projects/${projectId}/watcher/suggestions/${suggestionId}/ignore`
    );
    return response.data;
  }

  // ========== Time Machine ==========

  async getTimeMachineRuns(projectId: string): Promise<TimeMachineRunInfo[]> {
    const response = await this.client.get("/time-machine/runs", {
      params: { project_id: projectId },
    });
    return response.data;
  }

  async startTimeMachine(
    request: TimeMachineStartRequest
  ): Promise<TimeMachineStartResponse> {
    const response = await this.client.post("/time-machine/start", request, {
      timeout: API_TIMEOUTS.RUN_SIMULATION,
    });
    return response.data;
  }

  async getTimeMachineProgress(runId: string): Promise<TimeMachineRunInfo> {
    const response = await this.client.get(`/time-machine/runs/${runId}`);
    return response.data;
  }

  async cancelTimeMachineRun(runId: string): Promise<{ success: boolean; message: string }> {
    const response = await this.client.post(`/time-machine/runs/${runId}/cancel`);
    return response.data;
  }

  async getTimeMachineSteps(runId: string): Promise<TimeMachineStepLog[]> {
    const response = await this.client.get(`/time-machine/runs/${runId}/steps`);
    return response.data;
  }
}

// ============================================================================
// Export
// ============================================================================

const apiClient = new ApiClient(
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api"
);

export default apiClient;
