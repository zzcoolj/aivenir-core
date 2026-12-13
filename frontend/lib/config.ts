/**
 * Frontend configuration generated from config.yaml
 *
 * ⚠️ Do not manually edit this file!
 *    Please modify the config.yaml in the root directory, then run:
 *    python scripts/apply_config.py
 */

// ============================================================================
// API Basic configuration (automatically generated)
// ============================================================================

export const API_CONFIG = {
  BASE_URL: process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api",
  DEFAULT_TIMEOUT: 30000,
};

// ============================================================================
// API timeouts in milliseconds
// ============================================================================

export const API_TIMEOUTS = {
  RUN_SIMULATION: 900000,
  REGENERATE_FROM_REALITY: 600000,
  CRUD_OPERATIONS: 30000,
  MARK_REALITY: 30000,
  AI_GUIDE: 120000,
  AI_GUIDE_SEARCH: 300000,
};

// ============================================================================
// Retry configuration (automatically generated)
// ============================================================================

export const RETRY_CONFIG = {
  ENABLED: false,
  MAX_RETRIES: 3,
  INITIAL_DELAY: 1000,
  BACKOFF_MULTIPLIER: 2.0,
  RETRYABLE_STATUS_CODES: [408, 429, 500, 502, 503, 504],
};

// ============================================================================
// Application configuration
// ============================================================================

export const APP_CONFIG = {
  APP_NAME: "Aivenir",
  DEFAULT_LANGUAGE: "zh-CN",
  PROJECTS_PER_PAGE: 10,
};

// ============================================================================
// Auxiliary function
// ============================================================================

export function getTimeoutForOperation(
  operation: "runSimulation" | "regenerate" | "crud" | "markReality" | "default"
): number {
  const timeouts = {
    runSimulation: API_TIMEOUTS.RUN_SIMULATION,
    regenerate: API_TIMEOUTS.REGENERATE_FROM_REALITY,
    crud: API_TIMEOUTS.CRUD_OPERATIONS,
    markReality: API_TIMEOUTS.MARK_REALITY,
    default: API_CONFIG.DEFAULT_TIMEOUT,
  };
  return timeouts[operation] || API_CONFIG.DEFAULT_TIMEOUT;
}

export function getConfigSummary(): string {
  return `
API Configuration Summary (from config.yaml):
  Base URL: ${API_CONFIG.BASE_URL}
  Default Timeout: ${API_CONFIG.DEFAULT_TIMEOUT / 1000}s

  Operation Timeouts:
    - Run Simulation: ${API_TIMEOUTS.RUN_SIMULATION / 1000}s
    - Regenerate: ${API_TIMEOUTS.REGENERATE_FROM_REALITY / 1000}s
    - CRUD Operations: ${API_TIMEOUTS.CRUD_OPERATIONS / 1000}s

  Retry:
    - Enabled: ${RETRY_CONFIG.ENABLED}
    - Max Retries: ${RETRY_CONFIG.MAX_RETRIES}
  `;
}

if (process.env.NODE_ENV === "development") {
  console.log("📋 Frontend Configuration Loaded (from config.yaml):");
  console.log(getConfigSummary());
}
