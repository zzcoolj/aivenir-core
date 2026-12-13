export interface Brief { question: string; scope: { include: string; exclude: string }; as_of: string; horizon: string; step_scale: string }
export interface SourceReview { status: "reviewed" | "read_failed"; reason?: string; skipped_judge_segments?: number[]; chunk_ranges?: {index:number;start:number;end:number;source_chars:number}[]; extraction?: { nodes: (Entity & { quote: string })[]; edges: (Relation & { quote: string })[] }; accepted_ids?: string[]; rejected?: { id: string; reason: string; judge_decision: string }[] }
export interface Evidence { id: string; type: "Evidence"; label: string; kind: "user" | "search"; content: string; url?: string | null; published_date?: string | null; retrieved_at?: string | null; review?: SourceReview | null }
export interface Entity { id: string; type: "Actor" | "Capability" | "Constraint" | "Fact"; label: string; description: string; evidence_ids: string[]; valid_date?: string | null; quotes?: { source_id: string; text: string }[] }
export interface Relation { source: string; type: "has_capability" | "constrained_by" | "about"; target: string; evidence_ids: string[] }
export interface Initialization {
  brief: Brief;
  knowledge_graph: { nodes: (Entity | Evidence)[]; edges: Relation[] };
  uncertainties: {id:string;question:string;status:"open"|"resolved";resolution?:Record<string,unknown>|null}[];
}
export interface Draft { name: string; initialization: Initialization }
