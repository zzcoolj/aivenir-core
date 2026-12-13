/**
 :: Create new project pages
 * Use the AI guidance process uniformly; after extraction, you can edit and confirm.
 */

"use client";

import { useState } from "react";
import { useRouter } from "@/i18n/routing";
import { useTranslations } from "next-intl";
import inputAPI from "./api";

import ManualForm from "./components/ManualForm";
import AIGuidePanel from "./components/AIGuidePanel";
import ExtractedPreview from "./components/ExtractedPreview";

import {
  AIGuideState,
  ProjectFormData,
  createInitialAIGuideState,
  createInitialFormData,
  extractedToFormStakeholder,
} from "./types";

export default function InputFlow() {
  const router = useRouter();
  const t = useTranslations();

  const selectedMode = "end_state_first" as const;

  // Does the form appear (enter the form editing after extracting AI)?
  const [showForm, setShowForm] = useState(false);

  // AI Guidance status
  const [aiState, setAIState] = useState<AIGuideState>(() => ({ ...createInitialAIGuideState(), phase: "chatting" }));

  // Form status (AI extracted and filled in)
  const [formData, setFormData] = useState<ProjectFormData>(createInitialFormData());

  // Submit Status
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Accepts the data extracted from AI and fills it into the form.
  const handleAcceptExtraction = () => {
    if (!aiState.extractedData || !selectedMode) return;

    const data = aiState.extractedData;

    setFormData({
      name: data.name,
      context: data.context,
      reasoning_mode: selectedMode, // Use the first-step selection mode
      stakeholders: data.stakeholders.map(extractedToFormStakeholder),
    });

    // Show forms for editing and submission by users
    setShowForm(true);

    // Reset AI status to idle.
    setAIState((prev) => ({
      ...prev,
      phase: "idle",
    }));
  };

  // Restart AI conversation
  const handleRestartAIGuide = () => {
    setAIState((prev) => ({
      ...prev,
      phase: "chatting",
      extractedData: null,
    }));
  };

  // Submission of forms
  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    // Authentication
    if (!formData.name.trim()) {
      setError(t("endStateInput.newProject.errorNameRequired"));
      return;
    }

    if (!formData.context.trim()) {
      setError(t("endStateInput.newProject.errorContextRequired"));
      return;
    }

    const validStakeholders = formData.stakeholders.filter((s) => s.name.trim());
    if (validStakeholders.length === 0) {
      setError(t("endStateInput.newProject.errorStakeholderRequired"));
      return;
    }

    try {
      setSubmitting(true);

      const project = await inputAPI.createProject({
        name: formData.name,
        context: formData.context,
        reasoning_mode: formData.reasoning_mode,
        stakeholders: validStakeholders.map((s) => ({
          name: s.name,
          leverage: s.leverage,
          resistance: s.resistance,
          relationship: s.relationship,
          hidden_agenda: s.hidden_agenda,
        })),

      });

      // Go to Project Details Page
      router.push(`/project/${project.id}`);
    } catch (err: unknown) {
      const errorMessage =
        err instanceof Error ? err.message : t("endStateInput.newProject.errorCreateFailed");
      setError(errorMessage);
      console.error("Failed to create project:", err);
    } finally {
      setSubmitting(false);
    }
  };

  // Uncreate
  const handleCancel = () => {
    router.push("/");
  };

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-slate-900">
      {/* Header */}
      <header className="border-b border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800">
        <div className="container mx-auto px-6 py-4">
          <button
            onClick={() => router.push("/")}
            className="text-sm text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white mb-2"
          >
            &larr; {t("common.backToList")}
          </button>
          <h1 className="text-2xl font-bold text-slate-900 dark:text-white">
            {t("endStateInput.newProject.title")}
          </h1>
          <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">
            {t("endStateInput.newProject.subtitle")}
          </p>
        </div>
      </header>

      {/* Main Content */}
      <main className="container mx-auto px-6 py-8">
        {showForm ? (
          // Step 4: Edit confirmation form (highest priority, ensuring receipt of withdrawal and display of form)
          <ManualForm
            formData={formData}
            setFormData={setFormData}
            onSubmit={handleSubmit}
            submitting={submitting}
            error={error}
            onCancel={handleCancel}
          />
        ) : aiState.phase === "preview" && aiState.extractedData ? (
          // Step 3: Preview AI extraction results
          <ExtractedPreview
            data={aiState.extractedData}
            onAccept={handleAcceptExtraction}
            onRestart={handleRestartAIGuide}
          />
        ) : (
          // Step 2: AI Dialogue Guidance
          <AIGuidePanel
            state={aiState}
            setState={setAIState}
          />
        )}
      </main>
    </div>
  );
}
