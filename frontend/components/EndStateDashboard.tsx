/**
 :: Final dashboard component
 :: Show all finals and their probability distribution
 */

"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { EndState } from "@/lib/api";
import { getProbabilityColor } from "@/lib/layout";
import ExpandableText from "./ExpandableText";

interface EndStateDashboardProps {
  endStates: EndState[];
  onEndStateClick?: (endStateId: string) => void;
  isCollapsed?: boolean;
  onCollapsedChange?: (collapsed: boolean) => void;
}

// Expandable Key Indicator List Component
function ExpandableIndicators({
  indicators,
  title,
  expandLabel,
  collapseLabel,
  initialVisibleCount = 3,
}: {
  indicators: string[];
  title: string;
  expandLabel: string;
  collapseLabel: string;
  initialVisibleCount?: number;
}) {
  const [isExpanded, setIsExpanded] = useState(false);
  const hasMore = indicators.length > initialVisibleCount;
  const visibleIndicators = isExpanded ? indicators : indicators.slice(0, initialVisibleCount);

  return (
    <div className="mt-3 pt-3 border-t border-slate-100 dark:border-slate-700">
      <div className="text-xs font-medium text-slate-700 dark:text-slate-300 mb-2">
        {title}:
      </div>
      <ul className="text-xs text-slate-600 dark:text-slate-400 space-y-1">
        {visibleIndicators.map((indicator, i) => (
          <li key={i} className="flex items-start gap-2">
            <span className="text-blue-500 flex-shrink-0">•</span>
            <span className="break-words">{indicator}</span>
          </li>
        ))}
      </ul>
      {hasMore && (
        <button
          onClick={(e) => {
            e.stopPropagation();
            setIsExpanded(!isExpanded);
          }}
          className="mt-2 text-xs text-blue-500 hover:text-blue-600 dark:text-blue-400 dark:hover:text-blue-300 font-medium flex items-center gap-1 transition-colors"
        >
          {isExpanded ? (
            <>
              <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 15l7-7 7 7" />
              </svg>
              {collapseLabel}
            </>
          ) : (
            <>
              <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
              </svg>
              {expandLabel} (+{indicators.length - initialVisibleCount})
            </>
          )}
        </button>
      )}
    </div>
  );
}

