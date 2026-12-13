/**
 :: Time machine step time axis components
 :: Collapseable horizontal steps to show the time machine ' s execution record for each step
 :: Online mode only + sometimes on light machine data
 *
 :: Two modes of rendering:
 * - Synchronous mode (layoutInfo.timeToX available): Absolute positioning + visual synchronization, aligned with the decision tree timeline.
 * - Retreat mode (no timeToX): internal scrolling + proportional card width over time.
 */

"use client";

import { useState, useEffect, useMemo, useRef, useCallback } from "react";
import { useTranslations } from "next-intl";
import apiClient, {
  TimeMachineStepLog,
  TimeMachineRunInfo,
  Node,
} from "@/lib/api";
import type { TreeLayoutInfo } from "./DecisionTree";

interface TimeMachineStepTimelineProps {
  projectId: string;
  nodes: Node[];
  onHighlightNodes?: (nodeIds: string[]) => void;
  onActiveTimeWindowChange?: (window: { start: string; end: string } | null) => void;
  /*:: Decision tree layout information (for synchronized positioning) */
  layoutInfo?: TreeLayoutInfo | null;
  /*:: Outer packagingsref (synchronous transportX) */
  syncOuterRef?: React.RefObject<HTMLDivElement | null>;
  /*:: inner packagingsref (synchronous scale) */
  syncInnerRef?: React.RefObject<HTMLDivElement | null>;
}

function formatDateRange(start?: string, end?: string): string {
  if (!start || !end) return "";
  const s = new Date(start);
  const e = new Date(end);
  const opts: Intl.DateTimeFormatOptions = { month: "short", day: "numeric" };
  return `${s.toLocaleDateString("en-US", opts)} – ${e.toLocaleDateString("en-US", opts)}`;
}

/** Calculate proportional card widths based on time windows (median-duration algorithm) */
function calculateFallbackLayout(steps: TimeMachineStepLog[]) {
  const hasTime = steps.filter(
    (s) => s.time_window_start && s.time_window_end
  );
  if (hasTime.length < steps.length * 0.5) return null;

  const durations = steps.map((s) => {
    if (!s.time_window_start || !s.time_window_end) return 10;
    const ms =
      new Date(s.time_window_end).getTime() -
      new Date(s.time_window_start).getTime();
    return Math.max(1, ms / (1000 * 60 * 60 * 24));
  });

  const sorted = [...durations].sort((a, b) => a - b);
  const median = sorted[Math.floor(sorted.length / 2)];
  const BASE_WIDTH = 120;
  const MIN_WIDTH = 60;
  const MAX_WIDTH = 250;
  const GAP = 8;

  const cardWidths = durations.map((d) => {
    const raw = (d / median) * BASE_WIDTH;
    return Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, Math.round(raw)));
  });

  const totalWidth =
    cardWidths.reduce((sum, w) => sum + w, 0) + (steps.length - 1) * GAP;

  return { cardWidths, totalWidth, GAP };
}

