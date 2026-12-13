/**
 :: A dialogue box where nodes are marked to be realistic
 :: For recording actual events that have occurred at nodes
 */

"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { MarkRealityRequest } from "@/lib/api";

interface MarkRealityDialogProps {
  isOpen: boolean;
  nodeId: string;
  nodeLabel: string;
  nodeDescription?: string;
  nodeType?: string; // Node Type
  onClose: () => void;
  onSubmit: (data: MarkRealityRequest) => Promise<void>;
  isLinearMode?: boolean;
}

export default function MarkRealityDialog({
  isOpen,
  nodeId,
  nodeLabel,
  nodeDescription,
  nodeType,
  onClose,
  onSubmit,
  isLinearMode = false,
}: MarkRealityDialogProps) {
  const t = useTranslations();

  // Linear mode and terminal mode uses different outcome type
  type EndStateOutcome = "better" | "expected" | "worse" | "different";
  type LinearOutcome = "confirmed" | "modified" | "rejected";
  type OutcomeType = EndStateOutcome | LinearOutcome;

  const defaultOutcome: OutcomeType = isLinearMode ? "confirmed" : "expected";
  const [outcomeType, setOutcomeType] = useState<OutcomeType>(defaultOutcome);
  const [actualOutcome, setActualOutcome] = useState("");
  const [userNotes, setUserNotes] = useState("");
  const [newFacts, setNewFacts] = useState("");
  const [actualDate, setActualDate] = useState(
    new Date().toISOString().split("T")[0]
  );
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (!actualOutcome.trim()) {
      alert(t("markReality.errorRequired"));
      return;
    }

    try {
      setSubmitting(true);

      const data: MarkRealityRequest = {
        outcome_type: outcomeType,
        actual_outcome: actualOutcome,
        user_notes: userNotes || undefined,
        new_facts: newFacts
          ? newFacts.split("\n").filter((f) => f.trim())
          : undefined,
        actual_date: actualDate || undefined,
      };

      await onSubmit(data);

      // Reset Forms
      setOutcomeType(defaultOutcome);
      setActualOutcome("");
      setUserNotes("");
      setNewFacts("");
      setActualDate(new Date().toISOString().split("T")[0]);

      onClose();
    } catch (error) {
      console.error("Failed to mark reality:", error);
      alert(t("markReality.errorFailed"));
    } finally {
      setSubmitting(false);
    }
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50" data-testid="mark-reality-dialog">
      <div className="bg-white dark:bg-slate-800 rounded-lg shadow-xl max-w-2xl w-full max-h-[90vh] overflow-y-auto">
        {/* Header */}
        <div className="border-b border-slate-200 dark:border-slate-700 px-6 py-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-xl font-semibold text-slate-900 dark:text-white">
                {isLinearMode
                  ? "How's it going?"
                  : t("markReality.title")}
              </h2>
              <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">
                {isLinearMode
                  ? "Select the actual results of this step and the system will automatically move to the next step"
                  : t("markReality.subtitle")}
              </p>
            </div>
            <button
              onClick={onClose}
              className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-300"
            >
              <svg
                className="w-6 h-6"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M6 18L18 6M6 6l12 12"
                />
              </svg>
            </button>
          </div>
        </div>

        {/* Content */}
        <form onSubmit={handleSubmit} className="px-6 py-4 space-y-6">
          {/* Final node warning */}
          {nodeType === "end_state" && !isLinearMode && (
            <div className="bg-yellow-50 dark:bg-yellow-900/20 border border-yellow-200 dark:border-yellow-800 rounded-lg p-4">
              <div className="flex items-start gap-2">
                <span className="text-yellow-600 dark:text-yellow-400 text-lg">⚠️</span>
                <p className="text-sm text-yellow-800 dark:text-yellow-200">
                  {t("endStateWarning") || "You are marking the final node. The project will reach the end point after the tag, and it is not possible to generate a projection again."}
                </p>
              </div>
            </div>
          )}

          {/* Node Information */}
          <div className="bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800 rounded-lg p-4">
            <div className="text-sm font-medium text-blue-900 dark:text-blue-200 mb-1">
              {t("markReality.nodeLabel")}: {nodeLabel}
            </div>
            {nodeDescription && (
              <div className="text-xs text-blue-700 dark:text-blue-300">
                {nodeDescription}
              </div>
            )}
          </div>

          {/* Result type - Show different options according to mode */}
          <div>
            <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              {isLinearMode
                ? t("markReality.linearOutcomeTypeLabel")
                : t("markReality.outcomeTypeLabel")} *
            </label>
            <div className={`grid gap-3 ${isLinearMode ? "grid-cols-3" : "grid-cols-2"}`}>
              {isLinearMode ? (
                // Linear mode: confirmed / Modified / reprojected
                <>
                  <button
                    type="button"
                    onClick={() => setOutcomeType("confirmed")}
                    className={`px-4 py-3 rounded-lg border-2 transition-all ${
                      outcomeType === "confirmed"
                        ? "border-green-500 bg-green-50 dark:bg-green-900/20"
                        : "border-slate-200 dark:border-slate-700 hover:border-slate-300"
                    }`}
                  >
                    <div className="text-2xl mb-1">✓</div>
                    <div className="text-sm font-medium text-slate-900 dark:text-white">
                      {t("markReality.linearOutcomeConfirmed")}
                    </div>
                    <div className="text-xs text-slate-500 mt-1">
                      {t("markReality.linearOutcomeConfirmedDesc")}
                    </div>
                  </button>
                  <button
                    type="button"
                    onClick={() => setOutcomeType("modified")}
                    className={`px-4 py-3 rounded-lg border-2 transition-all ${
                      outcomeType === "modified"
                        ? "border-amber-500 bg-amber-50 dark:bg-amber-900/20"
                        : "border-slate-200 dark:border-slate-700 hover:border-slate-300"
                    }`}
                  >
                    <div className="text-2xl mb-1">✏️</div>
                    <div className="text-sm font-medium text-slate-900 dark:text-white">
                      {t("markReality.linearOutcomeModified")}
                    </div>
                    <div className="text-xs text-slate-500 mt-1">
                      {t("markReality.linearOutcomeModifiedDesc")}
                    </div>
                  </button>
                  <button
                    type="button"
                    onClick={() => setOutcomeType("rejected")}
                    className={`px-4 py-3 rounded-lg border-2 transition-all ${
                      outcomeType === "rejected"
                        ? "border-red-500 bg-red-50 dark:bg-red-900/20"
                        : "border-slate-200 dark:border-slate-700 hover:border-slate-300"
                    }`}
                  >
                    <div className="text-2xl mb-1">✗</div>
                    <div className="text-sm font-medium text-slate-900 dark:text-white">
                      {t("markReality.linearOutcomeRejected")}
                    </div>
                    <div className="text-xs text-slate-500 mt-1">
                      {t("markReality.linearOutcomeRejectedDesc")}
                    </div>
                  </button>
                </>
              ) : (
                // Final mode: matter / quoted / work / destination
                [
                  {
                    value: "better" as const,
                    label: t("markReality.outcomeTypeBetter"),
                    color: "green",
                    icon: "📈",
                  },
                  {
                    value: "expected" as const,
                    label: t("markReality.outcomeTypeExpected"),
                    color: "blue",
                    icon: "✓",
                  },
                  {
                    value: "worse" as const,
                    label: t("markReality.outcomeTypeWorse"),
                    color: "red",
                    icon: "📉",
                  },
                  {
                    value: "different" as const,
                    label: t("markReality.outcomeTypeDifferent"),
                    color: "amber",
                    icon: "🔄",
                  },
                ].map((option) => (
                  <button
                    key={option.value}
                    type="button"
                    onClick={() => setOutcomeType(option.value)}
                    className={`px-4 py-3 rounded-lg border-2 transition-all ${
                      outcomeType === option.value
                        ? `border-${option.color}-500 bg-${option.color}-50 dark:bg-${option.color}-900/20`
                        : "border-slate-200 dark:border-slate-700 hover:border-slate-300"
                    }`}
                  >
                    <div className="text-2xl mb-1">{option.icon}</div>
                    <div className="text-sm font-medium text-slate-900 dark:text-white">
                      {option.label}
                    </div>
                  </button>
                ))
              )}
            </div>
          </div>

          {/* Actual results */}
          <div>
            <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              {t("markReality.actualOutcomeLabel")} *
            </label>
            <textarea
              value={actualOutcome}
              onChange={(e) => setActualOutcome(e.target.value)}
              rows={4}
              required
              placeholder={
                isLinearMode
                  ? "What has actually happened to this step? (Preliminary)"
                  : t("markReality.actualOutcomePlaceholder")
              }
              className="w-full px-3 py-2 border border-slate-300 dark:border-slate-600 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-white"
            />
          </div>

          {/* Date of occurrence */}
          <div>
            <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              {t("markReality.actualDateLabel")}
            </label>
            <input
              type="date"
              value={actualDate}
              onChange={(e) => setActualDate(e.target.value)}
              className="w-full px-3 py-2 border border-slate-300 dark:border-slate-600 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-white"
            />
          </div>

          {/* New discoveries */}
          <div>
            <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              {t("markReality.newFactsLabel")}
            </label>
            <textarea
              value={newFacts}
              onChange={(e) => setNewFacts(e.target.value)}
              rows={3}
              placeholder={t("markReality.newFactsPlaceholder")}
              className="w-full px-3 py-2 border border-slate-300 dark:border-slate-600 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-white"
            />
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
              {t("markReality.newFactsHelp")}
            </p>
          </div>

          {/* Remarks */}
          <div>
            <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              {t("markReality.userNotesLabel")}
            </label>
            <textarea
              value={userNotes}
              onChange={(e) => setUserNotes(e.target.value)}
              rows={2}
              placeholder={t("markReality.userNotesPlaceholder")}
              className="w-full px-3 py-2 border border-slate-300 dark:border-slate-600 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-white"
            />
          </div>

          {/* Hint Information */}
          {isLinearMode ? (
            // Linear mode: Blue pointer box
            <div className="bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800 rounded-lg p-4">
              <div className="flex items-start gap-3">
                <span className="text-xl">ℹ️</span>
                <div className="text-sm text-blue-800 dark:text-blue-200">
                  <div className="font-medium mb-1">Linear reasoning mode</div>
                  <p className="text-blue-700 dark:text-blue-300">
                    After confirmation, the frontier automatically moves to the next step of this node. The system will continue to develop a possible next evolutionary path.
                  </p>
                </div>
              </div>
            </div>
          ) : (
            // Final Priority Mode: Yellow Warning Box
            <div className="bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-800 rounded-lg p-4">
              <div className="flex items-start gap-3">
                <span className="text-xl">⚠️</span>
                <div className="text-sm text-amber-800 dark:text-amber-200">
                  <div className="font-medium mb-1">{t("markReality.warningTitle")}</div>
                  <ul className="list-disc list-inside space-y-1 text-amber-700 dark:text-amber-300">
                    <li>{t("markReality.warningAction1")}</li>
                    <li>{t("markReality.warningAction2")}</li>
                    <li>{t("markReality.warningAction3")}</li>
                  </ul>
                </div>
              </div>
            </div>
          )}

          {/* Actions */}
          <div className="flex items-center justify-end gap-3 pt-4 border-t border-slate-200 dark:border-slate-700">
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
              className="px-4 py-2 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700 rounded-lg transition-colors disabled:opacity-50"
            >
              {t("common.cancel")}
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-6 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors disabled:bg-slate-400 disabled:cursor-not-allowed font-medium"
            >
              {submitting ? t("markReality.submitting") : t("markReality.confirmMark")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