export default function EndStateDashboard({
  endStates,
  onEndStateClick,
  isCollapsed: controlledIsCollapsed,
  onCollapsedChange,
}: EndStateDashboardProps) {
  const t = useTranslations();
  const [internalIsCollapsed, setInternalIsCollapsed] = useState(false);

  // Support controlled and uncontrolled mode
  const isCollapsed = controlledIsCollapsed ?? internalIsCollapsed;
  const setIsCollapsed = (value: boolean) => {
    setInternalIsCollapsed(value);
    onCollapsedChange?.(value);
  };

  // Filter the excluded finals (probability 0)
  const activeEndStates = endStates.filter(es => es.probability > 0);

  // Sort by probability drop
  const sortedEndStates = [...activeEndStates].sort(
    (a, b) => b.probability - a.probability
  );

  // Calculate total probability (should be close to 1.0)
  const totalProbability = activeEndStates.reduce(
    (sum, es) => sum + es.probability,
    0
  );

  // Collapse Status
  if (isCollapsed) {
    return (
      <div
        onClick={() => setIsCollapsed(false)}
        className="w-12 h-full bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 flex flex-col items-center py-4 cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-700/50"
        title={t("endStateDashboard.expand")}
      >
        <svg
          className="w-5 h-5 text-slate-600 dark:text-slate-400"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeWidth={2}
            d="M9 5l7 7-7 7"
          />
        </svg>
      </div>
    );
  }

  return (
    <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 p-4" data-testid="end-state-dashboard">
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <button
            onClick={() => setIsCollapsed(true)}
            className="p-1 rounded hover:bg-slate-200 dark:hover:bg-slate-700"
            title={t("endStateDashboard.collapse")}
          >
            <svg
              className="w-4 h-4 text-slate-500"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M15 19l-7-7 7-7"
              />
            </svg>
          </button>
          <h2 className="text-lg font-semibold text-slate-900 dark:text-white">
            {t("endStateDashboard.title")}
          </h2>
        </div>
        <div className="text-sm text-slate-600 dark:text-slate-400">
          {t("endStateDashboard.totalProbability")}: {(totalProbability * 100).toFixed(1)}%
        </div>
      </div>

      {activeEndStates.length === 0 ? (
        <div className="text-center py-8">
          <div className="text-4xl mb-2">🎯</div>
          <p className="text-slate-600 dark:text-slate-400">{t("endStateDashboard.noEndStates")}</p>
          <p className="text-sm text-slate-500 dark:text-slate-500 mt-1">
            {t("endStateDashboard.runToGenerate")}
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {sortedEndStates.map((endState, index) => (
            <div
              key={endState.id}
              data-testid={`end-state-card-${endState.id}`}
              onClick={() => onEndStateClick?.(endState.id)}
              className="border border-slate-200 dark:border-slate-700 rounded-lg p-3 hover:shadow-md transition-shadow cursor-pointer"
            >
              {/* Head: Rank + Probability (centre above) */}
              <div className="flex items-center gap-2 mb-3">
                <div
                  className="flex-shrink-0 w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold"
                  style={{
                    backgroundColor: `${getProbabilityColor(
                      endState.probability
                    )}20`,
                    color: getProbabilityColor(endState.probability),
                  }}
                >
                  {index + 1}
                </div>

                <div className="flex-1 text-center min-w-0">
                  <div
                    className="text-2xl font-bold mb-1 truncate"
                    style={{ color: getProbabilityColor(endState.probability) }}
                  >
                    {(endState.probability * 100).toFixed(1)}%
                  </div>
                </div>
              </div>

              {/* Title */}
              <div className="mb-2">
                <ExpandableText
                  text={endState.label}
                  maxLines={2}
                  className="text-base font-semibold text-slate-900 dark:text-white text-center"
                  expandLabel={t("common.expand")}
                  collapseLabel={t("common.collapse")}
                />
              </div>

              {/* Probability bar */}
              <div className="w-full h-2 bg-slate-100 dark:bg-slate-700 rounded-full overflow-hidden mb-3">
                <div
                  className="h-full rounded-full transition-all"
                  style={{
                    width: `${endState.probability * 100}%`,
                    backgroundColor: getProbabilityColor(endState.probability),
                  }}
                />
              </div>

              {/* Description */}
              {endState.description && (
                <div className="mb-2">
                  <ExpandableText
                    text={endState.description}
                    maxLines={3}
                    className="text-sm text-slate-600 dark:text-slate-400"
                    expandLabel={t("common.expand")}
                    collapseLabel={t("common.collapse")}
                  />
                </div>
              )}

              {/* Metadata */}
              <div className="flex flex-wrap gap-3 text-xs text-slate-500 dark:text-slate-500">
                {endState.time_to_reach && (
                  <div className="flex items-center gap-1">
                    <span>⏱️</span>
                    <span>{endState.time_to_reach}</span>
                  </div>
                )}

                {endState.desirability !== undefined && (
                  <div className="flex items-center gap-1">
                    <span>💎</span>
                    <span>
                      {t("endStateDashboard.desirability")}: {(endState.desirability * 100).toFixed(0)}%
                    </span>
                  </div>
                )}

                {endState.key_indicators &&
                  endState.key_indicators.length > 0 && (
                    <div className="flex items-center gap-1">
                      <span>🎯</span>
                      <span>{t("endStateDashboard.indicatorsCount", { count: endState.key_indicators.length })}</span>
                    </div>
                  )}
              </div>

              {/* Implementation of key indicators */}
              {endState.key_indicators && endState.key_indicators.length > 0 && (
                <ExpandableIndicators
                  indicators={endState.key_indicators}
                  title={t("endStateDashboard.keyIndicators")}
                  expandLabel={t("common.expand")}
                  collapseLabel={t("common.collapse")}
                />
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
