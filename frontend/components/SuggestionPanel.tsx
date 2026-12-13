/**
 * AI Watcher Recommendation Panel
 :: Show pending recommendations and allow users to accept or ignore them
 *
 :: Design principles:
 * - The recommended output is AI Watcher when the confidence is low.
 :: - Users must explicitly address each recommendation (accepted or ignored)
 :: - Acceptance of the recommendation adds a new node (pending state, need to be marked again)
 */

"use client";

import { useState, useEffect, useCallback } from "react";
import { useTranslations } from "next-intl";
import apiClient, { WatcherSuggestion } from "@/lib/api";

interface SuggestionPanelProps {
  projectId: string;
  onSuggestionHandled?: () => void;
  onSuggestionsCountChange?: (count: number) => void;
}

export default function SuggestionPanel({
  projectId,
  onSuggestionHandled,
  onSuggestionsCountChange,
}: SuggestionPanelProps) {
  const t = useTranslations();
  const [suggestions, setSuggestions] = useState<WatcherSuggestion[]>([]);
  const [loading, setLoading] = useState(true);
  const [processing, setProcessing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  // Load pending suggestions
  const loadSuggestions = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const data = await apiClient.getWatcherSuggestions(projectId, "pending");
      setSuggestions(data);
      onSuggestionsCountChange?.(data.length);
    } catch (err: unknown) {
      const error = err as { response?: { data?: { message?: string } }; message?: string };
      setError(error.response?.data?.message || error.message || "Failed to load suggestions");
    } finally {
      setLoading(false);
    }
  }, [projectId, onSuggestionsCountChange]);

  useEffect(() => {
    loadSuggestions();
  }, [loadSuggestions]);

  // Accept suggestion
  const handleAccept = async (suggestionId: string, suggestion: WatcherSuggestion) => {
    setProcessing(suggestionId);
    setError(null);

    try {
      await apiClient.acceptWatcherSuggestion(projectId, suggestionId, {
        label: suggestion.suggested_label,
        description: suggestion.suggested_description,
      });

      // Remove from list
      setSuggestions((prev) => prev.filter((s) => s.id !== suggestionId));
      onSuggestionsCountChange?.(suggestions.length - 1);
      onSuggestionHandled?.();
    } catch (err: unknown) {
      const error = err as { response?: { data?: { message?: string } }; message?: string };
      setError(error.response?.data?.message || error.message || t("suggestion.acceptFailed"));
    } finally {
      setProcessing(null);
    }
  };

  // Ignore suggestion
  const handleIgnore = async (suggestionId: string) => {
    setProcessing(suggestionId);
    setError(null);

    try {
      await apiClient.ignoreWatcherSuggestion(projectId, suggestionId);

      // Remove from list
      setSuggestions((prev) => prev.filter((s) => s.id !== suggestionId));
      onSuggestionsCountChange?.(suggestions.length - 1);
    } catch (err: unknown) {
      const error = err as { response?: { data?: { message?: string } }; message?: string };
      setError(error.response?.data?.message || error.message || t("suggestion.ignoreFailed"));
    } finally {
      setProcessing(null);
    }
  };

  // Format time
  const formatTime = (dateStr: string) => {
    const date = new Date(dateStr);
    return date.toLocaleString();
  };

  if (loading) {
    return (
      <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 p-4">
        <div className="flex items-center gap-2 text-slate-500">
          <div className="animate-spin h-4 w-4 border-2 border-slate-500 border-t-transparent rounded-full"></div>
          <span>{t("common.loading")}</span>
        </div>
      </div>
    );
  }

  if (suggestions.length === 0) {
    return null; // Don't show panel if no suggestions
  }

  return (
    <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-yellow-200 dark:border-yellow-800 p-4 space-y-4">
      {/* Header */}
      <div className="flex items-center gap-2">
        <span className="text-xl">⚠️</span>
        <h3 className="font-semibold text-slate-900 dark:text-white">
          {t("suggestion.title")}
        </h3>
        <span className="ml-auto px-2 py-0.5 bg-yellow-100 dark:bg-yellow-900 text-yellow-800 dark:text-yellow-200 text-xs rounded-full">
          {suggestions.length}
        </span>
      </div>

      {/* Error message */}
      {error && (
        <div className="px-3 py-2 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg">
          <span className="text-sm text-red-600 dark:text-red-400">{error}</span>
        </div>
      )}

      {/* Suggestions list */}
      <div className="space-y-3">
        {suggestions.map((suggestion) => (
          <div
            key={suggestion.id}
            className="border border-slate-200 dark:border-slate-700 rounded-lg overflow-hidden"
          >
            {/* Suggestion header */}
            <div
              className="flex items-start gap-3 p-3 bg-slate-50 dark:bg-slate-900 cursor-pointer hover:bg-slate-100 dark:hover:bg-slate-800"
              onClick={() => setExpandedId(expandedId === suggestion.id ? null : suggestion.id)}
            >
              <span className="text-lg mt-0.5">💡</span>
              <div className="flex-1 min-w-0">
                <div className="font-medium text-slate-900 dark:text-white text-sm">
                  {suggestion.suggested_label}
                </div>
                <div className="text-xs text-slate-500 mt-0.5">
                  {formatTime(suggestion.created_at)}
                </div>
              </div>
              <svg
                className={`w-5 h-5 text-slate-400 transition-transform ${
                  expandedId === suggestion.id ? "rotate-180" : ""
                }`}
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
              </svg>
            </div>

            {/* Expanded content */}
            {expandedId === suggestion.id && (
              <div className="p-3 border-t border-slate-200 dark:border-slate-700 space-y-3">
                {/* Description */}
                {suggestion.suggested_description && (
                  <div>
                    <div className="text-xs font-medium text-slate-500 mb-1">
                      {t("suggestion.description")}
                    </div>
                    <div className="text-sm text-slate-700 dark:text-slate-300">
                      {suggestion.suggested_description}
                    </div>
                  </div>
                )}

                {/* Search evidence */}
                {suggestion.search_evidence && suggestion.search_evidence.length > 0 && (
                  <div>
                    <div className="text-xs font-medium text-slate-500 mb-1">
                      {t("suggestion.evidence")}
                    </div>
                    <div className="space-y-2">
                      {suggestion.search_evidence.slice(0, 3).map((evidence, idx) => (
                        <div
                          key={idx}
                          className="text-xs text-slate-600 dark:text-slate-400 bg-slate-100 dark:bg-slate-800 p-2 rounded"
                        >
                          {evidence.content}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Action buttons */}
                <div className="flex items-center gap-2 pt-2">
                  <button
                    onClick={() => handleAccept(suggestion.id, suggestion)}
                    disabled={processing === suggestion.id}
                    className="flex-1 px-3 py-2 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700 disabled:bg-slate-400 disabled:cursor-not-allowed transition-colors"
                  >
                    {processing === suggestion.id ? (
                      <span className="flex items-center justify-center gap-2">
                        <span className="animate-spin h-4 w-4 border-2 border-white border-t-transparent rounded-full"></span>
                      </span>
                    ) : (
                      t("suggestion.accept")
                    )}
                  </button>
                  <button
                    onClick={() => handleIgnore(suggestion.id)}
                    disabled={processing === suggestion.id}
                    className="px-3 py-2 bg-slate-200 dark:bg-slate-700 text-slate-700 dark:text-slate-300 text-sm rounded-lg hover:bg-slate-300 dark:hover:bg-slate-600 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                  >
                    {t("suggestion.ignore")}
                  </button>
                </div>
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Help text */}
      <div className="text-xs text-slate-500 text-center">
        {t("suggestion.helpText")}
      </div>
    </div>
  );
}
