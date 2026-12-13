/**
 :: Fullscreen load mask components
 * Show progress for time-consuming operations (e.g. simulation run)
 */

"use client";

import { useTranslations } from "next-intl";

export interface LoadingStage {
  key: string;
  labelKey: string; // i18n key
}

interface FullScreenLoaderProps {
  isVisible: boolean;
  currentStage: string;
  stages?: LoadingStage[];
}

export default function FullScreenLoader({
  isVisible,
  currentStage,
  stages,
}: FullScreenLoaderProps) {
  const t = useTranslations();

  if (!isVisible) return null;

  // Fetch the display text at the current stage
  const getStageText = () => {
    if (stages) {
      const stage = stages.find((s) => s.key === currentStage);
      if (stage) {
        return t(stage.labelKey);
      }
    }
    // If you cannot find a matching stage, try using currentStage directly as the key.
    try {
      return t(currentStage);
    } catch {
      return currentStage;
    }
  };

  return (
    <div className="fixed inset-0 bg-slate-900/80 backdrop-blur-sm flex items-center justify-center z-50">
      <div className="bg-white dark:bg-slate-800 rounded-2xl shadow-2xl p-8 max-w-md w-full mx-4 text-center">
        {/* Spinner */}
        <div className="relative w-16 h-16 mx-auto mb-6">
          {/* Outer Circle */}
          <div className="absolute inset-0 rounded-full border-4 border-slate-200 dark:border-slate-700"></div>
          {/* Circle */}
          <div className="absolute inset-0 rounded-full border-4 border-transparent border-t-blue-500 animate-spin"></div>
          {/* Internal Icon */}
          <div className="absolute inset-0 flex items-center justify-center">
            <span className="text-2xl">🎯</span>
          </div>
        </div>

        {/* Current Phase Text */}
        <h3 className="text-lg font-semibold text-slate-900 dark:text-white mb-2">
          {getStageText()}
        </h3>

        {/* Hint text */}
        <p className="text-sm text-slate-500 dark:text-slate-400">
          {t("fullScreenLoader.pleaseWait")}
        </p>

        {/* Progress indicator - if there are multiple stages */}
        {stages && stages.length > 1 && (
          <div className="mt-6 flex items-center justify-center gap-2">
            {stages.map((stage, index) => {
              const currentIndex = stages.findIndex((s) => s.key === currentStage);
              const isCompleted = index < currentIndex;
              const isCurrent = stage.key === currentStage;

              return (
                <div
                  key={stage.key}
                  className={`w-2 h-2 rounded-full transition-colors ${
                    isCompleted
                      ? "bg-green-500"
                      : isCurrent
                        ? "bg-blue-500"
                        : "bg-slate-300 dark:bg-slate-600"
                  }`}
                />
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
