import { useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { initializationFields, stageFields } from "../lib/initialization-replay";
import KnowledgeGraphViewer from "./KnowledgeGraphViewer";
import { parseKnowledgeGraph, safeSourceURL } from "@aivenir/knowledge-graph";
import WikiFlowchart from "./WikiFlowchart";

type Call = { path: string; input?: unknown; status: number; output: Record<string, unknown> };
export type Recording = {
  recorded_at: string; prompt_version: string; recording_note: string;
  validated_input?: {brief:unknown; background:string};
  steps: Call[];
  search_calls: { input: Record<string, unknown>; results: { title: string; url: string; published_date?: string | null; snippet: string }[] }[];
  model_calls: { output: unknown; purpose?: string; model?: string }[];
  pipeline_events: { stage: string; source_id?: string | null; input: unknown; output: unknown }[];
  judge_comparison?: { note: string; cases: { source_id: string; candidate_id: string; expected: string | null; results: Record<string, {model:string; success:boolean; error:string|null; answer:{choice:string}|null}> }[] };
  review_notes: (Review & { stage: string })[];
  selected_sources: { id: string; title: string; url: string; published_date?: string | null; snippet: string }[];
};
type Stage = { title: string; phase: string; explanation: string; input: unknown; output: unknown; view?: "sources" | "graph"; reviewKey?: string };
const phaseNodes: Record<string, string> = { "Task form":"B", "Input validation":"V", "Run one search":"C", "Select sources":"D", "Read source text":"R", "Extract passages":"E", "Review passages":"J", "Accepted candidates":"P", "Merge candidates":"M", "Validate and preview":"F", "Save":"G", "Initialization failed":"X" };
type Review = { severity: "Issue" | "Needs review"; field: string; detail: string };
function prepareRecording(recording: Recording) {
  const calls=recording.steps;
  const initialize=calls.find(c=>c.path.endsWith("/initialize"))!;
  const search=recording.search_calls[0];
  const stages: Stage[]=[
    {title:"Confirm the task",phase:"Task form",explanation:"The actual request contains the task parameters and optional background. The form submits directly to the initialization endpoint.",input:undefined,output:initialize.input,reviewKey:"form"},
    {title:"Validate form input",phase:"Input validation",explanation:"The endpoint checks required fields, date order, and supported intervals. It returns validated parameters. Content quality and background claims require separate review.",input:initialize.input,output:recording.validated_input ?? (initialize.status===422 ? initialize.output : undefined)},
  ];
  if (!search) {
    stages.push({title:"Initialization failed",phase:"Initialization failed",explanation:"Input failed validation or search did not return results. Later steps have no output, and no knowledge graph was saved.",input:initialize.input,output:{status:initialize.status,...initialize.output},reviewKey:"final"});
    return {stages,initialization:null,search};
  }
  stages.push(
    {title:"Web search",phase:"Run one search",explanation:"One search returns the original results. The accepted labels come from the program's selection.",input:search.input,output:search.results,view:"sources",reviewKey:"search"},
    {title:"Selected results",phase:"Select sources",explanation:"Filter dates, deduplicate URLs, and take up to five results in their original order.",input:search.results,output:recording.selected_sources,reviewKey:"search"},
  );
  const eventInfo: Record<string,[string,string,string]>={
    read:["Read source text","Read source text","Read the full article text. Optional background is a separate source, U1."],
    extract:["Extract knowledge candidates","Extract passages","The model receives the brief and current passage. source_chunk locates the passage and quote carries each candidate's citation."],
    judge:["Review candidates","Review passages","The review model returns accept or reject and a reason per entry. The program checks that all required IDs appear. Source reliability needs separate review."],
    accepted:["Keep accepted entries","Accepted candidates","Keep items that pass review and citation checks. The review record retains rejected entries and reasons."],
    source_error:["Source unavailable","Read source text","Record the failed read. Only retrieved article bodies advance to extraction."],
    merge:["Merge knowledge and identify gaps","Merge candidates","The model proposes groups and gaps. The program merges the existing content and citations."],
  };
  recording.pipeline_events.forEach(event=>{
    const info=eventInfo[event.stage];
    if(info) stages.push({title:`${event.source_id?event.source_id+" · ":""}${info[0]}`,phase:info[1],explanation:info[2],input:event.input,output:event.output,reviewKey:`${event.stage}:${event.source_id || "all"}`});
  });
  if(initialize.status!==200){
    stages.push({title:"Initialization failed",phase:"Initialization failed",explanation:"The endpoint returned an error before creating or saving the final graph.",input:initialize.input,output:{status:initialize.status,...initialize.output},reviewKey:"final"});
    return {stages,initialization:null,search};
  }
  const initialization=(initialize.output as unknown as {initialization:{brief:unknown;knowledge_graph:{nodes:unknown[];edges:unknown[]};uncertainties:{id:string;question:string;status:string}[]}}).initialization;
  const saved=calls.find(c=>c.path.endsWith("/projects"))!,reloaded=calls.at(-1)!;
  stages.push(
    {title:"Validate and assemble the graph",phase:"Validate and preview",explanation:"The response contains the actual draft with approved knowledge, citations, and review records. The recorded input is the merge response. Other assembly arguments were not recorded.",input:recording.pipeline_events.at(-1)?.output,output:initialization,view:"graph",reviewKey:"final"},
    {title:"Save project",phase:"Save",explanation:"Save initialization data with source text and review records. Event generation happens later.",input:saved.input,output:{status:saved.status,...saved.output}},
    {title:"Reload the saved graph",phase:"Save",explanation:"The read endpoint returns the saved project and linear_input, including its evidence review records.",input:{operation:"Reload project"},output:reloaded.output,view:"graph",reviewKey:"final"},
  );
  return {stages,initialization,search};
}

function Json({ value }: { value: unknown }) {
  return <pre className="max-h-[540px] overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-100 p-4 text-xs leading-6 dark:bg-slate-900">{JSON.stringify(value, null, 2)}</pre>;
}

export default function InitializationExample({ diagram, recording }: { diagram: string; recording: Recording }) {
  const { stages, initialization, search } = useMemo(() => prepareRecording(recording), [recording]);
  const [index, setIndex] = useState(0);
  const [toolbarHost,setToolbarHost]=useState<HTMLDivElement|null>(null);
  const [controlsHost,setControlsHost]=useState<HTMLDivElement|null>(null);
  const [controlsHeight,setControlsHeight]=useState(0);
  const [field,setField]=useState<string|null>(null);
  const [notice,setNotice]=useState("");
  const fieldPanel=useRef<HTMLElement>(null);
  useEffect(()=>{
    if(!controlsHost)return;
    const observer=new ResizeObserver(()=>setControlsHeight(controlsHost.getBoundingClientRect().height));
    observer.observe(controlsHost);return ()=>observer.disconnect();
  },[controlsHost]);
  useEffect(()=>{setField(null);setNotice("");},[index]);
  useEffect(()=>{if(field)fieldPanel.current?.scrollIntoView({block:"nearest",behavior:"smooth"});},[field]);
  const stage = stages[index];
  const bindings=stageFields(stage);
  const graphAvailable=initialization&&stages.slice(0,index+1).some(s=>s.view==="graph");
  function stageNode(s:Stage){return phaseNodes[s.phase];}
  const reviews = recording.review_notes.filter(r => r.stage === stage.reviewKey);
  const node = phaseNodes[stage.phase];
  function selectNode(id: string) {
    const mapped=id==="T"?"P":id;
    const visits=stages.map((s,i)=>({node:stageNode(s),i})).filter(s=>s.node===mapped);
    if(!visits.length){setNotice("This step has no recorded execution.");return;}
    const target=visits.find(s=>s.i>index)||visits[0];
    setIndex(target.i);
  }
  function selectField(id:string,name:string){
    if(id!==node){
      setNotice("Select the recorded execution for this node before inspecting its fields.");return;
    }
    setNotice("");setField(name);
  }

  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(recording, null, 2)], { type: "application/json" }));
    const a = document.createElement("a"); a.href = url; a.download = "initialization-example.json"; a.click(); URL.revokeObjectURL(url);
  }
  const controls = <div className="flex items-center justify-between gap-3">
    <button className="rounded-lg border px-4 py-2 disabled:opacity-40" disabled={index === 0} onClick={() => setIndex(i => i - 1)}>Previous</button>
    <span className="text-sm">{index + 1} / {stages.length}</span>
    <button className="rounded-lg bg-blue-600 px-4 py-2 text-white disabled:opacity-40" disabled={index === stages.length - 1} onClick={() => setIndex(i => i + 1)}>Next</button>
  </div>;
  const navigation=<div className="flex min-w-0 flex-wrap items-center gap-3">{controls}<label className="flex min-w-0 items-center gap-2 text-sm">Go to step<select aria-label="Go to replay step" value={index} onChange={e=>setIndex(Number(e.target.value))} className="w-60 max-w-full rounded border p-2 dark:bg-slate-900">{stages.map((s,i)=><option key={i} value={i}>{i+1}. {s.title}</option>)}</select></label></div>;
  return <main className="replay-page space-y-5 text-slate-900 dark:text-slate-100" style={{"--replay-controls-height":`${controlsHeight}px`} as CSSProperties}>
      <header className="space-y-3"><h1 className="text-2xl font-semibold">Initialization replay: Atlas release</h1>
        <p>The actual API runs against fictional search data and model fixtures in an isolated database.</p>
        <div className="flex flex-wrap gap-3 text-sm"><span>Recorded: {recording.recorded_at}</span><span>Prompt: {recording.prompt_version}</span><span>Extraction provider: {recording.model_calls.find(c=>c.purpose==="extract")?.model || "Unused"}</span><span>Merge provider: {recording.model_calls.find(c=>c.purpose==="merge")?.model || "Unused"}</span><span>Review provider: {recording.model_calls.find(c=>c.purpose==="judge")?.model || "Unused"}</span><span>Isolated in-memory database</span><button className="text-blue-600 underline" onClick={download}>Download recording</button></div>
      </header>
      <div className="replay-help"><div ref={setToolbarHost}/></div>
      <div ref={setControlsHost} role="region" aria-label="Replay controls" className="replay-controls"/>
      <div className="replay-columns">
        <div className="replay-diagram"><WikiFlowchart source={diagram} active={[node]} onSelect={selectNode} onSelectField={selectField} fieldNames={Object.keys(initializationFields)} toolbarHost={toolbarHost} controlsHost={controlsHost} navigation={navigation} readableByDefault help={<p className="text-sm text-slate-500">Select a field for its recorded value. Select the rest of a node to open its next recorded execution.</p>}/></div>
        <section aria-live="polite" className="replay-detail space-y-4">
          <h2 className="text-xl font-semibold">{stage.title}</h2>
          <p className="text-sm text-slate-500">Replay step {index+1} / {stages.length} · {stage.phase}</p>
          <div aria-label="What this step does" className="replay-step-description"><h3 className="mb-1 font-semibold">What this step does</h3><p>{stage.explanation}</p></div>
          {notice&&<p role="status" className="rounded border p-3 text-sm">{notice}</p>}
          <div className="space-y-2"><h3 className="font-semibold">Recorded fields</h3><div className="flex flex-wrap gap-2">{Object.keys(bindings).map(name=><button key={name} className="rounded border px-2 py-1 text-sm" onClick={()=>setField(name)}>{name} · {initializationFields[name][0]}</button>)}</div></div>
          {field&&<aside ref={fieldPanel} style={{scrollMarginTop:controlsHeight+16}} aria-label="Recorded field" className="space-y-3 rounded-lg border-2 border-blue-500 bg-blue-50 p-3 dark:bg-blue-950"><div className="flex justify-between gap-2"><h3 className="font-semibold">{field} · {initializationFields[field]?.[0]}</h3><button className="text-sm underline" onClick={()=>setField(null)}>Close field details</button></div><p className="text-sm leading-6">{initializationFields[field]?.[1]}</p>{bindings[field]?.length?bindings[field].map(match=><div key={match.path}><p className="break-all font-mono text-sm">{match.path} · This step</p><Json value={match.value}/></div>):<p>This field was not recorded at this step. Inspect the complete input and output below.</p>}</aside>}
          {reviews.length > 0 && <aside aria-label="Review notes" className="space-y-3 rounded-lg border-2 border-amber-400 bg-amber-50 p-4 text-slate-900 dark:bg-amber-950 dark:text-amber-50">
            <h3 className="font-semibold">Review notes</h3>
            {reviews.map(r => <div key={r.field} className="space-y-1"><p><strong className={r.severity === "Issue" ? "text-red-700 dark:text-red-300" : "text-amber-800 dark:text-amber-200"}>{r.severity}</strong> · <code className="break-words">{r.field}</code></p><p className="text-sm leading-6">{r.detail}</p></div>)}
          </aside>}
          <details><summary className="cursor-pointer font-semibold">Input: expand full data</summary><Json value={stage.input} /></details>
          {stage.view === "sources" && search && <ul className="space-y-3">{search.results.map((r, i) => {
            const selected = recording.selected_sources.find(s => s.url === r.url && s.title === r.title && s.published_date === r.published_date);
            const first = search.results.findIndex(s => s.url === r.url && s.title === r.title && s.published_date === r.published_date) === i;
            return <li key={i} className="rounded-lg border p-3 dark:border-slate-700"><p className="font-medium">{i + 1}. {r.title}</p><p className="mt-2 text-sm">Published: {r.published_date || "Unknown"} · {selected && first ? `Selected as ${selected.id}` : "Excluded by the date filter, deduplication, or result limit"}</p>{safeSourceURL(r.url) && <a className="text-sm text-blue-600 underline" href={safeSourceURL(r.url)} target="_blank" rel="noopener noreferrer">Open source</a>}</li>;
          })}</ul>}
          {graphAvailable&&<div aria-label="Current initialization graph" className="space-y-3 rounded-lg border p-3"><p className="text-sm text-slate-500">{stage.view==="graph"?"The complete graph returned at this step.":"The assembled graph is carried forward from the previous step."}</p><KnowledgeGraphViewer data={parseKnowledgeGraph(initialization)}/></div>}
          <div className="space-y-2"><h3 className="font-semibold">Output: recorded data</h3><Json value={stage.output} /></div>
          {stage.view === "graph" && initialization && <div className="space-y-2 rounded-lg border p-4"><h3 className="font-semibold">uncertainties · Initialization inquiries</h3><ul className="list-disc space-y-2 pl-5">{initialization.uncertainties.map(q => <li key={q.id}><strong>{q.id}</strong> · {q.question} · {q.status}</li>)}</ul></div>}
        </section>
      </div>
      {recording.judge_comparison && <section aria-label="Review comparison" className="space-y-3 rounded-xl border bg-white p-4 dark:border-slate-700 dark:bg-slate-900"><h2 className="text-xl font-semibold">Review comparison · Jev and Gemini</h2>
        <p>{recording.judge_comparison.note}</p>
        <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr><th className="p-2">Fixture item</th><th className="p-2">Expected</th><th className="p-2">Jev</th><th className="p-2">Gemini</th></tr></thead><tbody>{recording.judge_comparison.cases.map(c=><tr key={`${c.source_id}:${c.candidate_id}`} className="border-t dark:border-slate-700"><td className="p-2">{c.source_id} / {c.candidate_id}</td><td className="p-2">{c.expected || "Disputed"}</td>{["jev","llm"].map(key=>{const result=c.results[key];const choice=result.answer?.choice;return <td key={key} className={`p-2 ${c.expected && choice !== c.expected ? "font-semibold text-red-700 dark:text-red-300" : ""}`}>{result.success?choice:`Failed: ${result.error}`}<p className="text-xs text-slate-500">{result.model}</p></td>})}</tr>)}</tbody></table></div>
        <details><summary>Full comparison data</summary><Json value={recording.judge_comparison} /></details>
      </section>}
      <details className="text-sm"><summary className="cursor-pointer">About the recording</summary><p className="mt-2">{recording.recording_note} Replay controls read the recording offline.</p></details>
  </main>;
}
