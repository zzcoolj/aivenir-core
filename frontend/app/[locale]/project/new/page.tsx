"use client";
import { useState } from "react";
import { useRouter } from "@/i18n/routing";
import { useTranslations } from "next-intl";
import ModeSelectionStep from "./components/ModeSelectionStep";
import EndStateInput from "./end-state/Flow";
import LinearInput from "./linear/Flow";
export default function NewProjectPage() {
  const router = useRouter();
  const t = useTranslations();
  const [selectedMode, setSelectedMode] = useState<"end_state_first" | "linear" | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  if (confirmed && selectedMode === "end_state_first") return <EndStateInput />;
  if (confirmed && selectedMode === "linear") return <LinearInput />;
  return <div className="min-h-screen bg-slate-50 dark:bg-slate-900">
    <header className="border-b border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800">
      <div className="container mx-auto px-6 py-4">
        <button onClick={() => router.push("/")} className="text-sm text-slate-600 dark:text-slate-400 mb-2">&larr; {t("common.backToList")}</button>
        <h1 className="text-2xl font-bold text-slate-900 dark:text-white">{t("newProject.title")}</h1>
        <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">{t("newProject.subtitle")}</p>
      </div>
    </header>
    <main className="container mx-auto px-6 py-8">
      <ModeSelectionStep selectedMode={selectedMode} onSelectMode={setSelectedMode}
        onConfirm={() => { if (selectedMode) setConfirmed(true); }} />
    </main>
  </div>;
}
