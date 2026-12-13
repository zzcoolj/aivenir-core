/**
 * AI Guided dialogue panel
 */

"use client";

import { useState, useRef, useEffect } from "react";
import { useTranslations } from "next-intl";
import { Link } from "@/i18n/routing";
import {
  AIGuideState,
  ConversationMessage,
  ExtractedProjectData,
} from "../types";
import apiClient from "@/lib/api";
import inputAPI from "../api";
import FullScreenLoader from "@/components/FullScreenLoader";

interface AIGuidePanelProps {
  state: AIGuideState;
  setState: React.Dispatch<React.SetStateAction<AIGuideState>>;
}

export default function AIGuidePanel({
  state,
  setState,
}: AIGuidePanelProps) {
  const t = useTranslations("endStateInput.aiGuide");
  const [inputValue, setInputValue] = useState("");
  const [modelReady, setModelReady] = useState(false);
  const [checkingModel, setCheckingModel] = useState(true);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Automatically scroll to the bottom
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [state.messages]);

  useEffect(() => {
    let active = true;

    void apiClient.getRuntimeSettings()
      .then((runtime) => {
        if (active) {
          setModelReady(
            runtime.connection.api_key_configured &&
            runtime.connection.generation_model_configured
          );
        }
      })
      .catch(() => {
        if (active) setModelReady(false);
      })
      .finally(() => {
        if (active) setCheckingModel(false);
      });

    return () => {
      active = false;
    };
  }, []);

  // Auto Focus Input Box
  useEffect(() => {
    if (!state.isLoading && modelReady) {
      inputRef.current?.focus();
    }
  }, [state.isLoading, modelReady]);

  const handleSendMessage = async () => {
    if (!inputValue.trim() || state.isLoading || !modelReady) return;

    const userMessage: ConversationMessage = {
      id: Date.now().toString(),
      role: "user",
      content: inputValue.trim(),
      timestamp: new Date(),
    };

    // Add user message and set loading status
    setState((prev) => ({
      ...prev,
      messages: [...prev.messages, userMessage],
      isLoading: true,
      error: null,
      phase: "chatting",
    }));

    setInputValue("");

    try {
        // Private information model: original logic
        const response = await inputAPI.chatWithAIGuide({
          message: userMessage.content,
          conversation_history: state.messages.map((m) => ({
            role: m.role,
            content: m.content,
          })),
        });

        const aiMessage: ConversationMessage = {
          id: (Date.now() + 1).toString(),
          role: "assistant",
          content: response.ai_message,
          timestamp: new Date(),
        };

        setState((prev) => ({
          ...prev,
          messages: [...prev.messages, aiMessage],
          completenessScore: response.completeness_score,
          missingInfo: response.missing_info,
          isLoading: false,
        }));

    } catch (error: unknown) {
      const errorMessage =
        error instanceof Error ? error.message : t("errors.chatError");
      setState((prev) => ({
        ...prev,
        isLoading: false,
        error: errorMessage,
      }));
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSendMessage();
    }
  };

  const handleGenerateNow = async () => {
    if (state.messages.length === 0) return;

    setState((prev) => ({ ...prev, phase: "extracting", isLoading: true }));

    try {
      const response = await inputAPI.extractProjectData({
        messages: state.messages.map(({ role, content }) => ({ role, content })),
        force_extract: true,
      });

      if (response.success) {
        const extractedData: ExtractedProjectData = {
          name: response.name,
          name_english: response.name_english,
          context: response.context,
          stakeholders: response.stakeholders.map((s) => ({
            name: s.name,
            leverage: s.leverage,
            leverageExplanation: s.leverage_explanation,
            resistance: s.resistance,
            resistanceExplanation: s.resistance_explanation,
            relationship: s.relationship,
            relationshipExplanation: s.relationship_explanation,
            hiddenAgenda: s.hidden_agenda,
          })),
          extractionConfidence: response.extraction_confidence,
          warnings: response.warnings,
        };

        setState((prev) => ({
          ...prev,
          phase: "preview",
          extractedData,
          isLoading: false,
        }));

        } else {
        setState((prev) => ({
          ...prev,
          phase: "chatting",
          isLoading: false,
          error: response.warnings?.[0] || t("errors.extractionFailed"),
        }));
      }
    } catch (error: unknown) {
      const errorMessage =
        error instanceof Error ? error.message : t("errors.extractionFailed");
      setState((prev) => ({
        ...prev,
        phase: "chatting",
        isLoading: false,
        error: errorMessage,
      }));
    }
  };

  return (
    <>
      {/* Fullscreen load mask */}
      <FullScreenLoader
        isVisible={state.isLoading && state.phase === "extracting"}
        currentStage="fullScreenLoader.extracting"
      />

      <div className="max-w-4xl mx-auto">
        <div className="bg-white dark:bg-slate-800 rounded-lg shadow-sm border border-slate-200 dark:border-slate-700">
          {/* Progress indicator */}
        <div className="border-b border-slate-200 dark:border-slate-700 p-4">
          <ProgressIndicator
            score={state.completenessScore}
          />
        </div>

        {!modelReady && (
          <div className="m-4 rounded-lg border border-amber-200 bg-amber-50 p-4 text-amber-900 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
            <h2 className="text-sm font-semibold">{t("modelSetup.title")}</h2>
            <p className="mt-1 text-sm leading-6">
              {checkingModel ? t("modelSetup.checking") : t("modelSetup.description")}
            </p>
            {!checkingModel && (
              <Link
                href="/settings"
                className="mt-3 inline-flex rounded-md bg-amber-800 px-3 py-2 text-sm font-medium text-white hover:bg-amber-900 dark:bg-amber-500 dark:text-slate-950 dark:hover:bg-amber-400"
              >
                {t("modelSetup.action")}
              </Link>
            )}
          </div>
        )}

        {/* Organisation */}
        <div className="h-[450px] overflow-y-auto p-4">
          {state.messages.length === 0 ? (
            <WelcomeMessage />
          ) : (
            <ChatMessages messages={state.messages} />
          )}

          {/* Load indicator */}
          {state.isLoading && state.phase === "chatting" && (
            <div className="flex items-center gap-2 text-slate-500 dark:text-slate-400 mt-4">
              <LoadingDots />
              <span className="text-sm">{t("chat.thinking")}</span>
            </div>
          )}

          {/* Extracting indicator */}
          {state.isLoading && state.phase === "extracting" && (
            <div className="flex items-center justify-center gap-2 text-blue-600 dark:text-blue-400 mt-4 p-4">
              <LoadingDots />
              <span className="text-sm">{t("extraction.generating")}</span>
            </div>
          )}

          {/* Error hint */}
          {state.error && (
            <div className="mt-4 p-3 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg">
              <p className="text-sm text-red-700 dark:text-red-300">
                {state.error}
              </p>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Input Area */}
        <div className="border-t border-slate-200 dark:border-slate-700 p-4">
          <div className="flex gap-2">
            <textarea
              ref={inputRef}
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              onKeyDown={handleKeyDown}
              disabled={state.isLoading || !modelReady}
              placeholder={t("chat.inputPlaceholder")}
              rows={2}
              className="flex-1 px-4 py-2 border border-slate-300 dark:border-slate-600 rounded-lg
                focus:ring-2 focus:ring-blue-500 focus:border-blue-500
                bg-white dark:bg-slate-900 text-slate-900 dark:text-white
                disabled:opacity-50 disabled:cursor-not-allowed resize-none"
            />
            <button
              onClick={handleSendMessage}
              disabled={state.isLoading || !modelReady || !inputValue.trim()}
              className="px-4 py-2 bg-blue-600 text-white rounded-lg
                hover:bg-blue-700 disabled:bg-slate-400 disabled:cursor-not-allowed
                transition-colors self-end"
            >
              {t("chat.sendButton")}
            </button>
          </div>

          {/* Generate buttons and tips */}
          {state.messages.length > 0 && (
            <div className="mt-3 flex items-center justify-between">
              <div className="flex-1">
                {state.completenessScore >= 0.7 ? (
                  <span className="text-sm text-green-600 dark:text-green-400">
                    {t("extraction.readyToGenerate")}
                  </span>
                ) : (
                  <span className="text-sm text-slate-500 dark:text-slate-400">
                    {t("extraction.canGenerateAnytime")}
                  </span>
                )}
              </div>
              <button
                onClick={handleGenerateNow}
                disabled={state.isLoading || !modelReady}
                className="px-4 py-2 bg-green-600 text-white rounded-lg
                  hover:bg-green-700 disabled:bg-slate-400 disabled:cursor-not-allowed
                  transition-colors font-medium"
              >
                {t("extraction.generateNow")}
              </button>
            </div>
          )}

          {/* Missing Info Hint */}
          {state.completenessScore < 0.7 && state.missingInfo.length > 0 && (
            <div className="mt-2 p-2 bg-amber-50 dark:bg-amber-900/20 rounded text-sm text-amber-700 dark:text-amber-400">
              {t("extraction.missingInfo")}: {state.missingInfo.join(", ")}
            </div>
          )}
        </div>
      </div>
      </div>
    </>
  );
}

