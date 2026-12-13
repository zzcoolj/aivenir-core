/**
 * Popup Box Component for Node Details
 :: Show full content when clicking on the decision tree node
 */

"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import KGEventDetails from "./linear/KGEventDetails";
import { Source } from "@/lib/api";
import { formatTimeDisplay } from "@/lib/layout";

interface NodeDetailPopoverProps {
  isOpen: boolean;
  onClose: () => void;
  position: { x: number; y: number };
  title: string;
  description?: string;
  probability?: number;
  nodeType: "endState" | "initial" | "step" | "keyDecision";
  realityStatus?: "pending" | "happened" | "excluded";
  metadata?: Record<string, any>;
  onMarkReality?: () => void;
  canMarkReality?: boolean;  // Whether to mark as a reality (whether or not the next possible node)
  // Time information
  predictedTime?: string;
  actualTime?: string;
  // Source citation
  sources?: Source[];
}

export default function NodeDetailPopover({
  isOpen,
  onClose,
  position,
  title,
  description,
  probability,
  nodeType,
  realityStatus,
  metadata,
  onMarkReality,
  canMarkReality = true,
  predictedTime,
  actualTime,
  sources,
}: NodeDetailPopoverProps) {
  const popoverRef = useRef<HTMLDivElement>(null);
  const [adjustedPosition, setAdjustedPosition] = useState(position);
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
    return () => setMounted(false);
  }, []);

  useEffect(() => {
    if (!isOpen || !popoverRef.current) return;

    // Adjust position to ensure that the pop-up frame does not go beyond sight.
    const rect = popoverRef.current.getBoundingClientRect();
    const viewportWidth = window.innerWidth;
    const viewportHeight = window.innerHeight;

    let newX = position.x;
    let newY = position.y;

    // If the right border is crossed, adjust left
    if (position.x + rect.width > viewportWidth - 20) {
      newX = position.x - rect.width - 20;
    }

    // If you go beyond the bottom, adjust upwards.
    if (position.y + rect.height > viewportHeight - 20) {
      newY = viewportHeight - rect.height - 20;
    }

    // Make sure you don't cross the left border.
    if (newX < 20) newX = 20;

    // Make sure it's not beyond the top.
    if (newY < 20) newY = 20;

    setAdjustedPosition({ x: newX, y: newY });
  }, [isOpen, position, mounted]);

  useEffect(() => {
    if (!isOpen) return;

    const handleClickOutside = (event: MouseEvent) => {
      if (popoverRef.current && !popoverRef.current.contains(event.target as Node)) {
        onClose();
      }
    };

    const handleEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };

    // Delay in adding event listening to avoid immediate trigger for closure
    const timer = setTimeout(() => {
      document.addEventListener("mousedown", handleClickOutside);
      document.addEventListener("keydown", handleEscape);
    }, 100);

    return () => {
      clearTimeout(timer);
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleEscape);
    };
  }, [isOpen, onClose]);

  if (!isOpen || !mounted) return null;

  const getNodeTypeLabel = () => {
    switch (nodeType) {
      case "endState":
        return { label: "Final", color: "text-purple-600 bg-purple-100 dark:text-purple-400 dark:bg-purple-900/30" };
      case "initial":
        return { label: "Current status", color: "text-blue-600 bg-blue-100 dark:text-blue-400 dark:bg-blue-900/30" };
      case "step":
        return { label: "Evolution Node", color: "text-slate-600 bg-slate-100 dark:text-slate-400 dark:bg-slate-700" };
      case "keyDecision":
        return { label: "Key decision-making points", color: "text-amber-600 bg-amber-100 dark:text-amber-400 dark:bg-amber-900/30" };
      default:
        return { label: "Nodes", color: "text-slate-600 bg-slate-100 dark:text-slate-400 dark:bg-slate-700" };
    }
  };

  const getProbabilityColor = (prob?: number) => {
    if (prob === undefined) return "text-slate-500";
    if (prob >= 0.7) return "text-green-600 dark:text-green-400";
    if (prob >= 0.4) return "text-amber-600 dark:text-amber-400";
    return "text-red-600 dark:text-red-400";
  };

  const getStatusBadge = () => {
    if (realityStatus === "happened") {
      return (
        <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400">
          Happened
        </span>
      );
    }
    if (realityStatus === "excluded") {
      return (
        <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400">
          Excluded
        </span>
      );
    }
    return null;
  };

  // Group by Source Type
  const getGroupedSources = () => {
    if (!sources || sources.length === 0) return null;

    const groups: { [key: string]: Source[] } = {
      news_api: [],
      search_engine: [],
      official: [],
    };

    sources.forEach(source => {
      const type = source.sourceType || 'search_engine';
      if (groups[type]) {
        groups[type].push(source);
      } else {
        groups['search_engine'].push(source);
      }
    });

    return groups;
  };

  const getSourceTypeLabel = (type: string) => {
    switch (type) {
      case 'news_api':
        return { label: '• Press coverage', icon: '📰' };
      case 'search_engine':
        return { label: 'Search results', icon: '🔍' };
      case 'official':
        return { label: '• Official sources', icon: '🏢' };
      default:
        return { label: 'Other sources', icon: '📄' };
    }
  };

  const { label: typeLabel, color: typeColor } = getNodeTypeLabel();
  const groupedSources = getGroupedSources();

  const popoverContent = (
    <div
      ref={popoverRef}
      className="fixed z-[9999] bg-white dark:bg-slate-800 rounded-xl shadow-2xl border border-slate-200 dark:border-slate-700 max-w-sm w-80 max-h-[calc(100vh-40px)] overflow-y-auto animate-in fade-in zoom-in-95 duration-200"
      style={{
        left: adjustedPosition.x,
        top: adjustedPosition.y,
      }}
    >
      {/* Head */}
      <div className="flex items-start justify-between p-4 border-b border-slate-100 dark:border-slate-700">
        <div className="flex-1 min-w-0 pr-2">
          <div className="flex items-center gap-2 mb-2">
            <span className={`text-xs font-medium px-2 py-0.5 rounded ${typeColor}`}>
              {typeLabel}
            </span>
            {getStatusBadge()}
          </div>
          <h3 className="text-base font-semibold text-slate-900 dark:text-white break-words">
            {title}
          </h3>
        </div>
        <button
          onClick={onClose}
          className="flex-shrink-0 p-1 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors"
        >
          <svg className="w-4 h-4 text-slate-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
          </svg>
        </button>
      </div>

      {/* Content */}
      <div className="p-4 space-y-3">
        {/* Probability */}
        {probability !== undefined && metadata?.event_semantics !== "kg-coexisting-events-v1" && (
          <div className="flex items-center justify-between">
            <span className="text-sm text-slate-500 dark:text-slate-400">Probability</span>
            <span className={`text-lg font-bold ${getProbabilityColor(probability)}`}>
              {(probability * 100).toFixed(1)}%
            </span>
          </div>
        )}

        {/* Description */}
        {description && (
          <div>
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400 mb-1">Description</div>
            <p className="text-sm text-slate-700 dark:text-slate-300 leading-relaxed">
              {description}
            </p>
          </div>
        )}

        {metadata?.event_semantics === "kg-coexisting-events-v1" && <KGEventDetails metadata={metadata} />}

        {/* Metadata */}
        {metadata && Object.keys(metadata).length > 0 && (
          <div>
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400 mb-1">Additional Information</div>
            <div className="space-y-1">
              {(metadata.is_key_decision || metadata.is_branch_point) && (
                <div className="flex items-center gap-1 text-xs text-amber-600 dark:text-amber-400">
                  <span>🎯</span>
                  <span>Key decision-making points</span>
                </div>
              )}
              {metadata.time_to_reach && (
                <div className="flex items-center gap-1 text-xs text-slate-600 dark:text-slate-400">
                  <span>⏱️</span>
                  <span>{metadata.time_to_reach}</span>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Time information */}
        {(actualTime || (predictedTime && metadata?.event_semantics !== "kg-coexisting-events-v1")) && (
          <div>
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400 mb-1">Time information</div>
            <div className="space-y-1">
              {predictedTime && metadata?.event_semantics !== "kg-coexisting-events-v1" && (
                <div className="flex items-center gap-2 text-xs">
                  <span className="text-slate-400">• Projections:</span>
                  <span className="text-slate-600 dark:text-slate-300">{formatTimeDisplay(predictedTime)}</span>
                </div>
              )}
              {actualTime && (
                <div className="flex items-center gap-2 text-xs">
                  <span className="text-green-500">Actual:</span>
                  <span className="text-green-600 dark:text-green-400 font-medium">{formatTimeDisplay(actualTime)}</span>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Source citation */}
        {groupedSources && (
          <div>
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400 mb-2">Source references</div>
            <div className="space-y-3 max-h-48 overflow-y-auto">
              {Object.entries(groupedSources).map(([type, typeSources]) => {
                if (typeSources.length === 0) return null;
                const { label: sourceTypeLabel } = getSourceTypeLabel(type);
                return (
                  <div key={type}>
                    <div className="text-xs font-medium text-slate-500 dark:text-slate-400 mb-1">
                      {sourceTypeLabel}
                    </div>
                    <div className="space-y-1.5">
                      {typeSources.map((source, idx) => (
                        <a
                          key={source.id || idx}
                          href={source.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="block p-2 bg-slate-50 dark:bg-slate-700/50 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <div className="flex items-start gap-2">
                            <span className="text-xs flex-shrink-0 mt-0.5">
                              {type === 'news_api' ? '📰' : type === 'official' ? '🏢' : '🔍'}
                            </span>
                            <div className="flex-1 min-w-0">
                              <div className="text-xs font-medium text-blue-600 dark:text-blue-400 line-clamp-1">
                                {source.sourceName || source.title}
                              </div>
                              {source.snippet && (
                                <div className="text-[10px] text-slate-500 dark:text-slate-400 mt-0.5 line-clamp-2">
                                  {source.snippet}
                                </div>
                              )}
                              <div className="flex items-center gap-2 mt-1 text-[10px] text-slate-400">
                                {source.publishedAt && (
                                  <span>{formatTimeDisplay(source.publishedAt)}</span>
                                )}
                                {source.relevanceScore !== undefined && source.relevanceScore > 0 && (
                                  <span className="text-green-500">
                                    Relevance {Math.round(source.relevanceScore * 100)}%
                                  </span>
                                )}
                              </div>
                            </div>
                            <svg className="w-3 h-3 text-slate-400 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14" />
                            </svg>
                          </div>
                        </a>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>

      {/* Bottom Operation */}
      {onMarkReality && realityStatus === "pending" && nodeType !== "initial" && (
        <div className="px-4 pb-4">
          {canMarkReality ? (
            <button
              onClick={(e) => {
                e.stopPropagation();
                onClose();
                onMarkReality();
              }}
              className="w-full py-2 px-3 text-sm font-medium text-blue-600 dark:text-blue-400 bg-blue-50 dark:bg-blue-900/20 hover:bg-blue-100 dark:hover:bg-blue-900/30 rounded-lg transition-colors"
            >
              Mark as happened
            </button>
          ) : (
            <div className="w-full py-2 px-3 text-sm text-slate-400 dark:text-slate-500 bg-slate-50 dark:bg-slate-800 rounded-lg text-center">
              Please mark the node first.
            </div>
          )}
        </div>
      )}
    </div>
  );

  return createPortal(popoverContent, document.body);
}
