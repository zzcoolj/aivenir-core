/**
 * Node detail popover component
 * Shows full content when clicking a decision tree node
 */

"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

export interface NodeDetailPopoverProps {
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
  canMarkReality?: boolean;
  // Demo mode props
  readOnly?: boolean;  // When true, hide all interactive elements
  onInteractionBlocked?: () => void;  // Called when user tries to interact in read-only mode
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
  readOnly = false,
  onInteractionBlocked,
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

    const rect = popoverRef.current.getBoundingClientRect();
    const viewportWidth = window.innerWidth;
    const viewportHeight = window.innerHeight;

    let newX = position.x;
    let newY = position.y;

    if (position.x + rect.width > viewportWidth - 20) {
      newX = position.x - rect.width - 20;
    }

    if (position.y + rect.height > viewportHeight - 20) {
      newY = viewportHeight - rect.height - 20;
    }

    if (newX < 20) newX = 20;
    if (newY < 20) newY = 20;

    setAdjustedPosition({ x: newX, y: newY });
  }, [isOpen, position]);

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
        return { label: "End State", color: "text-purple-600 bg-purple-100 dark:text-purple-400 dark:bg-purple-900/30" };
      case "initial":
        return { label: "Current State", color: "text-blue-600 bg-blue-100 dark:text-blue-400 dark:bg-blue-900/30" };
      case "step":
        return { label: "Evolution Node", color: "text-slate-600 bg-slate-100 dark:text-slate-400 dark:bg-slate-700" };
      case "keyDecision":
        return { label: "Key Decision", color: "text-amber-600 bg-amber-100 dark:text-amber-400 dark:bg-amber-900/30" };
      default:
        return { label: "Node", color: "text-slate-600 bg-slate-100 dark:text-slate-400 dark:bg-slate-700" };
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
          ✓ Happened
        </span>
      );
    }
    if (realityStatus === "excluded") {
      return (
        <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400">
          ✗ Excluded
        </span>
      );
    }
    return null;
  };

  const handleMarkRealityClick = (e: React.MouseEvent) => {
    e.stopPropagation();

    if (readOnly) {
      // In demo mode, trigger the interaction blocked callback
      onInteractionBlocked?.();
      return;
    }

    onClose();
    onMarkReality?.();
  };

  const { label: typeLabel, color: typeColor } = getNodeTypeLabel();

  const popoverContent = (
    <div
      ref={popoverRef}
      className="fixed z-[9999] bg-white dark:bg-slate-800 rounded-xl shadow-2xl border border-slate-200 dark:border-slate-700 max-w-sm w-80 animate-in fade-in zoom-in-95 duration-200"
      style={{
        left: adjustedPosition.x,
        top: adjustedPosition.y,
      }}
    >
      {/* Header */}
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
        {probability !== undefined && (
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

        {/* Metadata */}
        {metadata && Object.keys(metadata).length > 0 && (
          <div>
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400 mb-1">Additional Info</div>
            <div className="space-y-1">
              {(metadata.is_key_decision || metadata.is_branch_point) && (
                <div className="flex items-center gap-1 text-xs text-amber-600 dark:text-amber-400">
                  <span>🎯</span>
                  <span>Key Decision Point</span>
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
      </div>

      {/* Bottom action */}
      {realityStatus === "pending" && nodeType !== "initial" && (
        <div className="px-4 pb-4">
          {readOnly ? (
            // Demo mode: show "Request a Demo" button
            <button
              onClick={handleMarkRealityClick}
              className="w-full py-2 px-3 text-sm font-medium text-white bg-gradient-to-r from-blue-600 to-purple-600 hover:from-blue-700 hover:to-purple-700 rounded-lg transition-colors"
            >
              Request a Demo to Mark Reality
            </button>
          ) : canMarkReality ? (
            <button
              onClick={handleMarkRealityClick}
              className="w-full py-2 px-3 text-sm font-medium text-blue-600 dark:text-blue-400 bg-blue-50 dark:bg-blue-900/20 hover:bg-blue-100 dark:hover:bg-blue-900/30 rounded-lg transition-colors"
            >
              Mark as Happened
            </button>
          ) : (
            <div className="w-full py-2 px-3 text-sm text-slate-400 dark:text-slate-500 bg-slate-50 dark:bg-slate-800 rounded-lg text-center">
              Mark preceding nodes first
            </div>
          )}
        </div>
      )}
    </div>
  );

  return createPortal(popoverContent, document.body);
}
