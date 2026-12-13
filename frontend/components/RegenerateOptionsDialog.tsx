/**
 :: A dialogue box for predicting options for updates
 :: After marking reality pops up, allowing users to choose how to update projections
 *
 * Refer to FUTURE_VISION.md "Core Operation Reference" chapter.
 */

"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";

export type RegenerateMode = "none" | "probability" | "paths" | "full";

interface RegenerateOptionsDialogProps {
  isOpen: boolean;
  onClose: () => void;
  onConfirm: (mode: RegenerateMode) => void;
  excludedNodesCount?: number;
  isLoading?: boolean;
}

export default function RegenerateOptionsDialog({
  isOpen,
  onClose,
  onConfirm,
  excludedNodesCount = 0,
  isLoading = false,
}: RegenerateOptionsDialogProps) {
  const t = useTranslations();
  const [selectedMode, setSelectedMode] = useState<RegenerateMode>("none");

  if (!isOpen) return null;

  const handleConfirm = () => {
    onConfirm(selectedMode);
  };

  const modes: Array<{
    id: RegenerateMode;
    icon: string;
    llmRequired: boolean;
    cost: "none" | "low" | "medium" | "high";
  }> = [
    {
      id: "none",
      icon: "⏭️",
      llmRequired: false,
      cost: "none",
    },
    {
      id: "probability",
      icon: "📊",
      llmRequired: true,
      cost: "low",
    },
    {
      id: "paths",
      icon: "🔄",
      llmRequired: true,
      cost: "medium",
    },
    {
      id: "full",
      icon: "🔮",
      llmRequired: true,
      cost: "high",
    },
  ];

  const costColors = {
    none: "bg-slate-100 dark:bg-slate-700 text-slate-600 dark:text-slate-400",
    low: "bg-green-100 dark:bg-green-900/30 text-green-700 dark:text-green-400",
    medium: "bg-yellow-100 dark:bg-yellow-900/30 text-yellow-700 dark:text-yellow-400",
    high: "bg-red-100 dark:bg-red-900/30 text-red-700 dark:text-red-400",
  };

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50" data-testid="regenerate-dialog">
      <div className="bg-white dark:bg-slate-800 rounded-lg shadow-xl max-w-2xl w-full mx-4 max-h-[90vh] overflow-y-auto">
        {/* Header */}
        <div className="border-b border-slate-200 dark:border-slate-700 p-6">
          <h2 className="text-xl font-semibold text-slate-900 dark:text-white">
            {t("regenerate.title")}
          </h2>
          <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">
            {excludedNodesCount > 0
              ? t("regenerate.subtitleWithPruned", { count: excludedNodesCount })
              : t("regenerate.subtitle")}
          </p>
        </div>

        {/* Mode Options */}
        <div className="p-6 space-y-3">
          {modes.map((mode) => (
            <button
              key={mode.id}
              onClick={() => setSelectedMode(mode.id)}
              disabled={isLoading}
              className={`
                w-full text-left p-4 rounded-lg border-2 transition-all
                ${
                  selectedMode === mode.id
                    ? "border-blue-500 bg-blue-50 dark:bg-blue-900/20"
                    : "border-slate-200 dark:border-slate-700 hover:border-slate-300 dark:hover:border-slate-600"
                }
                ${isLoading ? "opacity-50 cursor-not-allowed" : "cursor-pointer"}
              `}
            >
              <div className="flex items-start gap-4">
                {/* Icon */}
                <div className="text-3xl flex-shrink-0">{mode.icon}</div>

                {/* Content */}
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-1">
                    <h3 className="font-semibold text-slate-900 dark:text-white">
                      {t(`regenerate.modes.${mode.id}.name`)}
                    </h3>
                    {mode.id === "none" && (
                      <span className="text-xs px-2 py-0.5 bg-green-100 dark:bg-green-900/30 text-green-700 dark:text-green-400 rounded">
                        {t("regenerate.default")}
                      </span>
                    )}
                    <span className={`text-xs px-2 py-0.5 rounded ${costColors[mode.cost]}`}>
                      {t(`regenerate.cost.${mode.cost}`)}
                    </span>
                  </div>
                  <p className="text-sm text-slate-600 dark:text-slate-400 mb-2">
                    {t(`regenerate.modes.${mode.id}.description`)}
                  </p>

                  {/* Features */}
                  <ul className="text-xs text-slate-500 dark:text-slate-500 space-y-1">
                    {(t.raw(`regenerate.modes.${mode.id}.features`) as string[]).map(
                      (feature, idx) => (
                        <li key={idx} className="flex items-start gap-2">
                          <span className="text-blue-500 mt-0.5">✓</span>
                          <span>{feature}</span>
                        </li>
                      )
                    )}
                  </ul>
                </div>

                {/* Radio indicator */}
                <div className="flex-shrink-0 mt-1">
                  <div
                    className={`
                      w-5 h-5 rounded-full border-2 flex items-center justify-center
                      ${
                        selectedMode === mode.id
                          ? "border-blue-500 bg-blue-500"
                          : "border-slate-300 dark:border-slate-600"
                      }
                    `}
                  >
                    {selectedMode === mode.id && (
                      <div className="w-2 h-2 bg-white rounded-full" />
                    )}
                  </div>
                </div>
              </div>
            </button>
          ))}
        </div>

        {/* Footer */}
        <div className="border-t border-slate-200 dark:border-slate-700 p-6 flex items-center justify-between">
          <button
            onClick={onClose}
            disabled={isLoading}
            className="px-4 py-2 text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white transition-colors disabled:opacity-50"
          >
            {t("common.cancel")}
          </button>
          <button
            onClick={handleConfirm}
            disabled={isLoading}
            className="px-6 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors font-medium disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-2"
          >
            {isLoading && (
              <svg className="animate-spin h-4 w-4" viewBox="0 0 24 24">
                <circle
                  className="opacity-25"
                  cx="12"
                  cy="12"
                  r="10"
                  stroke="currentColor"
                  strokeWidth="4"
                  fill="none"
                />
                <path
                  className="opacity-75"
                  fill="currentColor"
                  d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"
                />
              </svg>
            )}
            {t("regenerate.confirm")}
          </button>
        </div>
      </div>
    </div>
  );
}
