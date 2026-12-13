/**
 :: Linear reasoning control panel
 :: Propulsion and configuration of linear reasoning models for control
 *
 :: Realistically driven design:
 :: - No Advance button, boosting automatically triggered by tag reality
 :: - Show current status (waiting to mark the actual node)
 :: - Show the number of recommendations to be addressed
 */

"use client";

import { useState, useEffect } from "react";
import { useTranslations } from "next-intl";
import LinearRuntimeSettings from "./LinearRuntimeSettings";
import apiClient, {
  LinearStatusResponse,
  LinearFrontierResponse,
} from "@/lib/api";

interface LinearControlPanelProps {
  projectId: string;
  onAdvance?: () => void;  // Now it's optional, for compatibility.
  onStart?: () => void;  // Start linear reasoning (called when not initialized)
  onGraphUpdate: () => void;
  isAdvancing: boolean;
  autoAdvanceStatus?: "rate_limited" | "max_steps_reached" | "failed" | "not_attempted" | "advanced" | "awaiting_confirmation";
  isStarting?: boolean;  // Whether or not to start
  pendingSuggestionsCount?: number;
  isKG?: boolean;  // Number of recommendations pending
}

export default function LinearControlPanel({
  projectId,
  onAdvance,
  onStart,
  onGraphUpdate,
  isAdvancing,
  autoAdvanceStatus,
  isStarting = false,
  pendingSuggestionsCount = 0,
  isKG = false,
}: LinearControlPanelProps) {
  const t = useTranslations();
  const [status, setStatus] = useState<LinearStatusResponse | null>(null);
  const [frontier, setFrontier] = useState<LinearFrontierResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showConfig, setShowConfig] = useState(false);

  // Load initial status
  useEffect(() => {
    loadStatus();
  }, [projectId]);

  const loadStatus = async (showLoader = true) => {
    try {
      if (showLoader) setLoading(true);
      setError(null);
      const [statusData, frontierData] = await Promise.all([
        apiClient.getLinearStatus(projectId),
        apiClient.getLinearFrontier(projectId).catch(() => null),
      ]);
      setStatus(statusData);
      setFrontier(frontierData);
    } catch (err: any) {
      setError(err.message || "Failed to load status");
    } finally {
      setLoading(false);
    }
  };

  // Refresh status after advance completes (triggered by mark reality)
  useEffect(() => {
    if (!isAdvancing) {
      loadStatus();
    }
  }, [isAdvancing]);

  if (loading) {
    return (
      <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 p-4">
        <div className="flex items-center gap-2 text-slate-500">
          <div className="animate-spin h-4 w-4 border-2 border-slate-500 border-t-transparent rounded-full"></div>
          <span>{t("linear.loading")}</span>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-red-200 dark:border-red-800 p-4">
        <div className="text-red-600 dark:text-red-400 text-sm">{error}</div>
        <button
          onClick={() => void loadStatus()}
          className="mt-2 text-sm text-blue-600 hover:text-blue-700"
        >
          {t("common.retry")}
        </button>
      </div>
    );
  }

  // If not initialized, show the "starting" button
  if (!status || !status.is_initialized) {
    return (
      <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 p-4 space-y-4">
        {/* Header */}
        <div className="flex items-center gap-2">
          <span className="text-xl">📈</span>
          <h3 className="font-semibold text-slate-900 dark:text-white">
            {t("linear.title")}
          </h3>
        </div>

        {isKG && <LinearRuntimeSettings projectId={projectId} onSaved={()=>{void loadStatus(false);}} />}

        {/* Not initialized hint */}
        <div className="text-center py-4">
          <div className="text-4xl mb-3">🚀</div>
          <p className="text-sm text-slate-600 dark:text-slate-400 mb-4">
            {t("linear.notStarted")}
          </p>
          <button
            onClick={onStart || onAdvance}
            disabled={isStarting}
            className="px-6 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:bg-slate-400 transition-colors font-medium"
          >
            {isStarting ? (
              <span className="flex items-center justify-center gap-2">
                <span className="animate-spin h-4 w-4 border-2 border-white border-t-transparent rounded-full"></span>
                {t("linear.starting")}
              </span>
            ) : (
              <>{t("linear.start")}</>
            )}
          </button>
        </div>
      </div>
    );
  }

  const currentStep = status.current_step;
  const maxSteps = status.config?.max_total_steps;
  const progress = maxSteps ? Math.min((currentStep / maxSteps) * 100, 100) : 0;

  return (
    <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 p-4 space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span className="text-xl">📈</span>
          <h3 className="font-semibold text-slate-900 dark:text-white">
            {t("linear.title")}
          </h3>
        </div>
        {!isKG && <button
          onClick={() => setShowConfig(!showConfig)}
          className="text-slate-500 hover:text-slate-700 dark:hover:text-slate-300"
        >
          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
          </svg>
        </button>}
      </div>

      {/* Progress */}
      <div className="space-y-2">
        <div className="flex justify-between text-sm">
          <span className="text-slate-600 dark:text-slate-400">
            {t("linear.step")} {currentStep} / {maxSteps ?? "—"}
          </span>
          <span className="text-slate-600 dark:text-slate-400">
            {Math.round(progress)}%
          </span>
        </div>
        <div className="h-2 bg-slate-200 dark:bg-slate-700 rounded-full overflow-hidden">
          <div
            className="h-full transition-all duration-300 bg-blue-500"
            style={{ width: `${progress}%` }}
          />
        </div>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-3 gap-3 text-center">
        <div className="bg-slate-50 dark:bg-slate-900 rounded-lg p-2">
          <div className="text-lg font-semibold text-slate-900 dark:text-white">
            {status.total_nodes}
          </div>
          <div className="text-xs text-slate-500">{t("linear.nodes")}</div>
        </div>
        <div className="bg-slate-50 dark:bg-slate-900 rounded-lg p-2">
          <div className="text-lg font-semibold text-blue-600 dark:text-blue-400">
            {status.frontier_count}
          </div>
          <div className="text-xs text-slate-500">{t("linear.frontier")}</div>
        </div>
      </div>

      {/* Status Info - Realistic Driver Mode */}
      <div className="space-y-3">
        {/* Current status */}
        {isAdvancing ? (
          <div className="flex items-center justify-center gap-2 py-3 bg-blue-50 dark:bg-blue-900/20 rounded-lg text-blue-700 dark:text-blue-300">
            <span className="animate-spin h-4 w-4 border-2 border-blue-500 border-t-transparent rounded-full"></span>
            <span className="text-sm font-medium">{t("linear.advancing")}</span>
          </div>
        ) : autoAdvanceStatus === "awaiting_confirmation" ? (
          <div className="rounded-lg bg-blue-50 p-3 text-sm text-blue-800 dark:bg-blue-900/20 dark:text-blue-200">
            {t("kgReasoning.waiting")}
          </div>
        ) : autoAdvanceStatus === "rate_limited" ? (
          <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-800 dark:border-amber-800 dark:bg-amber-900/20 dark:text-amber-200">
            <p className="text-sm font-medium">{t("linear.advanceRateLimited")}</p>
            <p className="mt-1 text-xs">{t("linear.advanceSaved")}</p>
            <button
              onClick={onAdvance}
              disabled={!onAdvance}
              className="mt-3 rounded-md bg-amber-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-amber-800 disabled:cursor-not-allowed disabled:bg-slate-400"
            >
              {t("linear.retryAdvance")}
            </button>
          </div>
        ) : autoAdvanceStatus === "max_steps_reached" ? (
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-slate-700 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300">
            <p className="text-sm font-medium">{t("linear.maxStepsReached")}</p>
            <p className="mt-1 text-xs">{t("linear.markingSaved")}</p>
          </div>
        ) : status.can_advance ? (
          <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-800 dark:border-amber-800 dark:bg-amber-900/20 dark:text-amber-200">
            <p className="text-sm font-medium">{t("linear.advancePending")}</p>
            <p className="mt-1 text-xs">{t("linear.advanceSaved")}</p>
            <button
              onClick={onAdvance}
              disabled={!onAdvance}
              className="mt-3 rounded-md bg-amber-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-amber-800 disabled:cursor-not-allowed disabled:bg-slate-400"
            >
              {t("linear.retryAdvance")}
            </button>
          </div>
        ) : (
          <div className="flex items-center justify-center gap-2 py-3 bg-amber-50 dark:bg-amber-900/20 rounded-lg text-amber-700 dark:text-amber-300">
            <span className="text-lg">⏳</span>
            <span className="text-sm font-medium">{t("linear.waitingForMark")}</span>
          </div>
        )}

        {/* Pending recommendations */}
        {pendingSuggestionsCount > 0 && (
          <div className="flex items-center justify-center gap-2 py-2 bg-yellow-50 dark:bg-yellow-900/20 rounded-lg text-yellow-700 dark:text-yellow-300 border border-yellow-200 dark:border-yellow-800">
            <span className="text-lg">⚠️</span>
            <span className="text-sm">
              {t("linear.pendingSuggestions", { count: pendingSuggestionsCount })}
            </span>
          </div>
        )}
      </div>

      {isKG && status.is_initialized && <LinearRuntimeSettings projectId={projectId} onSaved={()=>{void loadStatus(false);}} />}

      {/* Config Panel */}
      {!isKG && showConfig && status.config && (
        <div className="border-t border-slate-200 dark:border-slate-700 pt-4 mt-4 space-y-3">
          <h4 className="text-sm font-medium text-slate-700 dark:text-slate-300">
            {t("linear.config")}
          </h4>
          <div className="grid grid-cols-2 gap-3 text-sm">
            <div>
              <span className="text-slate-500">{t("linear.maxSteps")}:</span>
              <span className="ml-2 text-slate-900 dark:text-white">
                {status.config.max_total_steps}
              </span>
            </div>
            <div>
              <span className="text-slate-500">{t("linear.branches")}:</span>
              <span className="ml-2 text-slate-900 dark:text-white">
                {status.config.max_branches_per_step}
              </span>
            </div>
            <div>
              <span className="text-slate-500">{t("linear.mergeFreq")}:</span>
              <span className="ml-2 text-slate-900 dark:text-white">
                {status.config.merge_frequency === 0
                  ? t("linear.disabled")
                  : t("linear.everyNSteps", { n: status.config.merge_frequency })}
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
