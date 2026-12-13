/**
 * AI Guided project creation - Type definition
 */

// ============================================================================
// Phase
// ============================================================================

export type AIGuidePhase =
  | "idle"        // Initial state, no dialogue
  | "chatting"    // Dialogue ongoing
  | "extracting"  // AI is extracting structured data.
  | "preview";    // Show the extraction results for user review

// ============================================================================
// Conversation
// ============================================================================

export interface ConversationMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  timestamp: Date;
}

// ============================================================================
// AI Guide State
// ============================================================================

export interface AIGuideState {
  phase: AIGuidePhase;
  messages: ConversationMessage[];
  completenessScore: number;
  missingInfo: string[];
  extractedData: ExtractedProjectData | null;
  isLoading: boolean;
  error: string | null;

}

// ============================================================================
// Extracted Data
// ============================================================================

export interface ExtractedStakeholder {
  name: string;
  leverage: number;
  leverageExplanation: string;
  resistance: number;
  resistanceExplanation: string;
  relationship: number;
  relationshipExplanation: string;
  hiddenAgenda: string;
}

export interface ExtractedProjectData {
  name: string;
  name_english?: string | null;
  context: string;
  stakeholders: ExtractedStakeholder[];
  extractionConfidence: number;
  warnings: string[];
}

// ============================================================================
// Form Data (for editing confirmation after extraction for AI)
// ============================================================================

export interface StakeholderFormData {
  name: string;
  leverage: number;
  resistance: number;
  relationship: number;
  hidden_agenda: string;
  // AI Explanation (only exists after being extracted from AI)
  _leverageExplanation?: string;
  _resistanceExplanation?: string;
  _relationshipExplanation?: string;
}

export interface ProjectFormData {
  name: string;
  context: string;
  reasoning_mode: "end_state_first";
  stakeholders: StakeholderFormData[];
}

// ============================================================================
// API Types
// ============================================================================

export interface ChatRequest {
  message: string;
  conversation_history: Array<{
    role: string;
    content: string;
  }>;
}

export interface ChatResponse {
  ai_message: string;
  completeness_score: number;
  missing_info: string[];
  ready_for_extraction: boolean;
}

export interface ExtractRequest {
  messages: Array<{ role: "user" | "assistant"; content: string }>;
  force_extract: boolean;
}

export interface ExtractResponse {
  success: boolean;
  name: string;
  name_english?: string | null;
  context: string;
  stakeholders: Array<{
    name: string;
    leverage: number;
    leverage_explanation: string;
    resistance: number;
    resistance_explanation: string;
    relationship: number;
    relationship_explanation: string;
    hidden_agenda: string;
  }>;
  extraction_confidence: number;
  warnings: string[];
  raw_extraction?: Record<string, unknown> | null;
}

// ============================================================================
// Utility Functions
// ============================================================================

/**
 :: Conversion of extracted stakeholder data into form forms
 */
export function extractedToFormStakeholder(
  extracted: ExtractedStakeholder
): StakeholderFormData {
  return {
    name: extracted.name,
    leverage: extracted.leverage,
    resistance: extracted.resistance,
    relationship: extracted.relationship,
    hidden_agenda: extracted.hiddenAgenda,
    _leverageExplanation: extracted.leverageExplanation,
    _resistanceExplanation: extracted.resistanceExplanation,
    _relationshipExplanation: extracted.relationshipExplanation,
  };
}

/**
 * Create default AI Guide status
 */
export function createInitialAIGuideState(): AIGuideState {
  return {
    phase: "idle",
    messages: [],
    completenessScore: 0,
    missingInfo: [],
    extractedData: null,
    isLoading: false,
    error: null,

  };
}

/**
 * Create default form data
 */
export function createInitialFormData(): ProjectFormData {
  return {
    name: "",
    context: "",
    reasoning_mode: "end_state_first",
    stakeholders: [
      {
        name: "",
        leverage: 5,
        resistance: 5,
        relationship: 5,
        hidden_agenda: "",
      },
    ],
  };
}