// ============================================================================
// Subcomponent
// ============================================================================

function WelcomeMessage() {
  const t = useTranslations("endStateInput.aiGuide.welcome");


  return (
    <div className="flex flex-col items-center justify-center h-full text-center">
      <div className="w-16 h-16 mb-4 rounded-full bg-blue-100 dark:bg-blue-900/30 flex items-center justify-center">
        <SparklesIcon className="w-8 h-8 text-blue-600 dark:text-blue-400" />
      </div>
      <h3 className="text-lg font-semibold text-slate-900 dark:text-white mb-2">
        {t("title")}
      </h3>
      <p className="text-sm text-slate-600 dark:text-slate-400 max-w-md">
        {t("subtitle")}
      </p>
      <p className="text-xs text-slate-400 dark:text-slate-500 mt-4 max-w-lg italic">
        {t("placeholder")}
      </p>
    </div>
  );
}

function ChatMessages({ messages }: { messages: ConversationMessage[] }) {
  return (
    <div className="space-y-4">
      {messages.map((msg) => (
        <div
          key={msg.id}
          className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
        >
          <div
            className={`max-w-[80%] px-4 py-2 rounded-lg ${
              msg.role === "user"
                ? "bg-blue-600 text-white"
                : "bg-slate-100 dark:bg-slate-700 text-slate-900 dark:text-white"
            }`}
          >
            <p className="text-sm whitespace-pre-wrap">{msg.content}</p>
          </div>
        </div>
      ))}
    </div>
  );
}

