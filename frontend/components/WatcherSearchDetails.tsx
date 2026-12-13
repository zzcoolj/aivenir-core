"use client";

import { useRef } from "react";
import { useTranslations } from "next-intl";
import type { WatcherRun, WatcherSearchSource } from "@/lib/api";

function sourceURL(value?: string | null) {
  try { const url = new URL(value || ""); return ["http:", "https:"].includes(url.protocol) ? url.href : null; }
  catch { return null; }
}

export default function WatcherSearchDetails({ run }: { run: WatcherRun }) {
  const t = useTranslations("watcher.searchDetails");
  const dialog = useRef<HTMLDialogElement>(null);
  const searches = (run.run_data?.events ?? []).filter(event => event.node_id === "S" && typeof event.input?.query === "string");
  function source(row: WatcherSearchSource, index: number) {
    const url = sourceURL(row.url);
    return <li key={index} className="min-w-0 space-y-1 break-words rounded border border-slate-200 p-2 dark:border-slate-700">
      <p>{url ? <a href={url} target="_blank" rel="noopener noreferrer" className="text-blue-700 underline dark:text-blue-300">{row.title || row.label || row.url}</a> : row.title || row.label || t("notRecorded")}</p>
      {row.id && <p className="text-xs text-slate-500">{row.id}</p>}
      <p className="text-xs text-slate-500">{t("published")}: {row.published_date || t("notRecorded")}</p>
      {row.url && <p className="break-all text-xs text-slate-500">{row.url}</p>}
      {row.snippet && <details className="text-xs"><summary className="cursor-pointer">{t("snippet")}</summary><p className="mt-1 whitespace-pre-wrap">{row.snippet}</p></details>}
    </li>;
  }
  return <div className="mt-2 text-sm" data-testid="watcher-search-details">
    <button type="button" onClick={() => dialog.current?.showModal()} className="text-left font-medium text-blue-700 underline dark:text-blue-300">{t("title")}</button>
    <dialog ref={dialog} aria-label={t("title")} className="m-auto max-h-[90dvh] w-[calc(100%_-_1.5rem)] max-w-4xl overflow-y-auto rounded-xl border border-slate-200 bg-white p-5 text-slate-900 shadow-2xl backdrop:bg-slate-950/50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100">
    <header className="sticky -top-5 z-10 mb-3 flex items-start justify-between gap-3 bg-white py-3 dark:bg-slate-900">
      <div><h4 className="text-lg font-semibold">{t("title")}</h4><p className="mt-1 break-all text-xs text-slate-500">{run.started_at} · {run.id}</p></div>
      <button type="button" onClick={() => dialog.current?.close()} className="rounded border px-3 py-2">{t("close")}</button>
    </header>
    <p className="my-2 text-xs text-slate-500">{t("readOnly")}</p>
    {!searches.length && <p className="text-slate-500">{t(run.status === "running" || run.status === "pending" ? "notReady" : "notRecordedHint")}</p>}
    <div className="space-y-3">{searches.map(event => {
      const input = event.input!;
      const recorded = event.output?.searches?.[0];
      const results = recorded?.search_results;
      const selected = event.output?.selected;
      return <article key={event.id} className="space-y-2 rounded-lg border border-slate-200 p-3 dark:border-slate-700" data-testid="watcher-search-record">
        <h5 className="font-medium">{t("query")}</h5>
        <p className="whitespace-pre-wrap break-words rounded bg-white p-2 font-mono text-sm dark:bg-slate-800">{input.query}</p>
        <dl className="space-y-1 text-xs">
          <div><dt className="inline font-medium">{t("candidate")}: </dt><dd className="inline break-all">{input.candidate_id || t("notRecorded")}</dd></div>
          <div><dt className="inline font-medium">{t("window")}: </dt><dd className="inline">{input.search_window ? `${input.search_window.start} → ${input.search_window.end}` : t("notRecorded")}</dd></div>
          <div><dt className="inline font-medium">{t("limit")}: </dt><dd className="inline">{input.max_results ?? t("notRecorded")}</dd></div>
        </dl>
        {event.output?.error && <p role="note" className="break-words text-red-700 dark:text-red-300">{event.output.error}</p>}
        <details><summary className="cursor-pointer">{t("results")} · {results ? results.length : t("notRecorded")}</summary>
          {results && !results.length && <p className="mt-2">{t("noResults")}</p>}
          <ol className="mt-2 space-y-2">{results?.map(source)}</ol>
        </details>
        <details><summary className="cursor-pointer">{t("selected")} · {selected ? selected.length : t("notRecorded")}</summary>
          <p className="mt-2 text-xs text-slate-500">{t("selectedHint")}</p>
          {selected && !selected.length && <p className="mt-2">{t("noSelected")}</p>}
          <ol className="mt-2 space-y-2">{selected?.map(source)}</ol>
        </details>
      </article>;
    })}</div>
    </dialog>
  </div>;
}
