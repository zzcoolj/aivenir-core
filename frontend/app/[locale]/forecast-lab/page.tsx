"use client";

import { useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import { KnowledgeGraphViewer, safeSourceURL, type KGData } from "@aivenir/knowledge-graph";
import { useTranslations } from "next-intl";
import { Link } from "@/i18n/routing";
import type { ForecastState, LabEvent, LabRun, LabStatus, TaskCard } from "./types";
import ScenarioViewer from "./ScenarioViewer";
import KnowledgeLink from "./KnowledgeLink";

const API = process.env.NEXT_PUBLIC_FORECAST_LAB_URL || "http://127.0.0.1:8012/api/forecast-lab";
const STORAGE = "aivenir-forecast-lab-run";
const blank: TaskCard = { question: "", start_date: "", end_date: "", scope_include: "", scope_exclude: "", resolution_criteria: "" };
const panel = "rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-700 dark:bg-slate-900";
const button = "rounded-lg bg-blue-600 px-4 py-2 text-white disabled:cursor-not-allowed disabled:opacity-50";
const field = "mt-2 w-full rounded-lg border border-slate-300 bg-transparent p-3 dark:border-slate-600";
const knowledgeLabels = { Fact: "Facts", Capability: "Capacity", Constraint: "Limits" };

async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(API + path, body === undefined ? { cache: "no-store" } : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const value = await response.json();
  if (!response.ok) throw new Error(typeof value.detail === "string" ? value.detail : JSON.stringify(value.detail));
  return value;
}

function JSONDetails({ title, value }: { title: string; value: unknown }) {
  return <details className="mt-3 rounded-lg border border-slate-200 p-3 dark:border-slate-700"><summary className="cursor-pointer font-medium">{title}</summary><pre className="mt-3 max-h-[550px] overflow-auto whitespace-pre-wrap break-words text-xs">{JSON.stringify(value, null, 2)}</pre></details>;
}

function EventSummary({ event }: { event: LabEvent }) {
  const object = (value: unknown): Record<string, unknown> => value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
  const output = object(event.output);
  const parsed = object(output.parsed_json);
  const rows = (value: unknown) => Array.isArray(value) ? value.map(object) : [];
  let lines: string[] = [];
  if (event.stage === "search") lines = rows(output.results).map(row => `${row.title}\n${row.url}`);
  if (event.stage === "select") lines = [...rows(output.selected).map(row => `Ready to read:${row.title}`), ...rows(output.excluded).map(row => `Skip:${row.url} · ${row.reason}`)];
  if (event.stage === "read") lines = rows(output.documents).map(row => `${row.url}\n${row.status === "succeeded" ? `Original HTML ${row.html_chars} Character Quote Main Article ${row.text_chars} Character` : `Read or parse failed:${row.error}`}`);
  if (event.stage === "extract") lines = [String(parsed.reason ?? ""), ...rows(parsed.facts).map(row => `Candidates ${row.id} · ${row.kind}：${row.statement}`)];
  if (event.stage === "collect") lines = [`This is a collection. ${rows(output.fact_candidates).length} Candidatures, attached ${rows(output.contexts).length} Original paragraph. Original paragraph is shared by number and not duplicated for each candidate.`, ...rows(output.fact_candidates).map(row => `${row.id}：${row.statement}`)];
  if (event.stage === "review") lines = [String(parsed.reason ?? ""), ...rows(parsed.decisions).map(row => `${row.decision === "accept" ? "Adoption" : "Reject"} ${row.id}：${row.reason}`)];
  if (event.stage === "candidate_check") lines = ["Program check, does not call LLM; the following results will not alter the original extraction or review of the model.", ...rows(output.rejected).map(row => `Does not write to KG:${row.id} · ${row.reason}`), `Final reservation:${Array.isArray(output.accepted_ids) ? output.accepted_ids.join("、") || "None" : "None"}`];
  if (event.stage === "plan") lines = [String(parsed.query ?? ""), String(parsed.reason ?? "")];
  if (event.stage === "assess") lines = [parsed.answer === null ? "I can't judge yet." : String(parsed.answer ?? ""), String(parsed.reason ?? "")];
  if ((event.stage === "knowledge" || event.stage === "publish") && output.knowledge_graph) {
    const kg = object(output.knowledge_graph);
    lines = [`${rows(kg.facts).length} Knowledge,${rows(kg.evidence).length} Source.${event.stage === "knowledge" ? "Temporary state, not yet finalised." : "Results saved."}`];
  }
  lines = lines.filter(Boolean);
  return lines.length ? <ul className="mt-4 space-y-2 text-sm">{lines.map((line, i) => <li key={i} className="whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 dark:bg-slate-800">{line}</li>)}</ul> : null;
}

// Display projection only: the stored contract is not converted into the old KG schema.
function projectKG(state: ForecastState): KGData {
  const kg = state.knowledge_graph;
  return {
    question: state.brief.target.question, scope: state.brief.scope_include,
    nodes: [
      ...kg.entities.filter(e => e.type === "Actor").map(e => ({ id: e.id, type: "Actor" as const, label: e.name,
        description: "Action participants in material relevant to the issue", sources: [...new Set(kg.facts.filter(f => f.entity_ids.includes(e.id)).flatMap(f => f.quotes.map(q => q.evidence_id)))], assertions: kg.facts.filter(f => f.entity_ids.includes(e.id)).map(f => f.id) })),
      ...kg.facts.map(f => ({ id: f.id, type: f.kind, label: f.statement,
        description: `${f.relevance}\n establishment time:${f.valid_at ?? "Unknown"}\n physical:${f.entity_ids.join("、")}`,
        sources: [...new Set(f.quotes.map(q => q.evidence_id))], assertions: [f.id] })),
      ...kg.evidence.map(e => ({ id: e.id, type: "Evidence" as const, label: e.title, description: e.content, sources: [e.id], assertions: [] })),
    ],
    edges: kg.facts.flatMap(f => [
      ...[...new Set(f.quotes.map(q => q.evidence_id))].map(id => ({
        id: `${f.id}-${id}`, source: f.id, target: id, type: "supported_by", sources: [id], assertions: [f.id],
      })),
      ...kg.entities.filter(e => e.type === "Actor" && f.entity_ids.includes(e.id)).map(e => {
        const belongsToActor = f.kind !== "Fact" && f.actor_ids.includes(e.id);
        return { id: `${e.id}-${f.id}`, source: belongsToActor ? e.id : f.id, target: belongsToActor ? f.id : e.id,
          type: belongsToActor ? (f.kind === "Capability" ? "has_capability" : "constrained_by") : "about",
          sources: f.quotes.map(q => q.evidence_id), assertions: [f.id] };
      }),
    ]),
    statements: kg.facts.map(f => ({ id: f.id, kind: f.kind === "Fact" ? "state" : f.kind.toLowerCase(), text: f.statement, sources: f.quotes.map(q => q.evidence_id), validDate: f.valid_at })),
    sources: kg.evidence.map(e => ({ id: e.id, title: e.title, url: e.url, content: e.content, publishedDate: e.published_at })),
  };
}

function Results({ state, scenarioOnly = false, hasScenarios = false }: { state: ForecastState; scenarioOnly?: boolean; hasScenarios?: boolean }) {
  const kg = useMemo(() => projectKG(state), [state]);
  const t = useTranslations("kgViewer");
  // This Chinese-only experiment keeps its knowledge types consistent in the shared viewer.
  const labels: Record<string, string> = {
    "kind.state": knowledgeLabels.Fact, "kind.capability": knowledgeLabels.Capability,
    "kind.constraint": knowledgeLabels.Constraint, "entity.Constraint": "Constrain",
    "relation.constrained_by": "Restrictions",
    validDate: "Date of establishment", publishedDate: "Source Launch Date", material: "View saved body",
    select: "Click on the node or relationship to view the full content, associated knowledge and sources.",
  };
  const forecasts = state.reasoning_graph.forecasts.slice(-1);
  return <div className="space-y-5">
    {!scenarioOnly && <section className={panel}>
      <h2 className="text-xl font-semibold">Judgements on original issues</h2>
      {!forecasts.length && <p className="mt-3 text-slate-600 dark:text-slate-300">No projections have been generated. Search materials and extraction results are available in the implementation steps.</p>}
      {forecasts.map(f => <article key={f.id} className="mt-4 border-l-4 border-blue-500 pl-4">
        <p className="text-sm text-slate-600 dark:text-slate-300">{f.id} · {new Date(f.assessed_at).toLocaleString()} • Current judgement</p>
        <h3 className="mt-2 text-xl font-semibold">{f.answer ?? "I can't judge yet."}</h3>
        <p className="mt-2 whitespace-pre-wrap">{f.reason}</p>
        <p className="mt-2 text-sm">Based on:{f.fact_ids.length ? f.fact_ids.map(id => <KnowledgeLink key={id} id={id} />) : "Insufficient factual evidence"}</p>
        {f.assumptions.length > 0 && <p className="mt-2 text-sm">Conditions for establishment:{f.assumptions.join("；")}</p>}
        {f.inquiry_ids.length > 0 && <p className="mt-2 text-sm">Questions to be examined:{f.inquiry_ids.join("、")}</p>}
        {f.limitation_evidence_ids.length > 0 && <p className="mt-2 text-sm">Materials limiting judgement:{f.limitation_evidence_ids.join("、")}</p>}
      </article>)}
      <p className="mt-4 text-sm text-slate-600 dark:text-slate-300">Forecasts are not realistic confirmation. This version starts with testing search, access to knowledge and target projections without automatically verifying the actual outcome.</p>
    </section>}
    <section className={panel}>
      <h2 className="text-xl font-semibold">Knowledge maps Participants, knowledge and sources</h2>
      <p className="my-3 text-sm text-slate-600 dark:text-slate-300">{state.knowledge_graph.facts.length} Knowledge. {state.knowledge_graph.evidence.length} A source. The figure shows the participants, facts, abilities and limitations. Check out the "Show Source Nodes" to see the link between material and knowledge.</p>
      <p className="mb-3 text-sm">Location and other objects:{state.knowledge_graph.entities.filter(e => e.type !== "Actor").map(e => e.name).join("、") || "Not yet."}. These objects are listed outside the diagram and are stored in the KG entity.</p>
      {kg.nodes.length > 0 ? <KnowledgeGraphViewer data={kg} translate={(key, values) => labels[key] ?? t(key, values)} /> : <p>The knowledge of the audit has not yet been passed.</p>}
      <h3 className="mt-5 font-semibold">Details of knowledge . Original language and source</h3>
      {state.knowledge_graph.facts.map(f => <details id={`fact-${f.id}`} key={f.id} className="mt-3 scroll-mt-4 rounded-lg border p-3 focus-within:border-blue-500 focus-within:ring-2 focus-within:ring-blue-500">
        <summary className="cursor-pointer">{f.id} · {knowledgeLabels[f.kind]} · {f.statement}</summary>
        <p className="mt-2 text-sm">Why is it relevant:{f.relevance} • Date of establishment:{f.valid_at ?? "Unknown"}</p>
        {f.quotes.map((q, i) => {
          const source = state.knowledge_graph.evidence.find(e => e.id === q.evidence_id);
          const url = safeSourceURL(source?.url);
          return <div key={i} className="mt-3 rounded-lg bg-slate-50 p-3 text-sm dark:bg-slate-800">
            <p className="font-medium">{q.evidence_id} · {source?.title ?? "Source log missing"}</p>
            <p className="mt-1 text-slate-600 dark:text-slate-300">Source release date:{source?.published_at ?? "Unknown"}</p>
            <blockquote className="my-2 whitespace-pre-wrap border-l-2 border-slate-400 pl-3">{q.text}</blockquote>
            {url && <a href={url} target="_blank" rel="noopener noreferrer" className="text-blue-700 underline dark:text-blue-300">Open Source Page</a>}
          </div>;
        })}
        {hasScenarios && <a href="#scenario-details" className="mt-3 inline-block text-sm text-blue-700 underline dark:text-blue-300">Return scenario description</a>}
      </details>)}
      <JSONDetails title="Complete KG (including the physical version and the source text)" value={state.knowledge_graph} />
    </section>
    {!scenarioOnly && <section className={panel}><h2 className="text-xl font-semibold">Sub-issue of information</h2>
      {state.reasoning_graph.inquiries.length ? state.reasoning_graph.inquiries.map(q => <article key={q.id} className="mt-3 rounded-lg border p-3"><p>{q.id} · {q.question}</p><p className="mt-1 text-sm text-slate-600 dark:text-slate-300">{q.purpose}</p><p className="mt-2 text-sm">{({ open: "Pending investigation", answered: "Answered", retired: "Retention of investigation" })[q.status] ?? q.status} • The answer is based on:{q.answer_fact_ids.join("、") || "Not yet."}</p></article>) : <p className="mt-3 text-slate-600 dark:text-slate-300">The model has not yet raised issues that need to be investigated separately.</p>}
      <JSONDetails title="Full Logic Data" value={state.reasoning_graph} />
    </section>}
  </div>;
}

export default function ForecastLabPage() {
  const [card, setCard] = useState<TaskCard>(blank);
  const [config, setConfig] = useState<LabStatus | null>(null);
  const [run, setRun] = useState<LabRun | null>(null);
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [configLoading, setConfigLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const status = await request<LabStatus>("/status");
        if (cancelled) return;
        setConfig(status);
        const id = new URLSearchParams(window.location.search).get("run") || localStorage.getItem(STORAGE) || status.active_runs[0];
        if (id) { const data = await request<LabRun>(`/runs/${encodeURIComponent(id)}`); if (!cancelled) { localStorage.setItem(STORAGE, data.id); setRun(data); } }
      } catch (e) { if (!cancelled) setError(`Unable to connect to the experimental backend:${e instanceof Error ? e.message : String(e)}`); }
      finally { if (!cancelled) setConfigLoading(false); }
    })();
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (run?.status !== "running") return;
    let cancelled = false;
    const id = run.id;
    const timer = setInterval(async () => {
      try { const data = await request<LabRun>(`/runs/${id}`); if (!cancelled) { setRun(data); setError(""); } }
      catch (e) { if (!cancelled) setError(`Reading progress failed, and back-office tasks may still be in operation:${e instanceof Error ? e.message : String(e)}`); }
    }, 1500);
    return () => { cancelled = true; clearInterval(timer); };
  }, [run?.id, run?.status]);

  async function start(event: FormEvent) {
    event.preventDefault(); setSending(true); setError("");
    try { const data = await request<LabRun>("/runs", card); localStorage.setItem(STORAGE, data.id); window.history.replaceState(null, "", `${window.location.pathname}?run=${data.id}`); setRun(data); setSelected(null); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setSending(false); }
  }
  async function check() {
    if (!run) return;
    setSending(true); setError("");
    try { setRun(await request<LabRun>(`/runs/${run.id}/checks`, {})); setSelected(null); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setSending(false); }
  }
  async function rebuildKnowledge() {
    if (!run) return;
    setSending(true); setError("");
    try {
      const id = run.source_snapshot?.run_id || run.id;
      const data = await request<LabRun>(`/runs/${id}/rebuild-knowledge`, {});
      localStorage.setItem(STORAGE, data.id);
      window.history.replaceState(null, "", `${window.location.pathname}?run=${data.id}`);
      setRun(data); setSelected(null);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setSending(false); }
  }
  async function scenarios() {
    if (!run) return;
    setSending(true); setError("");
    try {
      const data = await request<LabRun>(`/runs/${run.id}/scenarios`, {});
      localStorage.setItem(STORAGE, data.id);
      window.history.replaceState(null, "", `${window.location.pathname}?run=${data.id}`);
      setRun(data); setSelected(null);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setSending(false); }
  }
  function download() {
    const currentRecord = run && { id: run.id, card: run.card, status: run.status, error: run.error,
      events: currentEvents, state: run.status === "succeeded" ? run.state : null,
      scenario_graph: run.scenario_graph, source_snapshot: run.source_snapshot, annotations: run.annotations };
    const url = URL.createObjectURL(new Blob([JSON.stringify(currentRecord, null, 2)], { type: "application/json" }));
    const a = document.createElement("a"); a.href = url; a.download = `forecast-${run?.id}.json`; a.click(); URL.revokeObjectURL(url);
  }
  const currentEvents = run?.events.filter(e => e.round === run.round) ?? [];
  const active: LabEvent | undefined = currentEvents.find(e => e.id === selected) ?? currentEvents.at(-1);
  const titleOf = (event: LabEvent) => config?.stages[event.stage] || event.title;
  const busy = sending || run?.status === "running";
  const ready = config?.model_configured && config?.search_configured;

  return <main className="min-h-screen bg-slate-50 p-4 text-slate-900 md:p-8 dark:bg-slate-950 dark:text-slate-100">
    <div className="mx-auto max-w-[1500px] space-y-5">
      <Link href="/" className="text-blue-600">♪ Back to the workstation ♪</Link>
      <header><p className="text-sm text-blue-600">Independent experiment. You start it.</p><h1 className="mt-2 text-3xl font-semibold">Start with one problem.</h1><p className="mt-3 text-slate-600 dark:text-slate-300">Make sure what you're looking at, and see what information the system actually searchs for, how it uses, and how you judge. This does not modify existing projects or automatically run on time.</p></header>
      {error && <p role="alert" className="rounded-lg bg-red-50 p-4 text-red-700 dark:bg-red-950 dark:text-red-200">{error}</p>}
      <details className={panel}><summary className="cursor-pointer">Run Configuration {configLoading ? "• Connecting" : ready ? "Configured" : "• Need for inspection"}</summary>
        {config && <div className="mt-3 space-y-2 text-sm"><p>Search:{config.search_provider} • Generate:{config.generation_model} :: Audit:{config.judgment_model}</p><p>Most Searches {config.parameters.search_results} Number of pages to read after re-entry {config.parameters.selected_sources} A web page, which first analyzes the main article and excludes navigation, recommendation areas and comments.</p><p>Search key:{config.search_configured ? "Configured" : "Unconfigured"} Model keys:{config.model_configured ? "Configured" : "Unconfigured"}. This does not initiate a test call.</p></div>}
      </details>

      {!run ? <form onSubmit={start} className={`${panel} space-y-5`}>
        <h2 className="text-xl font-semibold">1. Confirmation of questions to be answered</h2>
        <label className="block font-medium">What do you want to predict?<textarea required value={card.question} onChange={e => setCard({ ...card, question: e.target.value })} className={field} rows={3} placeholder="Describe the problem in your own words." /></label>
        <div className="grid gap-4 sm:grid-cols-2">{([['start_date', 'What day does it start?'], ['end_date', 'What\'s the date?']] as const).map(([key, title]) => <label key={key} className="block font-medium">{title}<input required type="date" value={card[key]} onChange={e => setCard({ ...card, [key]: e.target.value })} className={field} /></label>)}</div>
        <p className="text-sm text-slate-600 dark:text-slate-300">The end date includes the same day, based on local Paris dates.</p>
        <label className="block font-medium">What specific attention is being paid to this time?<textarea required value={card.scope_include} onChange={e => setCard({ ...card, scope_include: e.target.value })} className={field} rows={2} placeholder="For example, the range of locations, activities to be addressed." /></label>
        <label className="block font-medium">What doesn't count?<span className="text-sm font-normal text-slate-600 dark:text-slate-300">(may not be completed)</span><textarea value={card.scope_exclude} onChange={e => setCard({ ...card, scope_exclude: e.target.value })} className={field} rows={2} /></label>
        <label className="block font-medium">What happened to you?<textarea required value={card.resolution_criteria} onChange={e => setCard({ ...card, resolution_criteria: e.target.value })} className={field} rows={3} placeholder="Describe the extent of your concern and what reports or records can confirm." /></label>
        <p className="text-sm text-slate-600 dark:text-slate-300">This version starts with an answer for "incident/do not occur"; it can be judged if there is insufficient evidence. The bottom buttons initiate a real search and model call, and incur costs.</p>
        <button disabled={busy || !ready} className={button}>{sending ? "Starting..." : "Confirm the mission and start the search."}</button>
      </form> : <>
        <section className={panel}><h2 className="text-xl font-semibold">{run.card.question}</h2><p className="mt-2">{run.card.start_date} to {run.card.end_date} · {run.card.scope_include}</p>{run.card.scope_exclude && <p className="mt-2 text-sm">Does not include:{run.card.scope_exclude}</p>}<p className="mt-2 text-sm">Criteria for determination:{run.card.resolution_criteria}</p>
          <p className="mt-3 font-medium" role="status">{({ running: "Running", succeeded: "Completed", failed: "Run failed" })[run.status] ?? run.status}</p>
          {run.error && <p role="alert" className="mt-3 rounded-lg bg-red-50 p-3 text-red-700">{run.error}</p>}
          <div className="mt-4 flex flex-wrap gap-3">{!run.mode && <button disabled={busy || !ready} onClick={check} className={button}>Search and check for new information again</button>}<button disabled={busy || !config?.model_configured || run.status !== "succeeded"} onClick={rebuildKnowledge} className={button}>Re-extract and review with the same text content as KG.</button><button disabled={busy || !config?.model_configured || run.status !== "succeeded"} onClick={scenarios} className={button}>Reuse current material generation scenario route</button><button disabled={busy} onClick={() => { setCard(run.card); localStorage.removeItem(STORAGE); window.history.replaceState(null, "", window.location.pathname); setRun(null); setSelected(null); }} className="rounded-lg border px-4 py-2 disabled:opacity-50">Edit as New Job</button><button onClick={download} className="rounded-lg border px-4 py-2">Download this record</button></div>
          {run.source_snapshot && <p className="mt-3 rounded-lg bg-blue-50 p-3 text-sm text-slate-900">{run.mode === "rebuild" ? "This time, the same text was used to reconstruct KG and generate a scenario, without re-searching." : "This time only generated a scenario, and did not search or update KG again."}Information as at {run.source_snapshot.knowledge_as_of}。<a className="ml-2 text-blue-600 underline" href={`?run=${run.source_snapshot.run_id}`}>Look at the source of the material.</a></p>}
          <p className="mt-3 text-xs text-slate-600 dark:text-slate-300">Refreshs only reading records. Rechecking will result in new search and model costs; the body of the same web site that is already stored does not duplicate reading, which does not mean that changes to the content of the page can be found.</p>
        </section>
        <div className="grid items-start gap-5 lg:grid-cols-[340px_minmax(0,1fr)]">
          <section className={`${panel} max-h-[650px] overflow-auto`}><h2 className="mb-3 text-xl font-semibold">Practical implementation steps</h2>{currentEvents.length === 0 && <p>Mission accepted, waiting to start...</p>}{currentEvents.map((e, index) => <button key={e.id} onClick={() => setSelected(e.id)} className={`mb-2 block w-full rounded-lg border p-3 text-left ${active?.id === e.id ? "border-blue-500 bg-blue-50 dark:bg-blue-950" : "border-slate-200 dark:border-slate-700"}`}><span className="block text-xs text-slate-600 dark:text-slate-300">Steps {index + 1}</span><span className="mt-1 block font-medium">{titleOf(e)}</span><span className="text-sm">{({ running: "Ongoing...", succeeded: "Completed", failed: "Failed", skipped: "Skip" })[e.status] ?? e.status}</span></button>)}</section>
          <section className={`${panel} min-w-0`}><h2 className="text-xl font-semibold">{active ? titleOf(active) : "Waiting for execution"}</h2>{active && <><p className="mt-2 text-sm text-slate-600 dark:text-slate-300">{active.id} · {new Date(active.started_at).toLocaleString()}</p><p className="mt-3 text-sm">The input output is the actual running record. The model review is a judgement and does not represent an independently validated fact.</p>{active.stage === "search" && <div className="mt-4 rounded-lg bg-blue-50 p-3 text-sm dark:bg-blue-950"><pre className="whitespace-pre-wrap break-words">{JSON.stringify(active.input, null, 2)}</pre></div>}{active.stage === "save_scenarios" && <p className="mt-4 rounded-lg bg-blue-50 p-3 text-sm text-slate-900">This step is executed by the program and does not call LLM. It only checks the output format, mandatory fields, the number and length of routes, and whether there are any referenced fact numbers; after passing this check, it saves the scenario diagram. It does not determine whether the route is reasonable, nor does it check whether the facts truly support the inference.</p>}<EventSummary event={active} /><JSONDetails title="Inputs received at this step (with actual hints)" value={active.input} /><JSONDetails title="Original output of this step" value={active.output} /></>}</section>
        </div>
        <h2 className="text-2xl font-semibold">3. Current outcome</h2>
        {run.status === "succeeded" ? <>{run.annotations.length > 0 && <aside className="space-y-3 rounded-xl border border-amber-400 bg-amber-50 p-5 text-slate-900"><h3 className="font-semibold">• The original results of the model were not changed</h3>{run.annotations.map((a, i) => <div key={i}><p className="text-xs text-slate-600">{a.event_id} · {a.field}</p><p className="mt-1">{a.observation}</p><p className="mt-1 text-sm">Based on:{a.basis}</p></div>)}</aside>}{run.scenario_graph && <ScenarioViewer key={run.id} graph={run.scenario_graph} state={run.state} />}<Results key={run.id} state={run.state} scenarioOnly={run.mode === "scenarios"} hasScenarios={!!run.scenario_graph} /></> : <p className={panel}>
          {run.status === "running" ? "The results have not yet been saved, and please view the steps being implemented above." : "This time, no results are saved. The material and model outputs that have been obtained can be viewed in the upper steps."}
        </p>}
      </>}
    </div>
  </main>;
}
