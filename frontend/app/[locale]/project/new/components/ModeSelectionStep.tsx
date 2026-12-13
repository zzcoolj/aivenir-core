/**
 :: Mode selection step components
 :: The first step of the user-created project: selecting a mode of reasoning
 */

"use client";

import { useTranslations } from "next-intl";

interface ModeSelectionStepProps {
  selectedMode: "end_state_first" | "linear" | null;
  onSelectMode: (mode: "end_state_first" | "linear") => void;
  onConfirm: () => void;  // Confirm your choice and move on.
}

export default function ModeSelectionStep({
  selectedMode,
  onSelectMode,
  onConfirm,
}: ModeSelectionStepProps) {
  const t = useTranslations("newProject");
  const tModes = useTranslations("modes");

  return (
    <div className="max-w-4xl mx-auto">
      <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 p-8">
        {/* Title */}
        <div className="text-center mb-8">
          <h2 className="text-2xl font-bold text-slate-900 dark:text-white mb-2">
            {t("modeSelection.title")}
          </h2>
          <p className="text-slate-600 dark:text-slate-400">
            {t("modeSelection.subtitle")}
          </p>
        </div>

        {/* Mode Selection Card */}
        <div className="grid md:grid-cols-2 gap-6">
          {/* End state priority mode */}
          <button
            type="button"
            onClick={() => onSelectMode("end_state_first")}
            className={`group p-6 border-2 rounded-xl text-left transition-all transform hover:scale-[1.02] ${
              selectedMode === "end_state_first"
                ? "border-blue-500 bg-blue-50 dark:bg-blue-900/20 shadow-lg"
                : "border-slate-200 dark:border-slate-700 hover:border-blue-300 dark:hover:border-blue-600 hover:shadow-md"
            }`}
          >
            {/* Icon */}
            <div className="text-5xl mb-4">🎯</div>

            {/* Title */}
            <h3 className="text-xl font-bold text-slate-900 dark:text-white mb-2">
              {tModes("endStateFirst.title")}
            </h3>

            {/* Description */}
            <p className="text-sm text-slate-600 dark:text-slate-400 mb-4">
              {tModes("endStateFirst.description")}
            </p>

            {/* Characteristic List */}
            <ul className="space-y-2 text-sm text-slate-700 dark:text-slate-300">
              <li className="flex items-start gap-2">
                <span className="text-green-500 mt-0.5">✓</span>
                <span>{tModes("endStateFirst.feature1")}</span>
              </li>
              <li className="flex items-start gap-2">
                <span className="text-green-500 mt-0.5">✓</span>
                <span>{tModes("endStateFirst.feature2")}</span>
              </li>
              <li className="flex items-start gap-2">
                <span className="text-green-500 mt-0.5">✓</span>
                <span>{tModes("endStateFirst.feature3")}</span>
              </li>
            </ul>

            {/* Selected indicator */}
            {selectedMode === "end_state_first" && (
              <div className="mt-4 flex items-center gap-2 text-blue-600 dark:text-blue-400 font-medium">
                <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 20 20">
                  <path
                    fillRule="evenodd"
                    d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z"
                    clipRule="evenodd"
                  />
                </svg>
                <span className="text-sm">{t("modeSelection.selected")}</span>
              </div>
            )}
          </button>

          {/* Linear reasoning mode */}
          <button
            type="button"
            onClick={() => onSelectMode("linear")}
            className={`group p-6 border-2 rounded-xl text-left transition-all transform hover:scale-[1.02] ${
              selectedMode === "linear"
                ? "border-blue-500 bg-blue-50 dark:bg-blue-900/20 shadow-lg"
                : "border-slate-200 dark:border-slate-700 hover:border-blue-300 dark:hover:border-blue-600 hover:shadow-md"
            }`}
          >
            {/* Icon */}
            <div className="text-5xl mb-4">📈</div>

            {/* Title */}
            <h3 className="text-xl font-bold text-slate-900 dark:text-white mb-2">
              {tModes("linear.title")}
            </h3>

            {/* Description */}
            <p className="text-sm text-slate-600 dark:text-slate-400 mb-4">
              {tModes("linear.description")}
            </p>

            {/* Characteristic List */}
            <ul className="space-y-2 text-sm text-slate-700 dark:text-slate-300">
              <li className="flex items-start gap-2">
                <span className="text-green-500 mt-0.5">✓</span>
                <span>{tModes("linear.feature1")}</span>
              </li>
              <li className="flex items-start gap-2">
                <span className="text-green-500 mt-0.5">✓</span>
                <span>{tModes("linear.feature2")}</span>
              </li>
              <li className="flex items-start gap-2">
                <span className="text-green-500 mt-0.5">✓</span>
                <span>{tModes("linear.feature3")}</span>
              </li>
            </ul>

            {/* Selected indicator */}
            {selectedMode === "linear" && (
              <div className="mt-4 flex items-center gap-2 text-blue-600 dark:text-blue-400 font-medium">
                <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 20 20">
                  <path
                    fillRule="evenodd"
                    d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z"
                    clipRule="evenodd"
                  />
                </svg>
                <span className="text-sm">{t("modeSelection.selected")}</span>
              </div>
            )}

          </button>
        </div>

        {/* Bottom prompt */}
        <div className="mt-8 p-4 bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-800 rounded-lg">
          <div className="flex items-start gap-3">
            <svg
              className="w-5 h-5 text-amber-600 dark:text-amber-400 flex-shrink-0 mt-0.5"
              fill="currentColor"
              viewBox="0 0 20 20"
            >
              <path
                fillRule="evenodd"
                d="M8.257 3.099c.765-1.36 2.722-1.36 3.486 0l5.58 9.92c.75 1.334-.213 2.98-1.742 2.98H4.42c-1.53 0-2.493-1.646-1.743-2.98l5.58-9.92zM11 13a1 1 0 11-2 0 1 1 0 012 0zm-1-8a1 1 0 00-1 1v3a1 1 0 002 0V6a1 1 0 00-1-1z"
                clipRule="evenodd"
              />
            </svg>
            <div>
              <p className="text-sm font-medium text-amber-800 dark:text-amber-300 mb-1">
                {t("modeSelection.warning")}
              </p>
              <p className="text-xs text-amber-700 dark:text-amber-400">
                {t("reasoningModeHelp")}
              </p>
            </div>
          </div>
        </div>

        {/* Continue button */}
        {selectedMode && (
          <div className="mt-6 flex justify-center">
            <button
              type="button"
              onClick={onConfirm}
              className="px-8 py-3 bg-blue-600 hover:bg-blue-700 text-white font-medium rounded-lg transition-colors flex items-center gap-2"
            >
              {t("modeSelection.continue")}
              <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" strokeWidth={2} stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" d="M13.5 4.5 21 12m0 0-7.5 7.5M21 12H3" />
              </svg>
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
