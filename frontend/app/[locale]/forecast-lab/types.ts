export interface TaskCard {
  question: string; start_date: string; end_date: string;
  scope_include: string; scope_exclude: string; resolution_criteria: string;
}
export interface ForecastState {
  as_of: string;
  brief: { target: { id: string; question: string; answers: string[]; window_start: string; window_end: string }; scope_include: string; scope_exclude: string };
  knowledge_graph: {
    entities: { id: string; name: string; type: "Actor" | "Place" | "Other" }[];
    evidence: { id: string; title: string; content: string; url?: string; published_at?: string; retrieved_at: string }[];
    facts: { id: string; statement: string; kind: "Fact" | "Capability" | "Constraint"; actor_ids: string[]; entity_ids: string[]; valid_at: string | null; relevance: string; quotes: { evidence_id: string; text: string }[] }[];
  };
  reasoning_graph: {
    forecasts: { id: string; assessed_at: string; answer: string | null; reason: string; fact_ids: string[]; inquiry_ids: string[]; limitation_evidence_ids: string[]; assumptions: string[]; revises_id?: string }[];
    inquiries: { id: string; question: string; purpose: string; status: string; answer_fact_ids: string[] }[];
    resolution: unknown;
  };
}
export interface LabEvent {
  id: string; stage: string; title: string; round: number; status: string;
  started_at: string; finished_at?: string; input: unknown; output: unknown; error?: string;
}
export interface LabRun {
  mode?: "scenarios" | "rebuild";
  scenario_graph?: ScenarioGraph;
  source_snapshot?: { run_id: string; knowledge_as_of: string; state_sha256?: string; note: string };
  id: string; status: string; round: number; error?: string; card: TaskCard;
  state: ForecastState; events: LabEvent[]; annotations: { event_id: string; field: string; observation: string; basis: string }[];
  versions: { round: number; state: ForecastState }[];
}
export interface ScenarioGraph {
  paths: { title: string; explanation: string; conjecture: string; fact_ids: string[];
    steps: { event: string; condition: string }[] }[];
  limitation: string;
}
export interface LabStatus {
  stages: Record<string, string>; generation_model: string; judgment_model: string;
  provider: string; search_provider: string; model_configured: boolean; search_configured: boolean;
  parameters: { search_results: number; selected_sources: number; source_chunk_chars: number };
  active_runs: string[];
}
