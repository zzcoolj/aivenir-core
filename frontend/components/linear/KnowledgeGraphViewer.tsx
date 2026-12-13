"use client";
import { useMemo, useState } from "react";
import { useTranslations } from "next-intl";
import { KnowledgeGraphViewer as SharedViewer, parseKnowledgeGraph, type KGData } from "@aivenir/knowledge-graph";

export default function KnowledgeGraphViewer({data}: {data: KGData}) {
  const t = useTranslations("kgViewer");
  return <SharedViewer data={data} translate={t} />;
}

export function InitializationKnowledgeGraph({ value, collapsible = false }: { value: unknown; collapsible?: boolean }) {
  const t = useTranslations("kgViewer"); const [open, setOpen] = useState(!collapsible);
  const parsed = useMemo(() => { try { return { data: parseKnowledgeGraph(value), error: false }; } catch { return { data: null, error: true }; } }, [value]);
  if (parsed.error) return <p role="alert" className="text-sm text-red-600">{t("invalid")}</p>;
  return <div className="my-4">
    {collapsible && <button onClick={() => setOpen(!open)} aria-expanded={open} className="mb-3 rounded border bg-white px-4 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-800 dark:text-white">{t("title")} · {parsed.data?.nodes.length ?? 0} {t("nodeUnit")}</button>}
    {open && parsed.data && <KnowledgeGraphViewer data={parsed.data} />}
  </div>;
}
