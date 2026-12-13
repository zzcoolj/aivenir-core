"use client";
import { useState, type ChangeEvent } from "react";
import { useTranslations } from "next-intl";
import { Link } from "@/i18n/routing";
import KnowledgeGraphViewer from "@/components/linear/KnowledgeGraphViewer";
import { parseKnowledgeGraph } from "@aivenir/knowledge-graph";
import example from "@/data/kg-example.json";

export default function KnowledgeGraphPage() {
  const t = useTranslations("kgViewer");
  const [data, setData] = useState(() => parseKnowledgeGraph(example));
  const [revision, setRevision] = useState(0);
  const [filename, setFilename] = useState("");
  const [error, setError] = useState("");
  async function importFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.currentTarget.files?.[0]; event.currentTarget.value = "";
    if (!file) return;
    if (file.size > 2_000_000) { setError(t("tooLarge")); return; }
    try {
      const next = parseKnowledgeGraph(JSON.parse(await file.text()));
      setData(next); setFilename(file.name); setRevision(r => r + 1); setError("");
    } catch { setError(t("invalid")); }
  }
  return <main className="min-h-screen bg-slate-50 p-4 text-slate-900 md:p-8 dark:bg-slate-950 dark:text-slate-100">
    <div className="mx-auto max-w-[1500px] space-y-5">
      <Link href="/" className="text-sm text-blue-600">← {t("back")}</Link>
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div><h1 className="text-2xl font-semibold">{t("title")}</h1><p className="mt-2 text-sm text-slate-500">{filename || t("example")}</p><p className="mt-2 max-w-3xl text-sm">{filename ? t("importHelp") : t("exampleHelp")}</p></div>
        <div className="flex gap-2">
          <label className="cursor-pointer rounded-lg bg-blue-600 px-4 py-2 text-sm text-white">{t("import")}
            <input type="file" accept="application/json,.json" aria-label={t("import")} className="sr-only" onChange={importFile} />
          </label>
          <button className="rounded-lg border bg-white px-4 py-2 text-sm dark:border-slate-700 dark:bg-slate-900" onClick={() => { setData(parseKnowledgeGraph(example)); setFilename(""); setRevision(r => r + 1); setError(""); }}>{t("reset")}</button>
        </div>
      </header>
      {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      {data.question && <div className="rounded-lg border bg-white p-4 text-sm dark:border-slate-700 dark:bg-slate-900"><p className="font-medium">{data.question}</p>{data.scope && <p className="mt-2 text-slate-500">{data.scope}</p>}</div>}
      <KnowledgeGraphViewer key={revision} data={data} />
      <p className="text-xs text-slate-500">{t("localOnly")}</p>
    </div>
  </main>;
}
