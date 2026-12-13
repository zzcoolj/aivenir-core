"use client";
import { InitializationKnowledgeGraph } from "@/components/linear/KnowledgeGraphViewer";
import { useState } from "react";
import { useTranslations } from "next-intl";
import { useRouter } from "@/i18n/routing";
import api, { errorMessage } from "./api";
import type { Brief, Draft, Initialization, SourceReview } from "./types";

export default function InputFlow() {
  const t = useTranslations("linearInput");
  const router = useRouter();
  const [brief, setBrief] = useState<Brief>(() => {
    const today = new Date();
    const as_of = `${today.getFullYear()}-${String(today.getMonth()+1).padStart(2,"0")}-${String(today.getDate()).padStart(2,"0")}`;
    return { question:"", scope:{include:"", exclude:""}, as_of, horizon:"", step_scale:"weekly" };
  });
  const [background, setBackground] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState<"initialize" | "save" | null>(null);
  const [error, setError] = useState("");
  const field = "w-full rounded border border-slate-300 bg-white p-2 text-slate-900 dark:border-slate-600 dark:bg-slate-900 dark:text-white";
  const button = "rounded bg-blue-600 px-4 py-2 text-white disabled:opacity-50";
  function updateInitialization(update: (value: Initialization) => Initialization) {
    setDraft(previous => previous ? { ...previous, initialization: update(previous.initialization) } : null);
  }
  function reviewLabel(review: SourceReview, id: string) {
    const nodes = review.extraction?.nodes || [];
    const node = nodes.find(n => n.id === id);
    if (node) return node.label;
    const edge = id.startsWith("edge:") ? review.extraction?.edges[Number(id.slice(5))] : undefined;
    return edge ? `${nodes.find(n=>n.id===edge.source)?.label || edge.source} → ${t(`relation.${edge.type}`)} → ${nodes.find(n=>n.id===edge.target)?.label || edge.target}` : id;
  }
  async function initialize() {
    if (busy) return;
    if (brief.horizon <= brief.as_of) { setError(t("dateError")); return; }
    setBusy("initialize"); setError(""); setDraft(null);
    try { setDraft(await api.initialize(brief, background)); }
    catch (e) { setError(errorMessage(e)); } finally { setBusy(null); }
  }
  async function save() {
    if (!draft || busy) return;
    setBusy("save"); setError("");
    try { const result = await api.save(draft); router.push(`/project/${result.id}`); }
    catch (e) { setError(errorMessage(e)); } finally { setBusy(null); }
  }
  return <main className="mx-auto max-w-4xl space-y-6 p-6 text-slate-900 dark:text-slate-100">
    <button onClick={() => router.push("/")}>{t("back")}</button>
    <h1 className="text-2xl font-semibold">{t("title")}</h1>
    <p>{t("description")}</p>
    {error && <p role="alert" className="rounded bg-red-50 p-3 text-red-700">{error}</p>}
    {busy && <p role="status">{t(`loading.${busy}`)}</p>}
    {!draft ? <form className="space-y-4 rounded border p-4" onSubmit={event => { event.preventDefault(); void initialize(); }}>
      <h2 className="text-lg font-semibold">{t("taskForm")}</h2>
      <label className="block">{t("brief.question")}
        <textarea className={field} required rows={2} placeholder={t("questionPlaceholder")} value={brief.question}
          onChange={e => setBrief({...brief, question:e.target.value})} disabled={!!busy} />
      </label>
      {(["include", "exclude"] as const).map(key => <label key={key} className="block">{t(key === "include" ? "brief.scopeInclude" : "brief.scopeExclude")}
        <textarea className={field} required={key === "include"} rows={2}
          placeholder={t(key === "include" ? "includePlaceholder" : "excludePlaceholder")}
          value={brief.scope[key]} onChange={e => setBrief({...brief, scope:{...brief.scope, [key]:e.target.value}})} disabled={!!busy} />
      </label>)}
      <div className="grid gap-4 sm:grid-cols-2">
        {(["as_of", "horizon"] as const).map(key => <label key={key} className="block">{t(`brief.${key}`)}
          <input className={field} type="date" required value={brief[key]}
            onChange={e => setBrief({...brief, [key]:e.target.value})} disabled={!!busy} />
        </label>)}
      </div>
      <label className="block">{t("brief.step_scale")}
        <select className={field} aria-label={t("brief.step_scale")} aria-describedby="linear-interval-help" value={brief.step_scale} disabled={!!busy} onChange={e => setBrief({...brief, step_scale:e.target.value})}>
          <option value="daily">{t("daily")}</option>
          <option value="weekly">{t("weekly")}</option>
        </select>
        <span id="linear-interval-help" className="block text-sm text-slate-500">{t("intervalHelp")}</span>
      </label>
      <label className="block">{t("background")}
        <textarea className={field} aria-label={t("background")} aria-describedby="linear-background-help" rows={4} placeholder={t("backgroundPlaceholder")} value={background}
          onChange={e => setBackground(e.target.value)} disabled={!!busy} />
        <span id="linear-background-help" className="block text-sm text-slate-500">{t("backgroundHelp")}</span>
      </label>
      <button className={button} type="submit" disabled={!!busy || [brief.question, brief.scope.include, brief.as_of, brief.horizon].some(v => !v.trim())}>{t("search")}</button>
    </form> : <section className="space-y-5 rounded border p-4">
      <h2 className="text-lg font-semibold">{t("preview")}</h2>
      <p>{t("reviewHelp")}</p>
      <label className="block">{t("name")}<input className={field} value={draft.name} maxLength={200} onChange={e => setDraft({ ...draft, name: e.target.value })} disabled={!!busy} /></label>
      <dl>{(["question", "as_of", "horizon"] as const).map(k => <div key={k}><dt className="font-semibold">{t(`brief.${k}`)}</dt><dd>{draft.initialization.brief[k]}</dd></div>)}
        <dt className="font-semibold">{t("brief.step_scale")}</dt><dd>{t(draft.initialization.brief.step_scale === "daily" ? "daily" : "weekly")}</dd>
        <dt className="font-semibold">{t("brief.scopeInclude")}</dt><dd>{draft.initialization.brief.scope.include}</dd>
        {draft.initialization.brief.scope.exclude && <><dt className="font-semibold">{t("brief.scopeExclude")}</dt><dd>{draft.initialization.brief.scope.exclude}</dd></>}
      </dl>
      <h3 className="font-semibold">{t("kg")}</h3>
      <InitializationKnowledgeGraph value={draft.initialization} />
      {draft.initialization.knowledge_graph.nodes.every(n => n.type === "Evidence") && <p>{t("emptyKG")}</p>}
      {draft.initialization.knowledge_graph.nodes.map((entity, i) => <div key={entity.id} className="space-y-2 rounded border p-3">
        <p>{t(`entity.${entity.type}`)} · {entity.id}</p>
        {entity.type === "Evidence" ? <><details><summary>{t("evidence")} · {entity.published_date || t("noDate")}</summary><p className="whitespace-pre-wrap">{entity.content}</p>{entity.url && /^https?:\/\//.test(entity.url) && <a href={entity.url} target="_blank" rel="noopener noreferrer" className="text-blue-600 underline">{t("source")}</a>}</details>
          {entity.review && <div className="rounded border border-amber-300 p-3"><h4 className="font-semibold">{t("sourceReview")}</h4>
            {!!entity.review.chunk_ranges && entity.review.chunk_ranges.length > 1 && <p>{t("sourceChunks", {count:entity.review.chunk_ranges.length})}</p>}
            {!!entity.review.skipped_judge_segments?.length && <p>{t("emptySourceSegments", {count:entity.review.skipped_judge_segments.length})}</p>}
            {entity.review.status === "read_failed" ? <p>{t("readFailed")}</p> : <><p>{t("acceptedItems")}：{entity.review.accepted_ids?.length || 0}</p>
              <ul>{entity.review.rejected?.map(item => <li key={item.id}>{t("notAdopted")} · {reviewLabel(entity.review!, item.id)}：{item.reason}</li>)}</ul></>}
          </div>}
        </> : <>
        <p className="text-xs">{entity.evidence_ids.join(", ")}</p>
        <label className="block">{t("entityLabel")}<input className={field} value={entity.label} disabled={!!busy} onChange={e => updateInitialization(value => ({ ...value, knowledge_graph: { ...value.knowledge_graph, nodes: value.knowledge_graph.nodes.map((item, n) => n === i ? { ...item, label: e.target.value } : item) } }))} /></label>
        <label className="block">{t("entityDescription")}<textarea className={field} value={entity.description} disabled={!!busy} onChange={e => updateInitialization(value => ({ ...value, knowledge_graph: { ...value.knowledge_graph, nodes: value.knowledge_graph.nodes.map((item, n) => n === i ? { ...item, description: e.target.value } : item) } }))} /></label>
        </> }
      </div>)}
      <ul>{draft.initialization.knowledge_graph.edges.map((r, i) => {
        const label = (id: string) => draft.initialization.knowledge_graph.nodes.find(e => e.id === id)?.label || id;
        return <li key={i}>{label(r.source)} → {t(`relation.${r.type}`)} → {label(r.target)} · {r.evidence_ids.join(", ")}</li>;
      })}</ul>
      <label className="block font-semibold">{t("uncertainties")}<textarea className={field} rows={4} value={draft.initialization.uncertainties.map(q => q.question).join("\n")} disabled={!!busy} onChange={e => updateInitialization(v => ({ ...v, uncertainties: e.target.value.split("\n").map(s => s.trim()).filter(Boolean).map((question, i) => ({ id: v.uncertainties[i]?.id || `g${Math.max(0, ...v.uncertainties.map(q => Number(q.id.slice(1)) || 0)) + i + 1}`, question, status: "open" as const })) }))} /></label>
      <div className="flex gap-3"><button className={button} onClick={save} disabled={!!busy || !draft.name.trim()}>{t("save")}</button>
        <button onClick={() => { setDraft(null); setError(""); }} disabled={!!busy}>{t("revise")}</button></div>
    </section>}
  </main>;
}
