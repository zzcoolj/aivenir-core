/**
 * useAPI Hook
 *
 * Custom Hook combining with the API client and Toast communication
 :: Provide uniform error-processing and loading status management
 */

import { useState, useCallback } from "react";
import { apiClient, handleAPIError, APIError } from "./api-client";
import { ToastType } from "../components/Toast";

/**
 * API Request options
 */
interface UseAPIOptions {
  onSuccess?: (data: any) => void;
  onError?: (error: APIError | Error) => void;
  showSuccessToast?: boolean;
  showErrorToast?: boolean;
  successMessage?: string;
  errorMessage?: string;
}

/**
 * API Hook return type
 */
interface UseAPIReturn<T> {
  data: T | null;
  loading: boolean;
  error: Error | null;
  execute: (...args: any[]) => Promise<T | null>;
  reset: () => void;
}

/**
 * Use the custom Hook with API
 */
export function useAPI<T = any>(
  apiFunction: (...args: any[]) => Promise<T>,
  options: UseAPIOptions = {}
): UseAPIReturn<T> {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  const execute = useCallback(
    async (...args: any[]): Promise<T | null> => {
      setLoading(true);
      setError(null);

      try {
        const result = await apiFunction(...args);
        setData(result);

        // Revert successfully
        if (options.onSuccess) {
          options.onSuccess(result);
        }

        return result;
      } catch (err) {
        const error = err as Error;
        setError(error);

        // Errorback
        if (options.onError) {
          options.onError(error);
        }

        return null;
      } finally {
        setLoading(false);
      }
    },
    [apiFunction, options]
  );

  const reset = useCallback(() => {
    setData(null);
    setError(null);
    setLoading(false);
  }, []);

  return {
    data,
    loading,
    error,
    execute,
    reset,
  };
}

/**
 * Use API and automatically display Toast notifications.
 */
export function useAPIWithToast<T = any>(
  apiFunction: (...args: any[]) => Promise<T>,
  toastHandlers: {
    showToast: (
      type: ToastType,
      message: string,
      title?: string,
      duration?: number
    ) => void;
  },
  options: UseAPIOptions = {}
): UseAPIReturn<T> {
  const {
    showSuccessToast = true,
    showErrorToast = true,
    successMessage,
    errorMessage,
  } = options;

  return useAPI<T>(apiFunction, {
    ...options,
    onSuccess: (data) => {
      if (showSuccessToast && successMessage) {
        toastHandlers.showToast("success", successMessage);
      }
      if (options.onSuccess) {
        options.onSuccess(data);
      }
    },
    onError: (error) => {
      if (showErrorToast) {
        const { message } = handleAPIError(error);
        toastHandlers.showToast(
          "error",
          errorMessage || message,
          "Operation failed"
        );
      }
      if (options.onError) {
        options.onError(error);
      }
    },
  });
}

/**
 * Example: API functions related to the project
 */
export const projectAPI = {
  /**
   :: Access to all projects
   */
  getProjects: () => apiClient.get<any[]>("/api/projects"),

  /**
   :: Obtain project details
   */
  getProject: (id: string) => apiClient.get<any>(`/api/projects/${id}`),

  /**
   :: Creation of projects
   */
  createProject: (data: any) => apiClient.post<any>("/api/projects", data),

  /**
   :: Update projects
   */
  updateProject: (id: string, data: any) =>
    apiClient.patch<any>(`/api/projects/${id}`, data),

  /**
   :: Delete items
   */
  deleteProject: (id: string) => apiClient.delete(`/api/projects/${id}`),
};

/**
 * Example: Simulate related API functions
 */
export const simulationAPI = {
  /**
   :: Run simulations
   */
  runSimulation: (projectId: string, params?: any) =>
    apiClient.post<any>(`/api/projects/${projectId}/simulate`, params, {
      timeout: 120000, // 2 minutes
    }),

  /**
   :: Get a state of simulation
   */
  getSimulationStatus: (projectId: string) =>
    apiClient.get<any>(`/api/projects/${projectId}/simulation/status`),

  /**
   :: Get a final list
   */
  getEndStates: (projectId: string) =>
    apiClient.get<any>(`/api/projects/${projectId}/end-states`),

  /**
   :: Access to path data
   */
  getPaths: (projectId: string, endStateId?: string) => {
    const query = endStateId ? `?end_state_id=${endStateId}` : "";
    return apiClient.get<any>(`/api/projects/${projectId}/paths${query}`);
  },

  /**
   :: Mark nodes as a reality
   */
  markNodeAsReality: (projectId: string, nodeId: string, data: any) =>
    apiClient.post<any>(
      `/api/projects/${projectId}/nodes/${nodeId}/mark-reality`,
      data
    ),

  /**
   :: Realistically based regeneration
   */
  regenerateFromReality: (projectId: string) =>
    apiClient.post<any>(`/api/projects/${projectId}/regenerate-from-reality`, {
      timeout: 120000, // 2 minutes
    }),
};