function ProgressIndicator({
  score,
}: {
  score: number;
}) {
  const t = useTranslations("endStateInput.aiGuide.progress");
  const percentage = Math.round(score * 100);

  return (
    <div>
      <div className="flex items-center justify-between mb-2">
        <span className="text-sm font-medium text-slate-700 dark:text-slate-300">
          {t("title")}
        </span>
        <span className="text-sm text-slate-600 dark:text-slate-400">
          {percentage}%
        </span>
      </div>
      <div className="h-2 bg-slate-200 dark:bg-slate-600 rounded-full overflow-hidden">
        <div
          className={`h-full transition-all duration-300 ${
            score >= 0.7
              ? "bg-green-500"
              : score >= 0.4
                ? "bg-amber-500"
                : "bg-slate-400"
          }`}
          style={{ width: `${percentage}%` }}
        />
      </div>
      <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
        {score >= 0.7 ? t("complete") : t("incomplete")}
      </p>
    </div>
  );
}

function LoadingDots() {
  return (
    <div className="flex gap-1">
      <div className="w-2 h-2 bg-slate-400 rounded-full animate-bounce [animation-delay:-0.3s]" />
      <div className="w-2 h-2 bg-slate-400 rounded-full animate-bounce [animation-delay:-0.15s]" />
      <div className="w-2 h-2 bg-slate-400 rounded-full animate-bounce" />
    </div>
  );
}

function SparklesIcon({ className }: { className?: string }) {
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
        d="M9.813 15.904 9 18.75l-.813-2.846a4.5 4.5 0 0 0-3.09-3.09L2.25 12l2.846-.813a4.5 4.5 0 0 0 3.09-3.09L9 5.25l.813 2.846a4.5 4.5 0 0 0 3.09 3.09L15.75 12l-2.846.813a4.5 4.5 0 0 0-3.09 3.09ZM18.259 8.715 18 9.75l-.259-1.035a3.375 3.375 0 0 0-2.455-2.456L14.25 6l1.036-.259a3.375 3.375 0 0 0 2.455-2.456L18 2.25l.259 1.035a3.375 3.375 0 0 0 2.456 2.456L21.75 6l-1.035.259a3.375 3.375 0 0 0-2.456 2.456ZM16.894 20.567 16.5 21.75l-.394-1.183a2.25 2.25 0 0 0-1.423-1.423L13.5 18.75l1.183-.394a2.25 2.25 0 0 0 1.423-1.423l.394-1.183.394 1.183a2.25 2.25 0 0 0 1.423 1.423l1.183.394-1.183.394a2.25 2.25 0 0 0-1.423 1.423Z"
      />
    </svg>
  );
}
