/**
 :: Information source configuration panel
 :: Allow users to configure which information sources are enabled
 */

"use client";

import { useState, useCallback } from "react";
import { useTranslations } from "next-intl";
import { SourceProvider, SourceConfig } from "@/lib/api";

interface SourceConfigPanelProps {
  config: SourceConfig;
  onConfigChange: (config: SourceConfig) => void;
  isOpen: boolean;
  onClose: () => void;
}

interface ProviderInfo {
  id: SourceProvider;
  name: string;
  description: string;
  icon: string;
  requiresApiKey: boolean;
  category: "search_engine" | "news_api" | "official";
}

const PROVIDERS: ProviderInfo[] = [
  {
    id: "tavily",
    name: "Tavily",
    description: "Default web-based evidence retrieval service, return to structured source",
    icon: "🔎",
    requiresApiKey: true,
    category: "search_engine",
  },
  {
    id: "exa",
    name: "Exa",
    description: "Optional Web Evidence Retrieving Service",
    icon: "✦",
    requiresApiKey: true,
    category: "search_engine",
  },
];

const CATEGORY_LABELS: Record<string, { label: string; description: string }> = {
  search_engine: {
    label: "Search Engine",
    description: "Access to relevant web pages and articles through the search engine",
  },
  news_api: {
    label: "News API",
    description: "Access to structured information data from professional news sources",
  },
  official: {
    label: "Official sources",
    description: "Official information such as company announcements, government documents, etc.",
  },
};

export default function SourceConfigPanel({
  config,
  onConfigChange,
  isOpen,
  onClose,
}: SourceConfigPanelProps) {
  const t = useTranslations();
  const [localConfig, setLocalConfig] = useState<SourceConfig>(config);

  const handleProviderToggle = useCallback((providerId: SourceProvider) => {
    setLocalConfig((prev) => {
      const isEnabled = prev.enabledProviders.includes(providerId);
      const newProviders = isEnabled
        ? prev.enabledProviders.filter((p) => p !== providerId)
        : [...prev.enabledProviders, providerId];

      return {
        ...prev,
        enabledProviders: newProviders,
      };
    });
  }, []);

  const handleLanguageChange = useCallback((language: "zh" | "en") => {
    setLocalConfig((prev) => ({
      ...prev,
      searchLanguage: language,
    }));
  }, []);

  const handleSave = useCallback(() => {
    onConfigChange(localConfig);
    onClose();
  }, [localConfig, onConfigChange, onClose]);

  if (!isOpen) return null;

  // Providers by category
  const groupedProviders = PROVIDERS.reduce(
    (acc, provider) => {
      if (!acc[provider.category]) {
        acc[provider.category] = [];
      }
      acc[provider.category].push(provider);
      return acc;
    },
    {} as Record<string, ProviderInfo[]>
  );

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50">
      <div className="bg-white dark:bg-slate-800 rounded-xl shadow-2xl max-w-lg w-full mx-4 max-h-[80vh] overflow-hidden flex flex-col">
        {/* Head */}
        <div className="flex items-center justify-between p-4 border-b border-slate-200 dark:border-slate-700">
          <h2 className="text-lg font-semibold text-slate-900 dark:text-white">
            Information source configuration
          </h2>
          <button
            onClick={onClose}
            className="p-1 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors"
          >
            <svg className="w-5 h-5 text-slate-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto p-4 space-y-6">
          {/* Search for Language */}
          <div>
            <h3 className="text-sm font-medium text-slate-700 dark:text-slate-300 mb-2">
              Search for Language
            </h3>
            <div className="flex gap-2">
              <button
                onClick={() => handleLanguageChange("zh")}
                className={`px-3 py-1.5 text-sm rounded-lg border transition-colors ${
                  localConfig.searchLanguage === "zh"
                    ? "bg-blue-50 border-blue-500 text-blue-700 dark:bg-blue-900/30 dark:border-blue-400 dark:text-blue-300"
                    : "border-slate-200 text-slate-600 hover:bg-slate-50 dark:border-slate-600 dark:text-slate-400 dark:hover:bg-slate-700"
                }`}
              >
                Chinese
              </button>
              <button
                onClick={() => handleLanguageChange("en")}
                className={`px-3 py-1.5 text-sm rounded-lg border transition-colors ${
                  localConfig.searchLanguage === "en"
                    ? "bg-blue-50 border-blue-500 text-blue-700 dark:bg-blue-900/30 dark:border-blue-400 dark:text-blue-300"
                    : "border-slate-200 text-slate-600 hover:bg-slate-50 dark:border-slate-600 dark:text-slate-400 dark:hover:bg-slate-700"
                }`}
              >
                English
              </button>
            </div>
          </div>

          {/* Cannot initialise Evolution's mail component. */}
          {Object.entries(groupedProviders).map(([category, providers]) => (
            <div key={category}>
              <div className="mb-3">
                <h3 className="text-sm font-medium text-slate-700 dark:text-slate-300">
                  {CATEGORY_LABELS[category]?.label || category}
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                  {CATEGORY_LABELS[category]?.description}
                </p>
              </div>

              <div className="space-y-2">
                {providers.map((provider) => {
                  const isEnabled = localConfig.enabledProviders.includes(provider.id);
                  return (
                    <div
                      key={provider.id}
                      className={`p-3 rounded-lg border transition-colors cursor-pointer ${
                        isEnabled
                          ? "bg-blue-50 border-blue-200 dark:bg-blue-900/20 dark:border-blue-800"
                          : "bg-white border-slate-200 hover:bg-slate-50 dark:bg-slate-800 dark:border-slate-600 dark:hover:bg-slate-700"
                      }`}
                      onClick={() => handleProviderToggle(provider.id)}
                    >
                      <div className="flex items-start gap-3">
                        <span className="text-xl flex-shrink-0">{provider.icon}</span>
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="font-medium text-slate-900 dark:text-white">
                              {provider.name}
                            </span>
                            {provider.requiresApiKey && (
                              <span className="text-[10px] px-1.5 py-0.5 bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-400 rounded">
                                Requires API Key
                              </span>
                            )}
                          </div>
                          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                            {provider.description}
                          </p>
                        </div>
                        <div
                          className={`w-5 h-5 rounded-full border-2 flex items-center justify-center flex-shrink-0 ${
                            isEnabled
                              ? "bg-blue-500 border-blue-500"
                              : "border-slate-300 dark:border-slate-500"
                          }`}
                        >
                          {isEnabled && (
                            <svg className="w-3 h-3 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={3} d="M5 13l4 4L19 7" />
                            </svg>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ))}

          {/* Hint Information */}
          <div className="p-3 bg-slate-50 dark:bg-slate-700/50 rounded-lg">
            <p className="text-xs text-slate-500 dark:text-slate-400">
              <span className="font-medium">Hint:</span>
              Google Search uses Gemini API, which is built-in support. Other information sources require configuring the API Key separately.
            </p>
          </div>
        </div>

        {/* Bottom Operation */}
        <div className="flex justify-end gap-2 p-4 border-t border-slate-200 dark:border-slate-700">
          <button
            onClick={onClose}
            className="px-4 py-2 text-sm text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-700 rounded-lg transition-colors"
          >
            Cancel
          </button>
          <button
            onClick={handleSave}
            className="px-4 py-2 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition-colors"
          >
            Save
          </button>
        </div>
      </div>
    </div>
  );
}