function StepCard({
  step,
  isActive,
  onClick,
  widthPx,
  t,
}: {
  step: TimeMachineStepLog;
  isActive?: boolean;
  onClick?: () => void;
  widthPx?: number;
  t: ReturnType<typeof useTranslations>;
}) {
  const [expanded, setExpanded] = useState(false);
  const isCompact = widthPx !== undefined && widthPx < 100;

  const actionConfig: Record<
    string,
    {
      labelKey: string;
      icon: React.ReactNode;
      borderColor: string;
      bgColor: string;
      textColor: string;
      iconBg: string;
    }
  > = {
    marked_and_advanced: {
      labelKey: "timeMachine.matched",
      icon: (
        <svg
          className="w-4 h-4"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={2}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M5 13l4 4L19 7"
          />
        </svg>
      ),
      borderColor: "border-green-500/50",
      bgColor: "bg-green-50 dark:bg-green-500/10",
      textColor: "text-green-600 dark:text-green-400",
      iconBg: "bg-green-100 dark:bg-green-500/20",
    },
    reality_injected: {
      labelKey: "timeMachine.realityInjected",
      icon: (
        <svg
          className="w-4 h-4"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={2}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M12 4v16m8-8H4"
          />
        </svg>
      ),
      borderColor: "border-blue-500/50",
      bgColor: "bg-blue-50 dark:bg-blue-500/10",
      textColor: "text-blue-600 dark:text-blue-400",
      iconBg: "bg-blue-100 dark:bg-blue-500/20",
    },
    no_match_advanced: {
      labelKey: "timeMachine.noMatch",
      icon: (
        <svg
          className="w-4 h-4"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={2}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M13 5l7 7-7 7M5 5l7 7-7 7"
          />
        </svg>
      ),
      borderColor: "border-slate-300 dark:border-neutral-600/50",
      bgColor: "bg-slate-50 dark:bg-neutral-700/30",
      textColor: "text-slate-500 dark:text-neutral-400",
      iconBg: "bg-slate-100 dark:bg-neutral-600/30",
    },
    skipped: {
      labelKey: "timeMachine.skipped",
      icon: (
        <svg
          className="w-4 h-4"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={2}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M13 5l7 7-7 7M5 5l7 7-7 7"
          />
        </svg>
      ),
      borderColor: "border-slate-300 dark:border-neutral-600/50",
      bgColor: "bg-slate-50 dark:bg-neutral-700/30",
      textColor: "text-slate-500 dark:text-neutral-400",
      iconBg: "bg-slate-100 dark:bg-neutral-600/30",
    },
    error: {
      labelKey: "timeMachine.error",
      icon: (
        <svg
          className="w-4 h-4"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={2}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M12 9v2m0 4h.01M12 3a9 9 0 110 18 9 9 0 010-18z"
          />
        </svg>
      ),
      borderColor: "border-red-300 dark:border-red-600/50",
      bgColor: "bg-red-50 dark:bg-red-500/10",
      textColor: "text-red-500 dark:text-red-400",
      iconBg: "bg-red-100 dark:bg-red-500/20",
    },
  };

  const config = actionConfig[step.action || "skipped"] || actionConfig.skipped;

  return (
    <div
      onClick={onClick}
      className={`h-full rounded-lg border ${config.borderColor} ${config.bgColor} p-2 transition-all cursor-pointer overflow-hidden ${
        isActive
          ? "ring-2 ring-amber-400 dark:ring-amber-400"
          : "hover:brightness-95 dark:hover:brightness-110"
      }`}
    >
      {/* Header */}
      <div className="flex items-center justify-between mb-1">
        <span className="text-xs font-medium text-slate-500 dark:text-neutral-400 truncate">
          {isCompact
            ? `#${step.step_number}`
            : t("timeMachine.step", { number: step.step_number })}
        </span>
        <div
          className={`w-5 h-5 rounded-full ${config.iconBg} ${config.textColor} flex items-center justify-center flex-shrink-0`}
        >
          {config.icon}
        </div>
      </div>

      {/* Date */}
      {!isCompact && (
        <div className="text-xs text-slate-500 dark:text-neutral-500 mb-1 truncate">
          {formatDateRange(step.time_window_start, step.time_window_end)}
        </div>
      )}

      {/* Action label */}
      <div className={`text-xs font-medium ${config.textColor} mb-1 truncate`}>
        {t(config.labelKey)}
        {step.action === "marked_and_advanced" && step.match_confidence
          ? ` (${Math.round(step.match_confidence * 100)}%)`
          : ""}
      </div>

      {/* Stats */}
      {!isCompact && step.new_nodes_count > 0 && (
        <div className="text-xs text-slate-500 dark:text-neutral-500 mb-1">
          {t("timeMachine.newNodes", { count: step.new_nodes_count })}
        </div>
      )}

      {/* Summary (collapsible) */}
      {!isCompact && step.search_summary && (
        <div>
          <button
            onClick={(e) => {
              e.stopPropagation();
              setExpanded(!expanded);
            }}
            className="text-xs text-blue-500 hover:text-blue-400 transition-colors"
          >
            {expanded ? "- " : "+ "}
            {t("timeMachine.searchSummary")}
          </button>
          {expanded && (
            <p className="text-xs text-slate-500 dark:text-neutral-400 mt-1 leading-relaxed max-h-32 overflow-y-auto">
              {step.search_summary.slice(0, 300)}
              {step.search_summary.length > 300 ? "..." : ""}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

// Synchronization of card width and spacing
const SYNCED_CARD_WIDTH = 170;
const SYNCED_CARD_GAP = 6;

export default function TimeMachineStepTimeline({
  projectId,
  nodes,
  onHighlightNodes,
  onActiveTimeWindowChange,
  layoutInfo,
  syncOuterRef,
  syncInnerRef,
}: TimeMachineStepTimelineProps) {
  const t = useTranslations();
  const [steps, setSteps] = useState<TimeMachineStepLog[]>([]);
  const [runInfo, setRunInfo] = useState<TimeMachineRunInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [collapsed, setCollapsed] = useState(true);
  const [activeStepIndex, setActiveStepIndex] = useState<number | null>(null);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const cardRefs = useRef<Map<number, HTMLDivElement>>(new Map());

  // Is the synchronized mode used (when timeToX is available)?
  const isSyncedMode = !!layoutInfo?.timeToX;

  // Load data on mount
  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        setLoading(true);
        setLoadError(null);
        setRunInfo(null);
        setSteps([]);
        const runs = await apiClient.getTimeMachineRuns(projectId);
        if (cancelled) return;

        // API returns newest first. Never hide the newest failed run behind an
        // older success: the latest run is the one the user needs to recover.
        const run = runs[0];

        if (!run) {
          setLoading(false);
          return;
        }

        setRunInfo(run);
        const stepData = await apiClient.getTimeMachineSteps(run.run_id);
        if (cancelled) return;
        setSteps(stepData);
      } catch {
        if (!cancelled) setLoadError(t("timeMachine.loadFailed"));
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, [projectId, reloadKey, t]);

  // Auto-scroll to active step (fallback mode only)
  useEffect(() => {
    if (isSyncedMode || activeStepIndex === null) return;
    const el = cardRefs.current.get(activeStepIndex);
    if (el && scrollContainerRef.current) {
      const container = scrollContainerRef.current;
      container.scrollTo({
        left:
          el.offsetLeft - container.clientWidth / 2 + el.offsetWidth / 2,
        behavior: "smooth",
      });
    }
  }, [activeStepIndex, isSyncedMode]);

  const setCardRef = useCallback(
    (idx: number, el: HTMLDivElement | null) => {
      if (el) cardRefs.current.set(idx, el);
      else cardRefs.current.delete(idx);
    },
    []
  );

  // Stats
  const stats = useMemo(() => {
    const matched = steps.filter(
      (s) => s.action === "marked_and_advanced" || s.action === "reality_injected"
    ).length;
    const noMatch = steps.filter(
      (s) =>
        s.action === "no_match_advanced" ||
        s.action === "skipped" ||
        s.action === "error"
    ).length;
    return { matched, noMatch };
  }, [steps]);

  // Fallback layout calculation (proportional widths)
  const fallbackLayout = useMemo(() => calculateFallbackLayout(steps), [steps]);

  // Synced layout: compute card X positions using timeToX
  const syncedLayout = useMemo(() => {
    if (!layoutInfo?.timeToX || steps.length === 0) return null;

    const { timeToX } = layoutInfo;
    const minSpacing = SYNCED_CARD_WIDTH + SYNCED_CARD_GAP;

    // Compute ideal positions from step midpoints
    const idealPositions: (number | null)[] = steps.map((step) => {
      if (!step.time_window_start || !step.time_window_end) return null;
      const midMs =
        (new Date(step.time_window_start).getTime() +
          new Date(step.time_window_end).getTime()) / 2;
      return timeToX(new Date(midMs));
    });

    // Resolve overlaps: push cards right so they don't overlap
    const finalPositions = [...idealPositions];
    for (let i = 1; i < finalPositions.length; i++) {
      if (finalPositions[i] === null || finalPositions[i - 1] === null) continue;
      const prevRight = finalPositions[i - 1]! + minSpacing / 2;
      const currLeft = finalPositions[i]! - minSpacing / 2;
      if (currLeft < prevRight) {
        finalPositions[i] = finalPositions[i - 1]! + minSpacing;
      }
    }

    return { positions: finalPositions };
  }, [layoutInfo, steps]);

  // Handle step click → highlight nodes in that time window + notify parent of time window
  const handleStepClick = useCallback(
    (index: number) => {
      if (activeStepIndex === index) {
        // Toggle off
        setActiveStepIndex(null);
        onHighlightNodes?.([]);
        onActiveTimeWindowChange?.(null);
        return;
      }

      setActiveStepIndex(index);
      const step = steps[index];
      if (!step) return;

      // Notify time window change
      if (step.time_window_start && step.time_window_end) {
        onActiveTimeWindowChange?.({
          start: step.time_window_start,
          end: step.time_window_end,
        });
      }

      // Highlight matching nodes
      if (!onHighlightNodes) return;

      const winStart = new Date(step.time_window_start).getTime();
      const winEnd = new Date(step.time_window_end).getTime();

      const matchedNodeIds = nodes
        .filter((n) => {
          if (!n.predicted_time) return false;
          const t = new Date(n.predicted_time).getTime();
          return t >= winStart && t <= winEnd;
        })
        .map((n) => n.id);

      // Also include matched_node_id if present
      if (step.matched_node_id && !matchedNodeIds.includes(step.matched_node_id)) {
        matchedNodeIds.push(step.matched_node_id);
      }

      onHighlightNodes(matchedNodeIds);
    },
    [activeStepIndex, steps, nodes, onHighlightNodes, onActiveTimeWindowChange]
  );

  if (loading) {
    return null;
  }

  if (loadError) {
    return (
      <div className="mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-900 dark:bg-red-950/30 dark:text-red-300">
        <div>{loadError}</div>
        <button
          onClick={() => setReloadKey((value) => value + 1)}
          className="mt-1 text-xs underline hover:text-red-900 dark:hover:text-red-100"
        >
          {t("common.retry")}
        </button>
      </div>
    );
  }

  // No historical Time Machine run is a normal empty state.
  if (!runInfo) {
    return null;
  }

  const runFailed = runInfo.status === "failed" || runInfo.status === "cancelled";

  const SYNCED_ROW_HEIGHT = 110;

  return (
    <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 mt-4">
      {/* Header (always visible) */}
      <button
        onClick={() => setCollapsed(!collapsed)}
        className="w-full flex items-center justify-between px-4 py-3 hover:bg-slate-50 dark:hover:bg-slate-700/50 transition-colors rounded-lg"
      >
        <div className="flex items-center gap-2">
          <svg
            className={`w-4 h-4 text-slate-500 transition-transform ${collapsed ? "" : "rotate-90"}`}
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            strokeWidth={2}
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M9 5l7 7-7 7"
            />
          </svg>
          <span className="text-sm font-semibold text-slate-900 dark:text-white">
            {t("timeMachine.title")}
          </span>
          <span className="text-xs text-slate-500 dark:text-slate-400">
            ({t("timeMachine.steps", { count: steps.length })})
          </span>
          {runFailed && (
            <span className="text-xs font-medium text-red-600 dark:text-red-400">
              {t("timeMachine.runFailed")}
            </span>
          )}
        </div>
        <div className="text-xs text-slate-500 dark:text-slate-400">
          {t("timeMachine.stats", {
            matched: stats.matched,
            noMatch: stats.noMatch,
          })}
        </div>
      </button>

      {runFailed && (
        <div className="border-t border-red-200 bg-red-50 px-4 py-2 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/30 dark:text-red-300">
          {runInfo.error_message || t("timeMachine.runFailed")}
        </div>
      )}

      {/* Collapsible content */}
      {!collapsed && (
        <div className={isSyncedMode ? "pb-2" : "px-4 pb-4"}>
          {isSyncedMode && syncedLayout ? (
            /* == sync, corrected by elderman == @elder_man */
            <div
              className="overflow-hidden relative"
              style={{ height: SYNCED_ROW_HEIGHT }}
            >
              <div ref={syncOuterRef}>
                <div
                  ref={syncInnerRef}
                  className="relative"
                  style={{
                    transformOrigin: "left top",
                    width: layoutInfo?.canvasWidth || 1200,
                    height: SYNCED_ROW_HEIGHT,
                  }}
                >
                  {steps.map((step, idx) => {
                    const x = syncedLayout.positions[idx];
                    if (x === null) return null;

                    return (
                      <div
                        key={step.step_number}
                        className="absolute top-1"
                        style={{
                          left: x,
                          transform: "translateX(-50%)",
                          width: SYNCED_CARD_WIDTH,
                          height: SYNCED_ROW_HEIGHT - 8,
                        }}
                      >
                        <StepCard
                          step={step}
                          isActive={activeStepIndex === idx}
                          onClick={() => handleStepClick(idx)}
                          widthPx={SYNCED_CARD_WIDTH}
                          t={t}
                        />
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          ) : (
            /* = = regression mode: internal scroll + time proportional width = = */
            <div className="relative">
              <div
                ref={scrollContainerRef}
                className="overflow-x-auto pb-2"
              >
                <div
                  className="flex items-stretch"
                  style={{
                    gap: fallbackLayout ? `${fallbackLayout.GAP}px` : "12px",
                    width: fallbackLayout ? `${fallbackLayout.totalWidth}px` : undefined,
                  }}
                >
                  {steps.map((step, idx) => {
                    const w = fallbackLayout ? fallbackLayout.cardWidths[idx] : 224;
                    return (
                      <div
                        key={step.step_number}
                        ref={(el) => setCardRef(idx, el)}
                        style={{ width: `${w}px`, flexShrink: 0 }}
                      >
                        <StepCard
                          step={step}
                          isActive={activeStepIndex === idx}
                          onClick={() => handleStepClick(idx)}
                          widthPx={w}
                          t={t}
                        />
                      </div>
                    );
                  })}
                </div>
              </div>
              {/* Fade edge */}
              <div className="absolute right-0 top-0 bottom-2 w-8 bg-gradient-to-l from-white dark:from-slate-800 to-transparent pointer-events-none" />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
