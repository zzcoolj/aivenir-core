/**
 :: Time-axis scale components
 * Shows at the bottom of the decision tree, synchronized with React Flow view
 :: Supporting depth layout: each depth shows the corresponding timescale
 */

"use client";

import { useMemo } from "react";
import { useStore } from "@xyflow/react";

interface TimelineRulerProps {
  timeRange: { min: Date; max: Date } | null;
  canvasWidth?: number;
  padding?: number;
  depthSpacing?: number;
  depthTimeRanges?: Map<number, { min: Date; max: Date }>;
  activeTimeWindow?: { start?: string; end?: string } | null;
  timeToX?: (date: Date) => number;
}

/**
 * Formatted date display
 */
function formatDate(date: Date): string {
  const year = date.getFullYear();
  const month = date.getMonth() + 1;
  const day = date.getDate();

  // If mid-month (15 days) only the year is shown
  if (day === 15) {
    return `${year}-${String(month).padStart(2, "0")}`;
  }

  return `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

function parseDate(str?: string): Date | null {
  if (!str) return null;
  const d = new Date(str);
  return isNaN(d.getTime()) ? null : d;
}

/**
 * Formatted Time Range Display
 */
function formatTimeRange(range: { min: Date; max: Date }): string {
  const minStr = formatDate(range.min);
  const maxStr = formatDate(range.max);

  // Show only one if the minimum and maximum time is the same
  if (minStr === maxStr) {
    return minStr;
  }

  return `${minStr}`;
}

export default function TimelineRuler({
  timeRange,
  canvasWidth = 1200,
  padding = 100,
  depthSpacing = 250,
  depthTimeRanges,
  activeTimeWindow,
  timeToX,
}: TimelineRulerProps) {
  // Get React Flow Portal Status
  const viewport = useStore((state) => ({
    x: state.transform[0],
    y: state.transform[1],
    zoom: state.transform[2],
  }));

  // Calculating Scale (based on pounce depth)
  const tickData = useMemo(() => {
    // If there is depthTimeRanges, use topological depth layout.
    if (depthTimeRanges && depthTimeRanges.size > 0) {
      const ticks: { x: number; label: string; depth: number; timeMin: Date; timeMax: Date }[] = [];

      // Sort by depth
      const sortedDepths = Array.from(depthTimeRanges.keys()).sort((a, b) => a - b);

      // Track dates shown and avoid duplication
      const shownLabels = new Set<string>();

      sortedDepths.forEach((depth) => {
        const range = depthTimeRanges.get(depth);
        if (range) {
          const label = formatTimeRange(range);

          // Skipes a date already displayed
          if (shownLabels.has(label)) {
            return;
          }
          shownLabels.add(label);

          // Prioritize using timeToX for proportional time positioning, and use fixed intervals for fallback.
          const midTime = new Date((range.min.getTime() + range.max.getTime()) / 2);
          const x = timeToX ? timeToX(midTime) : padding + depth * depthSpacing;
          ticks.push({
            x,
            label,
            depth,
            timeMin: range.min,
            timeMax: range.max,
          });
        }
      });

      return ticks;
    }

    // Downgrade: If there is no depthTimeRanges but there is timeRange, it displays a simple start and stop time.
    if (timeRange) {
      const xMin = timeToX ? timeToX(timeRange.min) : padding;
      const xMax = timeToX ? timeToX(timeRange.max) : canvasWidth - padding - 180;
      return [
        { x: xMin, label: formatDate(timeRange.min), depth: 0, timeMin: timeRange.min, timeMax: timeRange.min },
        { x: xMax, label: formatDate(timeRange.max), depth: -1, timeMin: timeRange.max, timeMax: timeRange.max },
      ];
    }

    return null;
  }, [timeRange, canvasWidth, padding, depthSpacing, depthTimeRanges, timeToX]);

  // Determine which markings fall within activeTimeWindow.
  const { activeTicks, highlightRange } = useMemo(() => {
    if (!tickData || !activeTimeWindow) {
      return { activeTicks: new Set<number>(), highlightRange: null };
    }

    const winStart = parseDate(activeTimeWindow.start);
    const winEnd = parseDate(activeTimeWindow.end);
    if (!winStart || !winEnd) {
      return { activeTicks: new Set<number>(), highlightRange: null };
    }

    const active = new Set<number>();
    let minX = Infinity;
    let maxX = -Infinity;

    tickData.forEach((tick, idx) => {
      const tickEnd = tick.timeMax.getTime();
      const tickStart = tick.timeMin.getTime();
      const wStart = winStart.getTime();
      const wEnd = winEnd.getTime();

      if (tickStart <= wEnd && tickEnd >= wStart) {
        active.add(idx);
        minX = Math.min(minX, tick.x);
        maxX = Math.max(maxX, tick.x);
      }
    });

    const range = active.size > 0 ? { minX, maxX } : null;
    return { activeTicks: active, highlightRange: range };
  }, [tickData, activeTimeWindow]);

  if (!tickData || tickData.length === 0) {
    return null;
  }

  const hasActiveWindow = activeTicks.size > 0;

  return (
    <div
      className="absolute top-0 left-0 right-0 h-10 bg-gradient-to-b from-white/90 to-white/70 dark:from-slate-900/90 dark:to-slate-900/70 border-b border-slate-200 dark:border-slate-700 pointer-events-none z-10"
      style={{
        transform: `translateX(${viewport.x}px)`,
      }}
    >
      <div
        className="relative h-full"
        style={{
          transform: `scale(${viewport.zoom})`,
          transformOrigin: "left center",
          width: canvasWidth,
        }}
      >
        {/* Time-axis baseline */}
        <div
          className="absolute top-8 h-px bg-slate-300 dark:bg-slate-600 transition-opacity duration-300"
          style={{
            left: padding,
            right: padding,
            opacity: hasActiveWindow ? 0.3 : 1,
          }}
        />

        {/* Highlight Blocks */}
        {highlightRange && (
          <div
            className="absolute top-8 h-0.5 bg-amber-400 rounded-full transition-all duration-300"
            style={{
              left: highlightRange.minX - 4,
              width: highlightRange.maxX - highlightRange.minX + 8,
            }}
          />
        )}

        {tickData.map((tick, idx) => {
          const isActive = activeTicks.has(idx);

          return (
            <div
              key={idx}
              className={`absolute top-0 flex flex-col-reverse items-center transition-all duration-300 ${
                hasActiveWindow && !isActive ? "opacity-30" : ""
              }`}
              style={{
                left: tick.x,
                transform: "translateX(-50%)",
              }}
            >
              {/* Scale Line */}
              <div className={`w-px bg-slate-400 dark:bg-slate-500 transition-all duration-300 ${
                isActive ? "h-3 !bg-amber-500" : "h-2"
              }`} />
              {/* Scale Tab */}
              <div className={`whitespace-nowrap mt-0.5 transition-all duration-300 ${
                isActive
                  ? "text-xs font-bold text-amber-600 dark:text-amber-400"
                  : "text-[10px] text-slate-500 dark:text-slate-400"
              }`}>
                {tick.label}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
