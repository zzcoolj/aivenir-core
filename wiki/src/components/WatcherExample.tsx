import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import WikiFlowchart from "./WikiFlowchart";
import ReasoningGraph, { type EventGraph } from "./ReasoningGraph";
import KnowledgeGraphViewer from "./KnowledgeGraphViewer";
import { parseKnowledgeGraph } from "@aivenir/knowledge-graph";

type Event={status?:string;id:string;node_id:string;title:string;input:unknown;output:unknown;graph_state?:EventGraph;knowledge_graph?:unknown;source_id?:string;check_step?:number;candidate_id?:string;reused?:boolean};
type Case={kind:string;title:string;events:Event[];review_notes:{node_id:string;message:string}[]};
export type WatcherRecording={mode:string;recorded_at:string;cases:Case[]};
const descriptions:Record<string,string>={
  A:"Select pending candidates by next_check_date and ID, within budget.",
  S:"Search the current candidate only, covering its unchecked report dates.",
  B:"Read selected sources, reuse their text within the round, and record known source IDs.",
  E:"Extract knowledge about the current candidate from this passage.",
  J:"Review the extraction against its passage and record decisions.",
  K:"Check citations, dates, and endpoints before admitting reviewed entries.",
  M:"Combine reviewed entries from this candidate's sources.",
  U:"Combine results after all checks finish. Reconcile IDs and verify references before saving.",
  V:"Validate this candidate against the saved graph and its own reviewed evidence. Missing sources leave the candidate unknown.",
  C:"Move to the next selected candidate, or proceed to the combined update.",
  F:"Save the knowledge graph, event validations, and inquiry updates together.",
  X:"Record the failure and preserve previously saved versions.",
  N:"Advance using the saved reasoning basis and event outcomes.",
};
export default function WatcherExample({diagram,recording}:{diagram:string;recording:WatcherRecording}) {
  const [caseIndex,setCaseIndex]=useState(0),[index,setIndex]=useState(0),[field,setField]=useState<string|null>(null);
  const [toolbarHost,setToolbarHost]=useState<HTMLElement|null>(null),[controlsHost,setControlsHost]=useState<HTMLElement|null>(null);
  const [controlsHeight,setControlsHeight]=useState(0);
  const fieldPanel=useRef<HTMLElement>(null);
  useEffect(()=>{
    if(!controlsHost)return;
    const observer=new ResizeObserver(()=>setControlsHeight(controlsHost.getBoundingClientRect().height));
    observer.observe(controlsHost);return ()=>observer.disconnect();
  },[controlsHost]);
  useEffect(()=>{if(field)fieldPanel.current?.scrollIntoView({block:"nearest"});},[field,index]);
  const scenario=recording.cases[caseIndex],event=scenario.events[index];
  const graph=[...scenario.events.slice(0,index+1)].reverse().find(e=>e.graph_state)?.graph_state;
  const kg=[...scenario.events.slice(0,index+1)].reverse().find(e=>e.knowledge_graph)?.knowledge_graph;
  const kgData=useMemo(()=>kg?parseKnowledgeGraph(kg):null,[kg]);
  const candidateLabels=new Map<string,string>(scenario.events.flatMap(e=>e.graph_state?.nodes||[]).map(n=>[n.id,n.label] as const));
  const notes=scenario.review_notes.filter(n=>n.node_id===event.node_id);
  const labels:Record<string,string>={brief:"Brief",step_window:"Check window",candidates:"Selected candidates",deferred_candidates:"Deferred candidates",search_budget:"Search budget",candidate_counts:"Current and previous candidate counts",knowledge_graph:"Current knowledge graph",uncertainties:"Open and resolved inquiries",unverified_events:"Unverified candidates",sources:"Source text",reasoning_basis:"Updated reasoning basis",events:"Candidate results",uncertainty_updates:"Inquiry updates",reason:"Reason for the outcome"};
  const selectionFields:Record<string,string>={
    candidates:"Candidates selected for search and verification.",
    deferred_candidates:"Due candidates beyond this round's budget. Their check dates stay unchanged.",
    candidate_counts:"Selected candidates from the current and previous prediction rounds.",
    search_budget:"Maximum candidate searches. The default is five, and the budget example uses one.",
    step_window:"The scheduled check window. Candidates keep their own prediction dates.",
    knowledge_graph:"The knowledge graph as loaded before the check.",
    uncertainties:"Current inquiries and their status."
  };
  const validationFields:Record<string,string>={
    events:"Verification for this candidate. All selected outcomes are combined after the checks.",
    uncertainty_updates:"Only answered inquiries. Each item cites the existing uncertainty_id and provides a reason and quotation. The app marks those inquiries resolved.",
    reason:"The reason for the check result, including when there was no new information."
  };
  function find(value:unknown,name:string,path:string):{path:string;value:unknown}|null {
    if(!value||typeof value!=="object")return null;
    if(!Array.isArray(value)&&Object.hasOwn(value,name))return {path:`${path}.${name}`,value:(value as Record<string,unknown>)[name]};
    for(const [key,child] of Object.entries(value)){const result=find(child,name,`${path}.${key}`);if(result)return result;}
    return null;
  }
  const matches=field?[find(event.input,field,"input"),find(event.output,field,"output")].filter((v):v is {path:string;value:unknown}=>v!==null):[];
  function selectStep(i:number){setIndex(i);setField(null);}
  const navigation=<div className="flex min-w-0 flex-wrap items-center gap-3"><button className="rounded border px-4 py-2 disabled:opacity-40" disabled={index===0} onClick={()=>selectStep(index-1)}>Previous</button><span className="text-sm">{index+1} / {scenario.events.length}</span><button className="rounded bg-blue-600 px-4 py-2 text-white disabled:opacity-40" disabled={index===scenario.events.length-1} onClick={()=>selectStep(index+1)}>Next</button><label className="flex min-w-0 items-center gap-2 text-sm">Go to step<select aria-label="Go to Watcher step" value={index} onChange={e=>selectStep(Number(e.target.value))} className="w-60 min-w-0 max-w-full rounded border p-2">{scenario.events.map((e,i)=><option key={e.id} value={i}>{i+1}. {e.check_step?`Round ${e.check_step} check · `:""}{e.title}{e.candidate_id?` · ${candidateLabels.get(e.candidate_id)||e.candidate_id}`:""}{e.source_id?` · ${e.source_id}`:""}</option>)}</select></label></div>;
  return <main className="replay-page space-y-5 text-slate-900 dark:text-slate-100" style={{"--replay-controls-height":`${controlsHeight}px`} as CSSProperties}>
    <header className="space-y-3">
    <h1 className="text-2xl font-semibold">Watcher replay: Atlas release</h1>
    <p className="rounded border border-purple-400 bg-purple-50 p-4 text-purple-950">The actual Watcher runs against a controlled clock, fictional sources, and model fixtures. This page replays the saved data.</p>
    <p className="text-sm text-slate-500">Recorded: {recording.recorded_at}</p>
    </header>
    <label className="flex flex-wrap items-center gap-3">Case<select aria-label="Watcher case" value={caseIndex} onChange={e=>{setCaseIndex(Number(e.target.value));selectStep(0);}} className="w-60 min-w-0 max-w-full rounded border p-2">{recording.cases.map((c,i)=><option key={c.kind} value={i}>{c.title}</option>)}</select></label>
    <div className="replay-help"><div ref={setToolbarHost} /></div>
    <div ref={setControlsHost} role="region" aria-label="Watcher controls" className="replay-controls" />
    <div className="replay-columns">
      <div className="replay-diagram"><WikiFlowchart source={diagram} active={[event.node_id]} title="Watcher workflow" readableByDefault toolbarHost={toolbarHost} controlsHost={controlsHost} navigation={navigation} fieldNames={Object.keys(labels)} onSelectField={(id,name)=>{
        const indices=scenario.events.map((e,i)=>({e,i})).filter(({e})=>e.node_id===id).sort((a,b)=>Math.abs(a.i-index)-Math.abs(b.i-index));
        if(indices[0]){setIndex(indices[0].i);setField(name);}
      }} onSelect={id=>{
        const next=scenario.events.findIndex((e,i)=>i>index&&e.node_id===id);
        const first=scenario.events.findIndex(e=>e.node_id===id);
        if(next>=0)selectStep(next);else if(first>=0)selectStep(first);
      }} /></div>
      <section aria-live="polite" className="replay-detail space-y-4">
        <h2 className="text-xl font-semibold">{event.title}</h2><p className="text-sm text-slate-500">{event.id} · Round {event.check_step} check · {event.status==="failed"?"Failed":"Succeeded"} · Mock providers</p>
        {event.candidate_id&&<p aria-label="Candidate being checked" className="rounded bg-blue-50 p-3 text-sm text-blue-950">Current candidate: {graph?.nodes.find(n=>n.id===event.candidate_id)?.label||event.candidate_id}</p>}
        {event.reused&&<p className="text-sm text-slate-600">This step reused an identical model response. The program still ran its checks.</p>}
        <div aria-label="What this Watcher step does" className="replay-step-description"><h3 className="mb-1 font-semibold">What this step does</h3><p>{descriptions[event.node_id]}</p></div>
        <section aria-label="Current state of both graphs" className="space-y-5 rounded-lg border p-3"><h2 className="font-semibold">Current state of both graphs</h2><p>The graphs show the state reached at the selected step. Inspect temporary results in the recorded input and output.</p>
          {graph&&<ReasoningGraph data={graph} />}
          {kgData&&<div data-testid="watcher-kg"><h3 className="mb-3 font-semibold">Current knowledge graph: {kgData.nodes.length} nodes</h3><KnowledgeGraphViewer data={kgData} /></div>}
        </section>
        {notes.map((n,i)=><p key={i} className="rounded border-2 border-amber-400 bg-amber-50 p-4 text-amber-950"><strong>Review notes</strong><br/>{n.message}</p>)}
        {event.node_id==="A"&&<div aria-label="Watcher selection fields" className="space-y-3 rounded border p-3"><h3 className="font-semibold">Selected and loaded data</h3>{Object.entries(selectionFields).map(([name,meaning])=><div key={name}><button aria-label={`Inspect field ${name}`} className="font-semibold text-blue-700 underline" onClick={()=>setField(name)}>{name} · {labels[name]}</button><p className="mt-1 text-sm">{meaning}</p></div>)}</div>}
        {event.node_id==="V"&&<div aria-label="Watcher result fields" className="space-y-3 rounded border p-3"><h3 className="font-semibold">How this output is used</h3>{Object.entries(validationFields).map(([name,meaning])=><div key={name}><button aria-label={`Inspect field ${name}`} className="font-semibold text-blue-700 underline" onClick={()=>setField(name)}>{name} · {labels[name]}</button><p className="mt-1 text-sm">{meaning}</p></div>)}</div>}
        {event.node_id==="A"&&<p aria-label="Candidates checked this round" className="rounded bg-amber-50 p-3 text-sm text-amber-950">Current candidates: {(event.output as {candidate_counts:{current:number;previous:number}}).candidate_counts.current} · Previous candidates: {(event.output as {candidate_counts:{current:number;previous:number}}).candidate_counts.previous}</p>}
        {field&&<section ref={fieldPanel} style={{scrollMarginTop:controlsHeight+16}} aria-label="Watcher Recorded field" className="space-y-3 rounded-lg border-2 border-blue-500 bg-blue-50 p-3 dark:bg-blue-950"><div className="flex justify-between gap-2"><h3 className="font-semibold">{field} · {labels[field]}</h3><button className="text-sm underline" onClick={()=>setField(null)}>Close field details</button></div>{matches.length?matches.map(m=><details key={m.path} open><summary>{m.path}</summary><pre className="max-h-72 overflow-auto whitespace-pre-wrap break-words rounded bg-slate-100 p-2 text-xs text-slate-900">{JSON.stringify(m.value,null,2)}</pre></details>):<p>This field was not recorded at this step.</p>}</section>}
        <details><summary>Input: full data</summary><pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-words rounded bg-slate-100 p-3 text-sm text-slate-900">{JSON.stringify(event.input,null,2)}</pre></details>
        <details><summary>Output: full data</summary><pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-words rounded bg-slate-100 p-3 text-sm text-slate-900">{JSON.stringify(event.output,null,2)}</pre></details>
      </section>
    </div>
  </main>;
}
