/**
 * Shared types for Aivenir components
 */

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
  metadata?: Record<string, any>;
  is_auto_detected_end?: boolean;
}

export interface Edge {
  id: string;
  source: string;
  target: string;
  action_label?: string;
  probability?: number;
  is_cycle_edge?: boolean;
  cycle_info?: {
    cycle_path: string[];
    cycle_type: 'self_loop' | 'feedback' | 'iteration';
  };
}

export interface EndState {
  id: string;
  project_id: string;
  label: string;
  description: string;
  probability: number;
  desirability?: number;
  time_to_reach?: string;
  key_indicators?: string[];
}

export interface NodePositionUpdate {
  node_id: string;
  x: number;
  y: number;
}
