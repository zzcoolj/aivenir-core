/**
 :: Final projection panel
 :: Forecasting of possible long-term end scenarios based on complete information from current trees
 :: An analysis of the overall situation without tying to specific nodes
 */

"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import apiClient, { ForecastResponse, ForecastScenario } from "@/lib/api";
import { getProbabilityColor } from "@/lib/layout";

interface ForecastPanelProps {
  projectId: string;
  disabled?: boolean;
}

export default function ForecastPanel({
  projectId,
  disabled = false,
}: ForecastPanelProps) {
  const t = useTranslations();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [forecast, setForecast] = useState<ForecastResponse | null>(null);
  const [expandedScenario, setExpandedScenario] = useState<string | null>(null);

  const handleGenerateForecast = async () => {
    try {
      setLoading(true);
      setError(null);
      const result = await apiClient.generateForecast(projectId);
      setForecast(result);
    } catch (err: any) {
      setError(err.message || t("forecast.error"));
    } finally {
      setLoading(false);
    }
  };

  const toggleScenario = (scenarioId: string) => {
    setExpandedScenario(expandedScenario === scenarioId ? null : scenarioId);
  };

  return (
    <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700 p-4 space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span className="text-xl">🔮</span>
          <h3 className="font-semibold text-slate-900 dark:text-white">
            {t("forecast.title")}
          </h3>
        </div>
      </div>

      {/* Description */}
      <p className="text-sm text-slate-600 dark:text-slate-400">
        {t("forecast.description")}
      </p>

      {/* Generate Button */}
      <button
        onClick={handleGenerateForecast}
        disabled={loading || disabled}
        className="w-full px-4 py-2 bg-purple-600 text-white rounded-lg hover:bg-purple-700 disabled:bg-slate-400 disabled:cursor-not-allowed transition-colors font-medium text-sm"
      >
        {loading ? (
          <span className="flex items-center justify-center gap-2">
            <span className="animate-spin h-4 w-4 border-2 border-white border-t-transparent rounded-full"></span>
            {t("forecast.generating")}
          </span>
        ) : (
          <>🔮 {t("forecast.generate")}</>
        )}
      </button>

      {/* Error */}
      {error && (
        <div className="p-3 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg">
          <p className="text-sm text-red-600 dark:text-red-400">{error}</p>
        </div>
      )}

      {/* Results */}
      {forecast && (
        <div className="space-y-4 border-t border-slate-200 dark:border-slate-700 pt-4">
          {/* Methodology Note */}
          <div className="text-xs text-slate-500 dark:text-slate-400 italic">
            {forecast.methodology_note}
          </div>

          {/* Scenarios */}
          <div className="space-y-3">
            {forecast.scenarios
              .sort((a, b) => b.probability - a.probability)
              .map((scenario) => (
                <ScenarioCard
                  key={scenario.id}
                  scenario={scenario}
                  isExpanded={expandedScenario === scenario.id}
                  onToggle={() => toggleScenario(scenario.id)}
                />
              ))}
          </div>

          {/* Analysis Summary */}
          <div className="bg-slate-50 dark:bg-slate-900 rounded-lg p-4">
            <h4 className="text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              {t("forecast.analysisSummary")}
            </h4>
            <p className="text-sm text-slate-600 dark:text-slate-400 whitespace-pre-wrap">
              {forecast.analysis_summary}
            </p>
          </div>

          {/* Meta Info */}
          <div className="flex justify-between text-xs text-slate-400">
            <span>
              {t("forecast.generatedAt")}: {new Date(forecast.generated_at).toLocaleString()}
            </span>
            <span>
              Tokens: {forecast.tokens_used} | ${forecast.cost_usd.toFixed(4)}
            </span>
          </div>
        </div>
      )}
    </div>
  );
}

interface ScenarioCardProps {
  scenario: ForecastScenario;
  isExpanded: boolean;
  onToggle: () => void;
}

function ScenarioCard({ scenario, isExpanded, onToggle }: ScenarioCardProps) {
  const t = useTranslations();
  const probColor = getProbabilityColor(scenario.probability);

  return (
    <div
      className="bg-slate-50 dark:bg-slate-900 border-2 rounded-lg overflow-hidden transition-all"
      style={{ borderColor: probColor }}
    >
      {/* Header - always visible */}
      <button
        onClick={onToggle}
        className="w-full text-left p-3 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
      >
        <div className="flex items-start justify-between gap-2">
          <div className="flex-1">
            <div className="text-sm font-medium text-slate-900 dark:text-slate-100">
              {scenario.title}
            </div>
            <div className="text-xs text-slate-500 mt-1">
              {scenario.time_horizon}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span
              className="text-lg font-bold"
              style={{ color: probColor }}
            >
              {(scenario.probability * 100).toFixed(0)}%
            </span>
            <svg
              className={`w-4 h-4 text-slate-400 transition-transform ${isExpanded ? "rotate-180" : ""}`}
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
            </svg>
          </div>
        </div>

        {/* Probability bar */}
        <div className="mt-2 h-1.5 bg-slate-200 dark:bg-slate-700 rounded-full overflow-hidden">
          <div
            className="h-full rounded-full transition-all"
            style={{
              width: `${scenario.probability * 100}%`,
              backgroundColor: probColor,
            }}
          />
        </div>
      </button>

      {/* Expanded content */}
      {isExpanded && (
        <div className="px-3 pb-3 space-y-3 border-t border-slate-200 dark:border-slate-700">
          {/* Description */}
          <div className="pt-3">
            <p className="text-sm text-slate-600 dark:text-slate-400">
              {scenario.description}
            </p>
          </div>

          {/* Key Drivers */}
          {scenario.key_drivers.length > 0 && (
            <div>
              <h5 className="text-xs font-medium text-slate-500 uppercase mb-1">
                {t("forecast.keyDrivers")}
              </h5>
              <ul className="space-y-1">
                {scenario.key_drivers.map((driver, i) => (
                  <li key={i} className="text-sm text-slate-600 dark:text-slate-400 flex items-start gap-2">
                    <span className="text-blue-500">•</span>
                    {driver}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Early Signals */}
          {scenario.early_signals.length > 0 && (
            <div>
              <h5 className="text-xs font-medium text-slate-500 uppercase mb-1">
                {t("forecast.earlySignals")}
              </h5>
              <ul className="space-y-1">
                {scenario.early_signals.map((signal, i) => (
                  <li key={i} className="text-sm text-slate-600 dark:text-slate-400 flex items-start gap-2">
                    <span className="text-amber-500">⚡</span>
                    {signal}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Impact Assessment */}
          {scenario.impact_assessment && (
            <div>
              <h5 className="text-xs font-medium text-slate-500 uppercase mb-1">
                {t("forecast.impactAssessment")}
              </h5>
              <p className="text-sm text-slate-600 dark:text-slate-400">
                {scenario.impact_assessment}
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
