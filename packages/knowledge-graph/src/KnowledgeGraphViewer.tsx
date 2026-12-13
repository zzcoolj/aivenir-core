"use client";
import { useState } from "react";
import type { KGTranslate } from "./types";
import { safeSourceURL, type KGData } from "./knowledge-graph";
import KnowledgeNetwork, { kgColors as colors, type KGSelection } from "./KnowledgeNetwork";

export default function KnowledgeGraphViewer({ data, translate: t }: { data: KGData; translate: KGTranslate }) {
  const [selection, setSelection] = useState<KGSelection>(null);
  const [tab, setTab] = useState<"graph" | "statements">("graph");
  const [showEvidence, setShowEvidence] = useState(false);
  const [search, setSearch] = useState("");
  const [expanded, setExpanded] = useState(false);
  const visible = data.nodes.filter(n => showEvidence || n.type !== "Evidence");
  const matches = visible.filter(n => search ? n.label.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()) : n.type === "Actor");
  const selected = selection?.kind === "node" ? data.nodes.find(n => n.id === selection.id) : data.edges.find(e => e.id === selection?.id);
  const selectedAssertions = data.statements.filter(a => selected?.assertions.includes(a.id));
  const sourceIds = [...new Set([...(selected?.sources ?? []), ...selectedAssertions.flatMap(a => a.sources)])];
  const nodeLabel = (id: string) => data.nodes.find(n => n.id === id)?.label ?? id;
  const standaloneStatements = data.statements.filter(s => !["capability", "constraint"].includes(s.kind));
  return <section className={`${expanded ? "fixed inset-3 z-50 overflow-auto shadow-2xl" : "overflow-hidden"} @container rounded-xl border border-slate-200 bg-white text-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100`} aria-label={t("title")} onKeyDown={event => {if(event.key === "Escape") setExpanded(false);}}>
    <div className="sticky top-0 z-10 flex flex-wrap items-center justify-between gap-3 bg-white dark:bg-slate-900 border-b border-slate-200 p-4 dark:border-slate-700">
      <div><h2 className="font-semibold">{t("title")}</h2><p className="mt-1 text-sm text-slate-600 dark:text-slate-300">{t("counts", {nodes:data.nodes.filter(n=>n.type!=="Evidence").length, edges:data.edges.filter(e=>e.type!=="supported_by").length, sources:data.sources.length})}</p></div>
      <button className="rounded border px-3 py-2 text-sm" onClick={()=>setExpanded(value=>!value)}>{t(expanded ? "collapseView" : "expandView")}</button>
      <div className="flex gap-2" role="tablist" aria-label={t("title")}>
        <button role="tab" aria-selected={tab === "graph"} onClick={() => setTab("graph")} className={`rounded px-3 py-2 text-sm ${tab === "graph" ? "bg-blue-100 text-blue-800" : "bg-slate-100 text-slate-700"}`}>{t("graph")}</button>
        <button role="tab" aria-selected={tab === "statements"} onClick={() => setTab("statements")} className={`rounded px-3 py-2 text-sm ${tab === "statements" ? "bg-blue-100 text-blue-800" : "bg-slate-100 text-slate-700"}`}>{t("statements")}</button>
      </div>
    </div>
    {tab === "graph" ? <div className="grid @4xl:grid-cols-[minmax(0,1fr)_300px]">
      <div className="min-w-0">
        <div className="flex flex-wrap gap-4 border-b border-slate-100 px-4 py-3 text-xs dark:border-slate-800">
          {(["Actor", "Capability", "Constraint", "Fact", "Evidence"] as const).map(k => <span key={k} className="inline-flex items-center gap-1.5 font-medium"><span aria-hidden="true" className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: colors[k] }} />{t(`entity.${k}`)}</span>)}
          <span className="text-slate-600 dark:text-slate-300">{t("interaction")}</span>
          <label className="flex items-center gap-2"><input type="checkbox" checked={showEvidence} onChange={event=>{setShowEvidence(event.target.checked);setSelection(null);}} />{t("showEvidence")}</label>
        </div>
        {visible.length ? <KnowledgeNetwork data={data} selection={selection} onSelect={setSelection} showEvidence={showEvidence} expanded={expanded} translate={t} /> : <p className="p-8 text-slate-600 dark:text-slate-300">{t("empty")}</p>}
        <div className="space-y-2 border-t p-3 dark:border-slate-700">
          <input aria-label={t("searchNodes")} placeholder={t("searchPlaceholder")} value={search} onChange={event=>setSearch(event.target.value)} className="w-full rounded border bg-transparent px-3 py-2 text-sm" />
          <div className="flex max-h-32 flex-wrap gap-2 overflow-auto">{matches.map(n => <button key={n.id} onClick={() => setSelection({ kind: "node", id: n.id })} className="max-w-56 truncate rounded border px-2 py-1 text-xs dark:border-slate-700" aria-label={`${t("inspect")} ${n.label}`}>{n.label}</button>)}</div>
        </div>
      </div>
      <aside className="max-h-[620px] overflow-y-auto border-t bg-slate-50 p-5 @4xl:border-l @4xl:border-t-0 dark:border-slate-700 dark:bg-slate-950" data-testid="kg-inspector">
        {!selected ? <><h3 className="font-semibold">{t("details")}</h3><p className="mt-3 text-sm text-slate-600 dark:text-slate-300">{t("select")}</p></> : <>
          <h3 className="break-words font-semibold">{"label" in selected ? selected.label : `${nodeLabel(selected.source)} → ${nodeLabel(selected.target)}`}</h3>
          <p className="mt-2 text-xs text-slate-600 dark:text-slate-300">{selected.id} · {"label" in selected ? t(`entity.${selected.type}`) : t(`relation.${selected.type}`)}</p>
          {"description" in selected && selected.description && <p className="mt-3 text-sm">{selected.description}</p>}
          {"label" in selected && !data.edges.some(e => e.source === selected.id || e.target === selected.id) && <p className="mt-3 rounded bg-slate-200/60 p-3 text-sm dark:bg-slate-800">{t("isolated")}</p>}
          {selectedAssertions.map(a => <div key={a.id} className="mt-4 space-y-2 border-t pt-3 dark:border-slate-800">
            <p className="text-xs font-semibold">{t(`kind.${a.kind}`)} · {a.id}</p><p className="text-sm">{a.text}</p>
            <p className="text-xs text-slate-600 dark:text-slate-300">{t("validDate")}: {a.validDate || t("unknown")}</p>
          </div>)}
          <h4 className="mt-5 text-sm font-semibold">{t("sources")}</h4>
          {sourceIds.length === 0 && <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">{t("noEvidence")}</p>}
          {sourceIds.map(id => { const source = data.sources.find(s => s.id === id); const url = safeSourceURL(source?.url);
            return <div key={id} className="mt-3 text-sm"><p className="font-medium">{id} · {source?.title || t("unknown")}</p>
              <p className="my-1 text-xs text-slate-600 dark:text-slate-300">{t("publishedDate")}: {source?.publishedDate || t("unknown")}</p>
              {url && <a href={url} target="_blank" rel="noopener noreferrer" className="text-blue-600 underline dark:text-blue-400">{t("openSource")}</a>}
              {source?.content && <details className="mt-2"><summary>{t("material")}</summary><p className="mt-2 whitespace-pre-wrap text-xs">{source.content}</p></details>}
            </div>;
          })}
        </>}
      </aside>
    </div> : <div className="space-y-3 p-5" role="tabpanel">
      <p className="text-sm text-slate-600 dark:text-slate-300">{t("separate")}</p>
      {!standaloneStatements.length && <p>{t("noStatements")}</p>}
      {standaloneStatements.map(a => <article key={a.id} className="rounded-lg border p-4 dark:border-slate-700">
        <p className="text-xs font-semibold text-slate-600 dark:text-slate-300">{t(`kind.${a.kind}`)} · {a.sources.join(", ")} · {a.id}</p>
        <p className="mt-2 text-sm">{a.text}</p><p className="mt-2 text-xs text-slate-600 dark:text-slate-300">{t("validDate")}: {a.validDate || t("unknown")}</p>
      </article>)}
    </div>}
  </section>;
}
