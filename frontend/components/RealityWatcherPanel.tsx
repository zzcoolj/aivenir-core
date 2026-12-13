/*:: The reality check panel: controls the expiration validation, and looks at execution records and actual search details. */

"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import { useTranslations } from "next-intl";
import apiClient, { WatcherConfig, WatcherRun, WatcherConfigUpdate } from "@/lib/api";

import WatcherSearchDetails from "./WatcherSearchDetails";

interface RealityWatcherPanelProps {
  projectId: string;
  onRunComplete?: () => void;
  onRetryAdvance?: () => void;
}

export default function RealityWatcherPanel({
  projectId,
  onRunComplete,
  onRetryAdvance,
}: RealityWatcherPanelProps) {
  const t = useTranslations();
  const [config, setConfig] = useState<WatcherConfig | null>(null);
  const [recentRuns, setRecentRuns] = useState<WatcherRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [triggering, setTriggering] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const [showConfig, setShowConfig] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveStatus, setSaveStatus] = useState<"idle" | "success" | "error">("idle");
  const saveTimeoutRef = useRef<NodeJS.Timeout | null>(null);

  // Load config and recent runs
  const loadData = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const [configData, runsData] = await Promise.all([
        apiClient.getWatcherConfig(projectId),
        apiClient.getWatcherRuns(projectId, 5),
      ]);
      setConfig(configData);
      setRecentRuns(runsData);
    } catch (err: unknown) {
      const error = err as { response?: { data?: { message?: string; detail?: string } }; message?: string };
      setError(error.response?.data?.message || error.message || "Failed to load watcher data");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // Cleanup save timeout on unmount
  useEffect(() => {
    return () => {
      if (saveTimeoutRef.current) {
        clearTimeout(saveTimeoutRef.current);
      }
    };
  }, []);

  // Save config update with debounce
  const saveConfig = useCallback(async (updates: WatcherConfigUpdate) => {
    setSaving(true);
    setSaveStatus("idle");

    try {
      const updatedConfig = await apiClient.updateWatcherConfig(projectId, updates);
      setConfig(updatedConfig);
      setSaveStatus("success");

      // Clear success status after 2 seconds
      if (saveTimeoutRef.current) {
        clearTimeout(saveTimeoutRef.current);
      }
      saveTimeoutRef.current = setTimeout(() => {
        setSaveStatus("idle");
      }, 2000);
    } catch (err: unknown) {
      const error = err as { response?: { data?: { message?: string; detail?: string } }; message?: string };
      setError(error.response?.data?.message || error.message || t("watcher.saveFailed"));
      setSaveStatus("error");
    } finally {
      setSaving(false);
    }
  }, [projectId, t]);

  // Manual trigger with polling for completion
  const handleTrigger = async () => {
    setTriggering(true);
    setError(null);

    try {
      const triggerResponse = await apiClient.triggerWatcher(projectId);
      const runId = triggerResponse.run_id;

      // Poll for run completion
      const pollInterval = 2000; // 2 seconds
      const maxPolls = 60; // Max 2 minutes
      let polls = 0;

      const pollForCompletion = async (): Promise<void> => {
        polls++;
        const runsData = await apiClient.getWatcherRuns(projectId, 5);
        setRecentRuns(runsData);

        // Find the triggered run
        const run = runsData.find((r) => r.id === runId);

        if (run && (run.status === "completed" || run.status === "failed")) {
          // Run finished
          setTriggering(false);
          if (run.status === "completed") {
            onRunComplete?.();
          }
          return;
        }

        if (polls < maxPolls) {
          // Continue polling
          await new Promise((resolve) => setTimeout(resolve, pollInterval));
          return pollForCompletion();
        } else {
          // Timeout
          setTriggering(false);
          setError("Watcher run timed out");
        }
      };

      await pollForCompletion();
    } catch (err: unknown) {
      const error = err as { response?: { data?: { message?: string; detail?: string } }; message?: string };
      setError(error.response?.data?.message || error.response?.data?.detail || error.message || "Failed to trigger watcher");
      setTriggering(false);
    }
  };

  const lastAutomaticRun = useRef<string | null>(null);
  useEffect(() => {
    if (!config?.automatic_available || !config.is_enabled) return;
    const timer = setInterval(async () => {
      try {
        const runs = await apiClient.getWatcherRuns(projectId);
        const latest = runs[0];
        const tag = latest ? `${latest.id}:${latest.status}` : "none";
        if (lastAutomaticRun.current && lastAutomaticRun.current !== tag &&
            latest && ["completed", "failed"].includes(latest.status)) onRunComplete?.();
        lastAutomaticRun.current = tag;
        setRecentRuns(runs);
      } catch { /* Polling leaves the current display available. */ }
    }, 10000);
    return () => clearInterval(timer);
  }, [config?.automatic_available, config?.is_enabled, projectId, onRunComplete]);

  // Format relative time
  const formatRelativeTime = (dateStr: string | undefined) => {
    if (!dateStr) return "-";
    const date = new Date(dateStr);
    const now = new Date();
    const diffMs = now.getTime() - date.getTime();
    const diffMins = Math.floor(diffMs / 60000);
    const diffHours = Math.floor(diffMins / 60);
    const diffDays = Math.floor(diffHours / 24);

    if (diffMins < 1) return t("watcher.justNow");
    if (diffMins < 60) return t("watcher.minutesAgo", { n: diffMins });
    if (diffHours < 24) return t("watcher.hoursAgo", { n: diffHours });
    return t("watcher.daysAgo", { n: diffDays });
  };

  // Get action display
  const getActionDisplay = (run: WatcherRun) => {
    if (run.action === "marked" && run.auto_advance_status === "rate_limited") {
      return { icon: "⚠️", label: t("watcher.actionMarkedNeedsRetry"), color: "text-amber-600" };
    }
    const action = run.action;
    switch (action) {
      case "validated":
        return { icon: "✓", label: t("watcher.actionValidated"), color: "text-green-600" };
      case "no_important_update":
        return { icon: "○", label: t("watcher.actionNoUpdate"), color: "text-slate-500" };
      case "marked_and_advanced":
        return { icon: "✅", label: t("watcher.actionMarked"), color: "text-green-600" };
      case "marked":
        return { icon: "✓", label: t("watcher.actionMarkedOnly"), color: "text-amber-600" };
      case "added_branch":
        return { icon: "🌿", label: t("watcher.actionBranch"), color: "text-blue-600" };
      case "no_action":
        return { icon: "⏸️", label: t("watcher.actionNone"), color: "text-slate-500" };
      default:
        return { icon: "⏳", label: t("watcher.actionPending"), color: "text-yellow-600" };
    }
  };

  // Get status display
  const getStatusDisplay = (status: string) => {
    switch (status) {
      case "completed":
        return { color: "bg-green-100 text-green-800 dark:bg-green-900 dark:text-green-200" };
      case "failed":
        return { color: "bg-red-100 text-red-800 dark:bg-red-900 dark:text-red-200" };
      case "running":
        return { color: "bg-blue-100 text-blue-800 dark:bg-blue-900 dark:text-blue-200" };
      default:
        return { color: "bg-slate-100 text-slate-800 dark:bg-slate-800 dark:text-slate-200" };
    }
  };

  if (loading) {
    return (
      <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 p-4">
        <div className="flex items-center gap-2 text-slate-500">
          <div className="animate-spin h-4 w-4 border-2 border-slate-500 border-t-transparent rounded-full"></div>
          <span>{t("watcher.loading")}</span>
        </div>
      </div>
    );
  }

  if (error && !config) {
    return (
      <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-red-200 dark:border-red-800 p-4">
        <div className="text-red-600 dark:text-red-400 text-sm">{error}</div>
        <button
          onClick={loadData}
          className="mt-2 text-sm text-blue-600 hover:text-blue-700"
        >
          {t("common.retry")}
        </button>
      </div>
    );
  }

  if (!config) return null;

  return (
    <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 p-4 space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span className="text-xl">👁️</span>
          <h3 className="font-semibold text-slate-900 dark:text-white">
            {t("watcher.title")}
          </h3>
        </div>
        <div className="flex items-center gap-2">
          {/* Config toggle */}
          <button
            hidden={config.automatic_available}
            onClick={() => setShowConfig(!showConfig)}
            className="text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 p-1"
            title={t("watcher.settings")}
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
            </svg>
          </button>
        </div>
      </div>

      <div className="px-3 py-2 bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg">
        <span className="text-sm text-slate-700 dark:text-slate-300">
          {t(config.automatic_available ? "watcher.dueDescription" : "watcher.manualStatus")}
        </span>
      </div>

      {/* Error message */}
      {error && (
        <div className="px-3 py-2 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg">
          <span className="text-sm text-red-600 dark:text-red-400">{error}</span>
        </div>
      )}

      {/* Stats */}
      <div className="grid grid-cols-3 gap-3 text-center">
        <div className="bg-slate-50 dark:bg-slate-900 rounded-lg p-2">
          <div className="text-lg font-semibold text-slate-900 dark:text-white">
            {config.total_runs}
          </div>
          <div className="text-xs text-slate-500">{t("watcher.totalRuns")}</div>
        </div>
        <div className="bg-slate-50 dark:bg-slate-900 rounded-lg p-2">
          <div className="text-lg font-semibold text-green-600 dark:text-green-400">
            {config.total_marks}
          </div>
          <div className="text-xs text-slate-500">{t("watcher.totalMarks")}</div>
        </div>
        <div className="bg-slate-50 dark:bg-slate-900 rounded-lg p-2">
          <div className="text-lg font-semibold text-blue-600 dark:text-blue-400">
            {config.total_branches_added}
          </div>
          <div className="text-xs text-slate-500">{t("watcher.totalBranches")}</div>
        </div>
      </div>

      {config.automatic_available && <div className="space-y-2 rounded border p-3 text-sm">
        <p>{t("watcher.dueDescription")}</p>
        <button disabled={saving} className="rounded border px-3 py-2 disabled:opacity-50" onClick={async()=>{
          setSaving(true);
          try { await apiClient.setWatcherEnabled(projectId,!config.is_enabled); await loadData(); }
          catch(error: unknown) { const e=error as {response?:{data?:{detail?:string;message?:string}};message?:string}; setError(e.response?.data?.detail || e.response?.data?.message || e.message || t("common.error")); }
          finally { setSaving(false); }
        }}>{t(config.is_enabled ? "watcher.disableDue" : "watcher.enableDue")}</button>
        {config.next_run_at && <p>{t("watcher.dueTime")} {new Date(config.next_run_at+(/Z|[+-]\d\d:\d\d$/.test(config.next_run_at)?"":"Z")).toLocaleString()}</p>}
      </div>}
      {/* Manual Trigger Button */}
      <button
        onClick={handleTrigger}
        disabled={triggering}
        className="w-full px-4 py-2 bg-purple-600 text-white rounded-lg hover:bg-purple-700 disabled:bg-slate-400 disabled:cursor-not-allowed transition-colors font-medium text-sm"
      >
        {triggering ? (
          <span className="flex items-center justify-center gap-2">
            <span className="animate-spin h-4 w-4 border-2 border-white border-t-transparent rounded-full"></span>
            {t("watcher.running")}
          </span>
        ) : (
          <>🔍 {t("watcher.triggerNow")}</>
        )}
      </button>

      {/* Config Panel */}
      {showConfig && !config.automatic_available && (
        <div className="border-t border-slate-200 dark:border-slate-700 pt-4 mt-4 space-y-4">
          <div className="flex items-center justify-between">
            <h4 className="text-sm font-medium text-slate-700 dark:text-slate-300">
              {t("watcher.configTitle")}
            </h4>
            {saving && (
              <span className="text-xs text-slate-500">{t("watcher.saving")}</span>
            )}
            {saveStatus === "success" && !saving && (
              <span className="text-xs text-green-600">{t("watcher.saveSuccess")}</span>
            )}
          </div>

          <div className="space-y-3">
            {/* Threshold */}
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1">
                <span className="text-sm text-slate-600 dark:text-slate-400">
                  {t("watcher.threshold")}
                </span>
                <span
                  className="text-slate-400 dark:text-slate-500 cursor-help text-xs"
                  title={t("watcher.thresholdTooltip")}
                >
                  ⓘ
                </span>
              </div>
              <select
                value={config.confidence_threshold}
                onChange={(e) => saveConfig({ confidence_threshold: Number(e.target.value) })}
                disabled={saving}
                className="text-sm bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded px-2 py-1 text-slate-900 dark:text-white disabled:opacity-50"
              >
                <option value={0.5}>50%</option>
                <option value={0.6}>60%</option>
                <option value={0.7}>70%</option>
                <option value={0.8}>80%</option>
                <option value={0.9}>90%</option>
              </select>
            </div>

            {/* Language */}
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1">
                <span className="text-sm text-slate-600 dark:text-slate-400">
                  {t("watcher.language")}
                </span>
                <span
                  className="text-slate-400 dark:text-slate-500 cursor-help text-xs"
                  title={t("watcher.languageTooltip")}
                >
                  ⓘ
                </span>
              </div>
              <select
                value={config.search_language}
                onChange={(e) => saveConfig({ search_language: e.target.value })}
                disabled={saving}
                className="text-sm bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded px-2 py-1 text-slate-900 dark:text-white disabled:opacity-50"
              >
                <option value="zh">Chinese</option>
                <option value="en">English</option>
              </select>
            </div>

            {/* Budget */}
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1">
                <span className="text-sm text-slate-600 dark:text-slate-400">
                  {t("watcher.budget")}
                </span>
                <span
                  className="text-slate-400 dark:text-slate-500 cursor-help text-xs"
                  title={t("watcher.budgetTooltip")}
                >
                  ⓘ
                </span>
              </div>
              <select
                value={config.monthly_budget_usd}
                onChange={(e) => saveConfig({ monthly_budget_usd: Number(e.target.value) })}
                disabled={saving}
                className="text-sm bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded px-2 py-1 text-slate-900 dark:text-white disabled:opacity-50"
              >
                <option value={5}>$5</option>
                <option value={10}>$10</option>
                <option value={20}>$20</option>
                <option value={50}>$50</option>
                <option value={100}>$100</option>
              </select>
            </div>
          </div>

          {/* Cost this month */}
          <div className="text-xs text-slate-500 pt-2 border-t border-slate-100 dark:border-slate-800">
            {t("watcher.costThisMonth")}: ${config.current_month_cost.toFixed(4)}
          </div>

        </div>
      )}

      {/* Recent Runs */}
      {recentRuns.length > 0 && (
        <div className="border-t border-slate-200 dark:border-slate-700 pt-4 mt-4">
          <div className="flex items-center justify-between mb-3">
            <h4 className="text-sm font-medium text-slate-700 dark:text-slate-300">
              {t("watcher.recentRuns")}
            </h4>
            <button
              onClick={() => setShowHistory(!showHistory)}
              className="text-xs text-blue-600 hover:text-blue-700"
            >
              {showHistory ? t("watcher.showLess") : t("watcher.showMore")}
            </button>
          </div>
          <div className="space-y-2">
            {(showHistory ? recentRuns : recentRuns.slice(0, 3)).map((run) => {
              const action = getActionDisplay(run);
              const status = getStatusDisplay(run.status);
              const canRetryAdvance =
                (["validated", "no_important_update"].includes(run.action || "") ? ["failed", "rate_limited"].includes(run.auto_advance_status || "") : run.action === "marked" && run.auto_advance_status === "rate_limited") &&
                !!onRetryAdvance;
              return (
                <div
                  key={run.id}
                  className="flex items-start gap-3 p-2 bg-slate-50 dark:bg-slate-900 rounded-lg"
                >
                  <span className="text-lg">{action.icon}</span>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className={`text-sm font-medium ${action.color}`}>
                        {action.label}
                      </span>
                      <span className={`text-xs px-1.5 py-0.5 rounded ${status.color}`}>
                        {run.status}
                      </span>
                    </div>
                    <WatcherSearchDetails run={run} />
                    {run.run_data?.candidate_counts && <div className="mt-1 text-xs text-slate-600 dark:text-slate-300">
                      {t("watcher.candidateCounts", run.run_data.candidate_counts)}
                    </div>}
                    <div className="text-xs text-slate-500 truncate" title={run.status === "failed" ? run.error_message : run.reason}>
                      {formatRelativeTime(run.started_at)}
                      {(run.status === "failed" ? run.error_message : run.reason) &&
                        ` - ${run.status === "failed" ? run.error_message : run.reason}`}
                    </div>
                    {run.action === "marked" && run.auto_advance_status === "rate_limited" && (
                      <div className="mt-1 text-xs text-amber-700 dark:text-amber-300">
                        {t("watcher.retryAdvanceHint")}
                      </div>
                    )}
                    {run.action === "marked" && run.auto_advance_status === "awaiting_confirmation" && (
                      <div className="mt-1 text-xs text-blue-700 dark:text-blue-300">{t("kgReasoning.waiting")}</div>
                    )}
                    {canRetryAdvance && (
                      <button
                        onClick={onRetryAdvance}
                        className="mt-1 text-xs text-amber-700 hover:text-amber-800 dark:text-amber-300 dark:hover:text-amber-200 underline"
                      >
                        {t("watcher.retryAdvance")}
                      </button>
                    )}
                  </div>
                  {run.cost_usd > 0 && (
                    <span className="text-xs text-slate-400">
                      ${run.cost_usd.toFixed(4)}
                    </span>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Last run time */}
      {config.last_run_at && (
        <div className="text-xs text-slate-500 text-center">
          {t("watcher.lastRun")}: {formatRelativeTime(config.last_run_at)}
        </div>
      )}
    </div>
  );
}
