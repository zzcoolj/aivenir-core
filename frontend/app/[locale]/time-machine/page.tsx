"use client";

import { useEffect, useMemo, useState } from "react";
import { useTranslations } from "next-intl";
import { useRouter } from "@/i18n/routing";
import apiClient, {
  TimeMachineRunInfo,
  TimeMachineStartRequest,
} from "@/lib/api";

function toDateInputValue(date: Date): string {
  return date.toISOString().slice(0, 10);
}

export default function TimeMachinePage() {
  const t = useTranslations();
  const router = useRouter();
  const today = useMemo(() => toDateInputValue(new Date()), []);
  const defaultStart = useMemo(() => {
    const date = new Date();
    date.setMonth(date.getMonth() - 3);
    return toDateInputValue(date);
  }, []);
  const [form, setForm] = useState<TimeMachineStartRequest>({
    topic: "",
    context: "",
    start_date: defaultStart,
    end_date: today,
    step_interval_days: 7,
    max_branches_per_step: 3,
    confidence_threshold: 0.5,
    search_language: "zh",
  });
  const [run, setRun] = useState<TimeMachineRunInfo | null>(null);
  const [projectId, setProjectId] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isTerminal = run?.status === "completed" || run?.status === "failed" || run?.status === "cancelled";
  const isRunning = run && !isTerminal;
  const runId = run?.run_id;

  useEffect(() => {
    if (!runId || isTerminal) return;

    let cancelled = false;
    const poll = async () => {
      try {
        const latest = await apiClient.getTimeMachineProgress(runId);
        if (!cancelled) setRun(latest);
      } catch (err: unknown) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : t("timeMachine.progressLoadFailed"));
        }
      }
    };

    const timer = window.setInterval(poll, 2000);
    void poll();
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [isTerminal, runId, t]);

  const update = <K extends keyof TimeMachineStartRequest>(key: K, value: TimeMachineStartRequest[K]) => {
    setForm((current) => ({ ...current, [key]: value }));
  };

  const start = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);

    if (!form.topic.trim()) {
      setError(t("timeMachine.topicRequired"));
      return;
    }
    if (!form.end_date || form.start_date >= form.end_date) {
      setError(t("timeMachine.dateRangeInvalid"));
      return;
    }

    try {
      setSubmitting(true);
      const result = await apiClient.startTimeMachine({
        ...form,
        topic: form.topic.trim(),
        context: form.context?.trim() || "",
      });
      setProjectId(result.project_id);
      setRun({
        run_id: result.run_id,
        project_id: result.project_id,
        status: "pending",
        total_steps: result.total_steps,
        completed_steps: 0,
        total_marks: 0,
        total_no_match: 0,
      });
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t("timeMachine.startFailed"));
    } finally {
      setSubmitting(false);
    }
  };

  const cancel = async () => {
    if (!run) return;
    try {
      setCancelling(true);
      setError(null);
      await apiClient.cancelTimeMachineRun(run.run_id);
      setRun((current) => current ? { ...current, status: "cancelled" } : current);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t("timeMachine.cancelFailed"));
    } finally {
      setCancelling(false);
    }
  };

  if (run) {
    return (
      <div className="min-h-screen bg-slate-50 dark:bg-slate-900">
        <main className="container mx-auto max-w-2xl px-6 py-12">
          <button onClick={() => router.push("/")} className="text-sm text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white">
            ← {t("common.backToList")}
          </button>
          <section className="mt-6 rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-700 dark:bg-slate-800">
            <p className="text-sm font-medium text-indigo-600 dark:text-indigo-400">{t("timeMachine.title")}</p>
            <h1 className="mt-1 text-2xl font-bold text-slate-900 dark:text-white">{t("timeMachine.runTitle")}</h1>
            <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">
              {isRunning ? t("timeMachine.runInProgress") : t(`timeMachine.status.${run.status}`)}
            </p>

            <div className="mt-6">
              <div className="mb-2 flex justify-between text-sm text-slate-600 dark:text-slate-400">
                <span>{t("timeMachine.progress")}</span>
                <span>{run.completed_steps} / {run.total_steps}</span>
              </div>
              <div className="h-2 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-700">
                <div
                  className="h-full bg-indigo-600 transition-all"
                  style={{ width: `${run.total_steps ? Math.min(100, (run.completed_steps / run.total_steps) * 100) : 0}%` }}
                />
              </div>
            </div>

            {(error || run.error_message) && (
              <div className="mt-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700 dark:border-red-900 dark:bg-red-950/30 dark:text-red-300">
                {run.error_message || error}
              </div>
            )}

            <div className="mt-6 flex flex-wrap gap-3">
              {isRunning && (
                <button onClick={cancel} disabled={cancelling} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50 dark:border-slate-600 dark:text-slate-200 dark:hover:bg-slate-700">
                  {cancelling ? t("timeMachine.cancelling") : t("timeMachine.cancelRun")}
                </button>
              )}
              {isTerminal && projectId && (
                <button onClick={() => router.push(`/project/${projectId}`)} className="button button--primary">
                  {t("timeMachine.openProject")}
                </button>
              )}
              {isTerminal && (
                <button onClick={() => setRun(null)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-600 dark:text-slate-200 dark:hover:bg-slate-700">
                  {t("timeMachine.startAnother")}
                </button>
              )}
            </div>
          </section>
        </main>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-slate-900">
      <main className="container mx-auto max-w-2xl px-6 py-12">
        <button onClick={() => router.push("/")} className="text-sm text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white">
          ← {t("common.backToList")}
        </button>
        <section className="mt-6 rounded-xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-700 dark:bg-slate-800">
          <p className="text-sm font-medium text-indigo-600 dark:text-indigo-400">{t("timeMachine.title")}</p>
          <h1 className="mt-1 text-2xl font-bold text-slate-900 dark:text-white">{t("timeMachine.createTitle")}</h1>
          <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">{t("timeMachine.createDescription")}</p>

          <form onSubmit={start} className="mt-6 space-y-5">
            <label className="block">
              <span className="text-sm font-medium text-slate-700 dark:text-slate-200">{t("timeMachine.topic")}</span>
              <input value={form.topic} onChange={(event) => update("topic", event.target.value)} maxLength={500} placeholder={t("timeMachine.topicPlaceholder")} className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900 outline-none focus:border-indigo-500 dark:border-slate-600 dark:bg-slate-900 dark:text-white" />
              <span className="mt-1 block text-xs text-slate-500 dark:text-slate-400">{t("timeMachine.topicHelp")}</span>
            </label>
            <label className="block">
              <span className="text-sm font-medium text-slate-700 dark:text-slate-200">{t("timeMachine.context")}</span>
              <textarea value={form.context || ""} onChange={(event) => update("context", event.target.value)} rows={4} maxLength={4000} placeholder={t("timeMachine.contextPlaceholder")} className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900 outline-none focus:border-indigo-500 dark:border-slate-600 dark:bg-slate-900 dark:text-white" />
              <span className="mt-1 block text-xs text-slate-500 dark:text-slate-400">{t("timeMachine.contextHelp")}</span>
            </label>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <label className="block">
                <span className="text-sm font-medium text-slate-700 dark:text-slate-200">{t("timeMachine.startDate")}</span>
                <input type="date" value={form.start_date} max={today} onChange={(event) => update("start_date", event.target.value)} className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900 dark:border-slate-600 dark:bg-slate-900 dark:text-white" />
              </label>
              <label className="block">
                <span className="text-sm font-medium text-slate-700 dark:text-slate-200">{t("timeMachine.endDate")}</span>
                <input type="date" value={form.end_date} min={form.start_date} max={today} onChange={(event) => update("end_date", event.target.value)} className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900 dark:border-slate-600 dark:bg-slate-900 dark:text-white" />
              </label>
            </div>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <label className="block">
                <span className="text-sm font-medium text-slate-700 dark:text-slate-200">{t("timeMachine.intervalDays")}</span>
                <input type="number" min={1} max={30} value={form.step_interval_days} onChange={(event) => update("step_interval_days", Number(event.target.value))} className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900 dark:border-slate-600 dark:bg-slate-900 dark:text-white" />
              </label>
              <label className="block">
                <span className="text-sm font-medium text-slate-700 dark:text-slate-200">{t("timeMachine.maxBranches")}</span>
                <input type="number" min={1} max={5} value={form.max_branches_per_step} onChange={(event) => update("max_branches_per_step", Number(event.target.value))} className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900 dark:border-slate-600 dark:bg-slate-900 dark:text-white" />
              </label>
              <label className="block">
                <span className="text-sm font-medium text-slate-700 dark:text-slate-200">{t("timeMachine.language")}</span>
                <select value={form.search_language} onChange={(event) => update("search_language", event.target.value as "zh" | "en")} className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900 dark:border-slate-600 dark:bg-slate-900 dark:text-white">
                  <option value="zh">Chinese</option>
                  <option value="en">English</option>
                </select>
              </label>
            </div>
            <label className="block">
              <span className="text-sm font-medium text-slate-700 dark:text-slate-200">{t("timeMachine.confidenceThreshold")}</span>
              <select value={form.confidence_threshold} onChange={(event) => update("confidence_threshold", Number(event.target.value))} className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900 dark:border-slate-600 dark:bg-slate-900 dark:text-white">
                <option value={0.4}>40%</option>
                <option value={0.5}>50%</option>
                <option value={0.6}>60%</option>
                <option value={0.7}>70%</option>
              </select>
            </label>
            {error && <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700 dark:border-red-900 dark:bg-red-950/30 dark:text-red-300">{error}</div>}
            <p className="text-xs text-slate-500 dark:text-slate-400">{t("timeMachine.costNotice")}</p>
            <button type="submit" disabled={submitting} className="button button--primary disabled:opacity-50">
              {submitting ? t("timeMachine.starting") : t("timeMachine.start")}
            </button>
          </form>
        </section>
      </main>
    </div>
  );
}
