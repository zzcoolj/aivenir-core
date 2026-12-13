/**
 * API Client with Enhanced Error Handling
 *
 * Unified API client, provides:
 :: Automatic error-processing
 :: Request/response interception
 :: Type security
 * - Friendly miscommunications
 */

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";

/**
 * API Error response interface (consistent with the backend)
 */
export interface APIErrorResponse {
  error_code: string;
  message: string;
  details?: Record<string, any>;
  path?: string;
}

/**
 * Custom API error class
 */
export class APIError extends Error {
  constructor(
    public statusCode: number,
    public errorCode: string,
    message: string,
    public details?: Record<string, any>,
    public path?: string
  ) {
    super(message);
    this.name = "APIError";
  }

  /**
   :: Retrieving user-friendly error messages
   */
  getUserMessage(): string {
    // Can not get message: %s %s
    const friendlyMessages: Record<string, string> = {
      ERR_2001: "No specified item found",
      ERR_2002: "Failed to create project",
      ERR_2003: "Update failed",
      ERR_4001: "No specified finals found",
      ERR_4002: "Failed to generate final, try again",
      ERR_5001: "Node specified not found",
      ERR_6002: "Failed to generate path, please try again",
      ERR_7001: "LLM Call timeout, please try again later.",
      ERR_7002: "Requests are too frequent. Please try again later.",
      ERR_7003: "LLM Response format error",
      ERR_8001: "Database operation failed",
      ERR_1001: "The request for data verification failed, please check the input.",
    };

    return friendlyMessages[this.errorCode] || this.message;
  }

  /**
   :: To judge whether it is a re-testable error
   */
  isRetryable(): boolean {
    const retryableCodes = [
      "ERR_7001", // LLM timeout
      "ERR_7002", // Rate limit
      "ERR_8001", // Database error
    ];
    return (
      retryableCodes.includes(this.errorCode) ||
      this.statusCode >= 500 ||
      this.statusCode === 429
    );
  }
}

/**
 * API client configuration
 */
interface APIClientConfig {
  timeout?: number;
  headers?: Record<string, string>;
}

/**
 * Create API request
 */
async function request<T>(
  endpoint: string,
  options: RequestInit = {},
  config: APIClientConfig = {}
): Promise<T> {
  const { timeout = 30000, headers: customHeaders = {} } = config;

  const url = `${API_BASE_URL}${endpoint}`;

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeout);

  try {
    const response = await fetch(url, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...customHeaders,
        ...options.headers,
      },
      signal: controller.signal,
    });

    clearTimeout(timeoutId);

    // Process successful responses (2xx)
    if (response.ok) {
      // 204 No Content - No need to parse JSON.
      if (response.status === 204) {
        return undefined as T;
      }

      const data = await response.json();
      return data as T;
    }

    // Process error response
    let errorData: APIErrorResponse;

    try {
      errorData = await response.json();
    } catch {
      // If the response is not JSON, use a generic error.
      throw new APIError(
        response.status,
        "ERR_UNKNOWN",
        `HTTP ${response.status}: ${response.statusText}`,
        {},
        endpoint
      );
    }

    // Excused a structured API error.
    throw new APIError(
      response.status,
      errorData.error_code,
      errorData.message,
      errorData.details,
      errorData.path || endpoint
    );
  } catch (error) {
    clearTimeout(timeoutId);

    // Processing known APIError.
    if (error instanceof APIError) {
      throw error;
    }

    // Process network errors and timeout
    if (error instanceof Error) {
      if (error.name === "AbortError") {
        throw new APIError(
          408,
          "ERR_TIMEOUT",
          `Request Timeout (Performance)${timeout}ms)`,
          { timeout },
          endpoint
        );
      }

      // Network error
      throw new APIError(
        0,
        "ERR_NETWORK",
        "Network connection failed. Check your network",
        { originalError: error.message },
        endpoint
      );
    }

    // Unknown error
    throw new APIError(500, "ERR_UNKNOWN", "Unknown error occurred", {}, endpoint);
  }
}

/**
 * API client method
 */
export const apiClient = {
  get: <T>(endpoint: string, config?: APIClientConfig) =>
    request<T>(endpoint, { method: "GET" }, config),

  post: <T>(endpoint: string, data?: any, config?: APIClientConfig) =>
    request<T>(
      endpoint,
      {
        method: "POST",
        body: data ? JSON.stringify(data) : undefined,
      },
      config
    ),

  patch: <T>(endpoint: string, data?: any, config?: APIClientConfig) =>
    request<T>(
      endpoint,
      {
        method: "PATCH",
        body: data ? JSON.stringify(data) : undefined,
      },
      config
    ),

  put: <T>(endpoint: string, data?: any, config?: APIClientConfig) =>
    request<T>(
      endpoint,
      {
        method: "PUT",
        body: data ? JSON.stringify(data) : undefined,
      },
      config
    ),

  delete: <T>(endpoint: string, config?: APIClientConfig) =>
    request<T>(endpoint, { method: "DELETE" }, config),
};

/**
 * Processing the incorrect auxiliary function for API
 */
export function handleAPIError(error: unknown): {
  message: string;
  isRetryable: boolean;
  errorCode?: string;
} {
  if (error instanceof APIError) {
    return {
      message: error.getUserMessage(),
      isRetryable: error.isRetryable(),
      errorCode: error.errorCode,
    };
  }

  if (error instanceof Error) {
    return {
      message: error.message,
      isRetryable: false,
    };
  }

  return {
    message: "Unknown error occurred",
    isRetryable: false,
  };
}

/**
 :: Validation of error details extractor
 */
export function extractValidationErrors(
  error: unknown
): Array<{ field: string; message: string }> {
  if (
    error instanceof APIError &&
    error.errorCode === "ERR_1001" &&
    error.details?.errors
  ) {
    return error.details.errors;
  }
  return [];
}
