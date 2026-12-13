/**
 * AI Extraction Result Preview Component
 */

"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { ExtractedProjectData, ExtractedStakeholder } from "../types";

interface ExtractedPreviewProps {
  data: ExtractedProjectData;
  onAccept: () => void;
  onRestart: () => void;
}

export default function ExtractedPreview({
  data,
  onAccept,
  onRestart,
}: ExtractedPreviewProps) {
  const t = useTranslations("endStateInput.aiGuide.preview");
  const fields = useTranslations("endStateInput.newProject");

  return (
    <div className="max-w-4xl mx-auto">
      <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700">
        {/* Title */}
        <div className="border-b border-slate-200 dark:border-slate-700 p-6">
          <h2 className="text-xl font-semibold text-slate-900 dark:text-white">
            {t("title")}
          </h2>
          <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">
            {t("subtitle")}
          </p>

          {/* Confidence */}
          <div className="mt-4 flex items-center gap-2">
            <span className="text-sm text-slate-600 dark:text-slate-400">
              {t("confidence")}:
            </span>
            <div className="flex items-center gap-1">
              <div className="w-24 h-2 bg-slate-200 dark:bg-slate-600 rounded-full overflow-hidden">
                <div
                  className={`h-full ${
                    data.extractionConfidence >= 0.7
                      ? "bg-green-500"
                      : data.extractionConfidence >= 0.4
                        ? "bg-amber-500"
                        : "bg-red-500"
                  }`}
                  style={{ width: `${data.extractionConfidence * 100}%` }}
                />
              </div>
              <span className="text-sm font-medium text-slate-700 dark:text-slate-300">
                {Math.round(data.extractionConfidence * 100)}%
              </span>
            </div>
          </div>

          {/* Warning */}
          {data.warnings.length > 0 && (
            <div className="mt-4 p-3 bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-800 rounded-lg">
              <p className="text-sm font-medium text-amber-800 dark:text-amber-300 mb-1">
                {t("warnings")}:
              </p>
              <ul className="text-sm text-amber-700 dark:text-amber-400 list-disc list-inside">
                {data.warnings.map((warning, idx) => (
                  <li key={idx}>{warning}</li>
                ))}
              </ul>
            </div>
          )}
        </div>

        {/* Content */}
        <div className="p-6 space-y-6">
          {/* Project name */}
          <div>
            <h3 className="text-sm font-medium text-slate-600 dark:text-slate-400 mb-2">
              {fields("nameLabel")}
            </h3>
            <p className="text-lg font-semibold text-slate-900 dark:text-white">
              {data.name}
              {data.name_english && (
                <span className="text-sm font-normal text-slate-500 dark:text-slate-400 ml-2">
                  ({data.name_english})
                </span>
              )}
            </p>
          </div>

          {/* Project background */}
          <div>
            <h3 className="text-sm font-medium text-slate-600 dark:text-slate-400 mb-2">
              {fields("contextLabel")}
            </h3>
            <div className="p-4 bg-slate-50 dark:bg-slate-900 rounded-lg">
              <p className="text-sm text-slate-700 dark:text-slate-300 whitespace-pre-wrap">
                {data.context || "(No project background was extracted)"}
              </p>
            </div>
          </div>

          {/* Stakeholders */}
          <div>
            <h3 className="text-sm font-medium text-slate-600 dark:text-slate-400 mb-3">
              {fields("stakeholdersLabel")} ({data.stakeholders.length})
            </h3>
            <div className="space-y-4">
              {data.stakeholders.map((stakeholder, idx) => (
                <StakeholderCard key={idx} stakeholder={stakeholder} />
              ))}
            </div>
          </div>
        </div>

        {/* Bottom button */}
        <div className="border-t border-slate-200 dark:border-slate-700 p-6 flex items-center justify-between">
          <button
            onClick={onRestart}
            className="px-4 py-2 text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white transition-colors"
          >
            {t("reextract")}
          </button>
          <div className="flex items-center gap-3">
            <span className="text-xs text-slate-500 dark:text-slate-400">
              {t("editHint")}
            </span>
            <button
              onClick={onAccept}
              className="px-6 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors font-medium"
            >
              {t("accept")}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

// ============================================================================
// Subcomponent
// ============================================================================

function StakeholderCard({ stakeholder }: { stakeholder: ExtractedStakeholder }) {
  const t = useTranslations("endStateInput.aiGuide.explanations");
  const fields = useTranslations("endStateInput.newProject");
  const [expanded, setExpanded] = useState(false);

  return (
    <div className="border border-slate-200 dark:border-slate-700 rounded-lg p-4">
      {/* Head */}
      <div className="flex items-start justify-between mb-3">
        <h4 className="font-medium text-slate-900 dark:text-white">
          {stakeholder.name}
        </h4>
        <button
          onClick={() => setExpanded(!expanded)}
          className="text-xs text-blue-600 dark:text-blue-400 hover:underline"
        >
          {expanded ? t("hideAnalysis") : t("viewAIAnalysis")}
        </button>
      </div>

      {/* Number Fields */}
      <div className="grid grid-cols-3 gap-4">
        <NumericField
          kind="leverage"
          label={fields("leverage")}
          value={stakeholder.leverage}
          explanation={stakeholder.leverageExplanation}
          showExplanation={expanded}
        />
        <NumericField
          kind="resistance"
          label={fields("resistance")}
          value={stakeholder.resistance}
          explanation={stakeholder.resistanceExplanation}
          showExplanation={expanded}
        />
        <NumericField
          kind="relationship"
          label={fields("relationship")}
          value={stakeholder.relationship}
          explanation={stakeholder.relationshipExplanation}
          showExplanation={expanded}
        />
      </div>

      {/* Hidden agenda */}
      {stakeholder.hiddenAgenda && (
        <div className="mt-3 pt-3 border-t border-slate-200 dark:border-slate-700">
          <p className="text-xs text-slate-500 dark:text-slate-400 mb-1">
            {fields("hiddenAgenda")}
          </p>
          <p className="text-sm text-slate-700 dark:text-slate-300">
            {stakeholder.hiddenAgenda}
          </p>
        </div>
      )}

      {/* Score explanations */}
      {expanded && (
        <div className="mt-4 p-3 bg-blue-50 dark:bg-blue-900/20 rounded-lg space-y-2">
          <p className="text-xs font-medium text-blue-800 dark:text-blue-300 mb-2">
            {t("aiExplanation")}
          </p>
          {stakeholder.leverageExplanation && (
            <div className="text-xs text-blue-700 dark:text-blue-400">
              <span className="font-medium">{fields("leverage")}: {stakeholder.leverage}</span>{" "}
              {stakeholder.leverageExplanation}
            </div>
          )}
          {stakeholder.resistanceExplanation && (
            <div className="text-xs text-blue-700 dark:text-blue-400">
              <span className="font-medium">{fields("resistance")}: {stakeholder.resistance}</span>{" "}
              {stakeholder.resistanceExplanation}
            </div>
          )}
          {stakeholder.relationshipExplanation && (
            <div className="text-xs text-blue-700 dark:text-blue-400">
              <span className="font-medium">{fields("relationship")}: {stakeholder.relationship}</span>{" "}
              {stakeholder.relationshipExplanation}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function NumericField({
  kind,
  label,
  value,
  explanation,
  showExplanation,
}: {
  kind: "leverage" | "resistance" | "relationship";
  label: string;
  value: number;
  explanation?: string;
  showExplanation: boolean;
}) {
  const [showTooltip, setShowTooltip] = useState(false);

  // Colours based on values
  const getColor = () => {
    if (kind === "leverage") {
      return value >= 7 ? "text-green-600" : value >= 4 ? "text-amber-600" : "text-slate-600";
    }
    if (kind === "resistance") {
      return value >= 7 ? "text-red-600" : value >= 4 ? "text-amber-600" : "text-green-600";
    }
    // Relationship
    return value >= 7 ? "text-green-600" : value >= 4 ? "text-amber-600" : "text-red-600";
  };

  return (
    <div className="relative">
      <div className="flex items-center gap-1">
        <span className="text-xs text-slate-500 dark:text-slate-400">{label}</span>
        {explanation && !showExplanation && (
          <button
            type="button"
            onMouseEnter={() => setShowTooltip(true)}
            onMouseLeave={() => setShowTooltip(false)}
            onClick={() => setShowTooltip(!showTooltip)}
            className="text-blue-500 hover:text-blue-600"
          >
            <InfoIcon className="w-3 h-3" />
          </button>
        )}
      </div>
      <p className={`text-lg font-semibold ${getColor()}`}>
        {value}/10
      </p>

      {/* Tooltip */}
      {showTooltip && explanation && (
        <div className="absolute z-10 left-0 top-full mt-1 w-64 p-3 bg-slate-800 text-white text-xs rounded-lg shadow-lg">
          <div className="font-medium mb-1">AI Explanation:</div>
          <div className="text-slate-300">{explanation}</div>
          <div className="absolute -top-1.5 left-4 w-3 h-3 bg-slate-800 rotate-45" />
        </div>
      )}
    </div>
  );
}

function InfoIcon({ className }: { className?: string }) {
  return (
    <svg
      className={className}
      fill="none"
      viewBox="0 0 24 24"
      strokeWidth={1.5}
      stroke="currentColor"
    >
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        d="m11.25 11.25.041-.02a.75.75 0 0 1 1.063.852l-.708 2.836a.75.75 0 0 0 1.063.853l.041-.021M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-9-3.75h.008v.008H12V8.25Z"
      />
    </svg>
  );
}
