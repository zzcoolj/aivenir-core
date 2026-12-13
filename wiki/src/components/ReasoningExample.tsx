import { useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";
import WikiFlowchart from "./WikiFlowchart";
import ReasoningGraph, {type EventGraph} from "./ReasoningGraph";
import KnowledgeGraphViewer from "./KnowledgeGraphViewer";
import {parseKnowledgeGraph} from "@aivenir/knowledge-graph";

type Review={event_id:string; severity:string; field:string; detail:string};
type Event={id:string;node_id:string;title:string;phase:string;input:unknown;output:unknown;status:string;error?:string;judgment?:unknown;parent_id?:string|null;started_at?:string;finished_at?:string;graph_state?:EventGraph;graph_state_saved?:boolean};
export type ReasoningRecording={status:string;recorded_at:string;code_revision:string;prompt_version:string;initialization:unknown;
  initialization_unchanged?:boolean;recording_note:string;baseline:{recorded_at:string;prompt_version:string;initialization_sha256:string};
  events:Event[];model_calls:{event_id:string;requested_model:string;input:unknown;output?:{reported_cost_usd:number|null;model:string;content:string}}[];
  review_notes:Review[];snapshots:EventGraph[]};
function Json({value}:{value:unknown}){return <pre className="max-h-[620px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-100 p-4 text-xs leading-6 dark:bg-slate-950">{JSON.stringify(value,null,2)}</pre>}
const fieldLabels:Record<string,string>={
  unverified_events:"Pending from previous rounds",linear_input:"Initialization",reasoning_basis:"Saved reasoning basis",brief:"Brief",knowledge_graph:"Knowledge graph",fact_kg:"Actors and supporting knowledge",evidence:"Evidence",source_dates:"Source dates",uncertainties:"Inquiries with IDs",step_window:"Check window",initial_node:"Starting state",confirmed_events:"Confirmed events",resolved_events:"Resolved events",max_candidates:"Candidate limit",summary:"Starting summary",observations:"Starting observations",gap_ids:"Inquiry IDs",candidates:"Candidates",coexistence:"Coexistence",limitation:"Limitations"};
const fieldDescriptions:Record<string,string>={
  unverified_events:"Pending candidates from previous rounds. Keep them available for later verification.",
  linear_input:"Saved brief, knowledge graph, and inquiries. The first round starts from these inputs.",
  reasoning_basis:"Saved evidence projection and inquiries. Watcher updates it after reviewing new evidence.",
  brief:"The confirmed question, scope, dates, and check interval.",
  knowledge_graph:"Saved knowledge and evidence. Starting the reasoning graph leaves the initialization intact.",
  fact_kg:"Actors and assertions available to the reasoning service. fact_ids must refer to assertions.",
  evidence:"Source metadata and reviewed excerpts. Evidence nodes in the saved graph carry the full text.",
  source_dates:"Source titles and publication dates. Facts have separate effective dates.",
  uncertainties:"Stable IDs and current inquiry status. Observations and candidates reference relevant IDs.",
  step_window:"Program-calculated check dates within the forecast horizon.",
  initial_node:"Validated summary, observations, and inquiry IDs for the starting state.",
  confirmed_events:"Observed actions used in later rounds. Their previously predicted effects still need evidence.",
  resolved_events:"Observed or excluded events and their recorded outcomes.",
  max_candidates:"The project setting capped at three.",
  summary:"The model's summary of the reasoning baseline.",
  observations:"Starting observations with supporting assertion IDs.",
  gap_ids:"IDs in the uncertainties list that matter to an observation or candidate.",
  candidates:"Proposed actions with conditions, effects, citations, assumptions, and indicators.",
  coexistence:"Pairwise relations between candidates. Only explicit mutual exclusion can justify pruning.",
  limitation:"The limits described by the model for this round.",
};
const stepDescriptions:Record<string,string>={
  A:"Build and save the basis for using the initialization in the reasoning graph.",
  C:"Generate the starting summary and observations. Keep inquiry IDs.",
  V:"Check the format and references. Create the initial node in memory before saving.",
  I:"Read the saved basis and event history, calculate the dates, and set the candidate limit.",
  D:"Generate up to three candidates, with conditions and pairwise relations.",
  E:"Check format, duplicate IDs, references, dates, and coverage of candidate pairs.",
  J:"Review one candidate at a time. Only accepted candidates can enter the saved graph.",
  P:"Review each pair of accepted events. Keep the relation or set it to unknown.",
  F:"Reload the saved graph and inspect the first accepted events. The initialization (and its KG) remains available.",
};
type FieldMatch={path:string;value:unknown;note?:string};
function findField(value:unknown,field:string,path:string):FieldMatch|null{
  if(!value||typeof value!=="object")return null;
  if(!Array.isArray(value)&&Object.hasOwn(value,field))return {path:`${path}.${field}`,value:(value as Record<string,unknown>)[field]};
  for(const [key,child] of Object.entries(value)){const found=findField(child,field,Array.isArray(value)?`${path}[${key}]`:`${path}.${key}`);if(found)return found;}
  return null;
}
function recordedField(events:Event[],index:number,field:string):FieldMatch[]{
  const event=events[index];
  if(field==="linear_input"&&event.node_id==="A"){
    const args=(event.input as {args?:unknown[]})?.args;
    if(args?.[0])return [{path:"input.args[0]",value:args[0],note:"The initialization supplied as positional argument args[0]."}];
  }
  if(field==="reasoning_basis"&&event.node_id==="A"&&event.output)
    return [{path:"output",value:event.output,note:"The reasoning basis saved on the starting node."}];
  if(field==="initial_node"&&["C","V"].includes(event.node_id)&&event.output&&typeof event.output==="object"&&"observations" in event.output)
    return [{path:"output",value:event.output,note:"The starting state is later supplied as initial_node."}];
  const matches=[findField(event.input,field,"input"),findField(event.output,field,"output")].filter((v):v is FieldMatch=>v!==null);
  return matches;
}
function stepOptions(events:Event[]){
  let round=0;
  return events.map((event,index)=>{
    if(event.node_id==="D")round++;
    const input=event.input as {payload?:{step_window?:{start:string;end:string}};state?:{candidate?:{id:string};proposal?:{first:string;second:string};step_window?:{start:string;end:string}}};
    const output=event.output as {step_window?:{start:string;end:string}} | null;
    const window=input.payload?.step_window||input.state?.step_window||output?.step_window;
    const displayRound=event.node_id==="I"?round+1:round;
    const context=[displayRound?`Round ${displayRound}`:"Build starting node"];
    if(window)context.push(`${window.start} to ${window.end}`);
    if(input.state?.candidate)context.push(`Candidate ${input.state.candidate.id}`);
    if(input.state?.proposal)context.push(`${input.state.proposal.first} / ${input.state.proposal.second}`);
    return {value:String(index),label:`${index+1}. ${event.title} · ${context.join(" · ")}`};
  });
}
export default function ReasoningExample({diagram,recording}:{diagram:string;recording:ReasoningRecording}) {
  const [index,setIndex]=useState(0);
  const [toolbarHost,setToolbarHost]=useState<HTMLDivElement|null>(null);
  const [controlsHost,setControlsHost]=useState<HTMLDivElement|null>(null);
  const [controlsHeight,setControlsHeight]=useState(0);
  useEffect(()=>{
    if(!controlsHost)return;
    const resize=new ResizeObserver(()=>setControlsHeight(controlsHost.getBoundingClientRect().height));
    resize.observe(controlsHost);
    return ()=>resize.disconnect();
  },[controlsHost]);
  const [field,setField]=useState<{eventId:string;name:string;matches:FieldMatch[]}|null>(null);
  const fieldPanel=useRef<HTMLElement>(null);
  useEffect(()=>{if(field)fieldPanel.current?.scrollIntoView({block:"nearest",behavior:"smooth"});},[field]);
  const event=recording.events[index];
  const reviews=recording.review_notes.filter(r=>r.event_id===event.id);
  const calls=recording.model_calls.filter(c=>c.event_id===event.id);
  const outer=["G","H"].includes(event.node_id);
  const children=recording.events.filter(e=>e.parent_id===event.id);
  // Use only a snapshot already reached in the replay, never an outer call's future result.
  const graphEvent=recording.events.slice(0,index+1).reverse().find(e=>e.status==="succeeded"&&(e.node_id==="F"||e.graph_state));
  const graph=graphEvent?.graph_state||(graphEvent?.output as EventGraph|undefined);
  const graphSaved=graphEvent?.node_id==="F"||graphEvent?.graph_state_saved===true;
  const controls=<div className="flex items-center gap-3"><button disabled={index===0} onClick={()=>setIndex(i=>i-1)} className="rounded border px-4 py-2 disabled:opacity-40">Previous</button><span className="text-sm">{index+1} / {recording.events.length}</span><button disabled={index===recording.events.length-1} onClick={()=>setIndex(i=>i+1)} className="rounded bg-blue-600 px-4 py-2 text-white disabled:opacity-40">Next</button></div>;
  const navigation=<div className="flex min-w-0 flex-wrap items-center gap-3">{controls}<label className="flex min-w-0 items-center gap-2 text-sm">Go to step<select aria-label="Go to replay step" value={index} onChange={e=>setIndex(Number(e.target.value))} className="w-60 max-w-full rounded border bg-white p-2 dark:bg-slate-900">{stepOptions(recording.events).map(option=><option key={option.value} value={option.value}>{option.label}</option>)}</select></label></div>;
  function selectNode(id:string){const next=recording.events.findIndex((e,i)=>i>index&&e.node_id===id);const first=recording.events.findIndex(e=>e.node_id===id);if(next!==-1)setIndex(next);else if(first!==-1)setIndex(first);}
  function selectField(id:string,name:string){
    const target=recording.events.map((e,i)=>({e,i})).filter(({e})=>e.node_id===id).sort((a,b)=>Math.abs(a.i-index)-Math.abs(b.i-index)||a.i-b.i)[0]?.i;
    if(target===undefined)return;
    setIndex(target);setField({eventId:recording.events[target].id,name,matches:recordedField(recording.events,target,name)});
  }
  function download(){const url=URL.createObjectURL(new Blob([JSON.stringify(recording,null,2)],{type:"application/json"}));const a=document.createElement("a");a.href=url;a.download="linear-reasoning-example.json";a.click();URL.revokeObjectURL(url);}
  const costs=recording.model_calls.map(c=>c.output?.reported_cost_usd);
  return <main className="replay-page space-y-5 text-slate-900 dark:text-slate-100" style={{"--replay-controls-height":`${controlsHeight}px`} as CSSProperties}>
    <header className="space-y-3"><h1 className="text-2xl font-semibold">First-round replay: Atlas release</h1>
      <p>Reuses <a href="#/linear/initialization-example" className="text-blue-600 underline">the initialization replay</a> through the actual API. Mock responses drive the starting node, first round, and save.</p>
      <div className="flex flex-wrap gap-3 text-sm"><span>Recorded: {recording.recorded_at}</span><span>Prompt: {recording.prompt_version}</span><span>Source: {recording.code_revision.startsWith('source-sha256:') ? recording.code_revision.slice(0, 22) : recording.code_revision.slice(0, 8)}</span><span>Model responses: {recording.model_calls.length}</span><span>Recorded model cost: ${costs.reduce<number>((sum,cost)=>sum+(cost??0),0).toFixed(5)}{costs.some(c=>c==null)?" (some costs unavailable)":""}</span><button onClick={download} className="text-blue-600 underline">Download recording</button></div>
      <p className="text-sm text-slate-500">Initialization recorded: {recording.baseline.recorded_at} · Initialization prompt: {recording.baseline.prompt_version} · Isolated in-memory database. Replay controls only read the log.</p>
      <p className="text-sm">This replay covers the first round. See the <a className="text-blue-600 underline" href="#/linear/watcher-example">Watcher replay</a> for later evidence and graph updates.</p>
    </header>
    <div className="replay-help">
      <div ref={setToolbarHost}/>
    </div>
    <div ref={setControlsHost} role="region" aria-label="Replay controls" className="replay-controls"/>
    <div className="replay-columns">
      <div className="replay-diagram"><WikiFlowchart source={diagram} active={[event.node_id]} onSelect={selectNode} onSelectField={selectField} fieldNames={Object.keys(fieldLabels)} toolbarHost={toolbarHost} controlsHost={controlsHost} navigation={navigation} help={<p className="text-sm text-slate-500">Select an underlined field to inspect its path and value. Select a node to see its next recorded execution.</p>} title="Linear reasoning workflow" readableByDefault />
      </div>
      <section aria-live="polite" className="replay-detail space-y-4">
        <h2 className="text-xl font-semibold">{event.title}</h2><p className="text-sm">{event.id} · {event.status==="succeeded"?"Succeeded":event.status==="failed"?"Failed":"Running"}</p>
        {stepDescriptions[event.node_id]&&<div aria-label="What this step does" className="replay-step-description"><h3 className="mb-1 font-semibold">What this step does</h3><p>{stepDescriptions[event.node_id]}</p></div>}
        <div className="space-y-3 rounded-lg border p-3" aria-label="Current reasoning graph">
          {graph?<><p className="text-xs text-slate-500">{graphSaved?`Most recent saved snapshot: ${graphEvent!.id}。${event.node_id!=="F"?"The viewer keeps that snapshot until another one is recorded.":"The graph matches the saved result."}`:`Starting node created, save pending: ${graphEvent!.id}. The first save includes candidates that pass review.`}</p><ReasoningGraph data={graph} saved={graphSaved}/></>:<><h3 className="font-semibold">Recorded event graph</h3><p className="text-sm text-slate-500">The starting node appears here after validation creates it.</p></>}
        </div>
        {field&&field.eventId===event.id&&<aside ref={fieldPanel} style={{scrollMarginTop:controlsHeight+16}} aria-label="Recorded field" className="space-y-3 rounded-lg border-2 border-blue-500 bg-blue-50 p-3 dark:bg-blue-950"><div className="flex items-center justify-between gap-2"><h3 className="font-semibold">{field.name} · {fieldLabels[field.name]}</h3><button onClick={()=>setField(null)} className="text-sm underline">Close field details</button></div><p className="text-sm leading-6">{fieldDescriptions[field.name]}</p>{field.matches.length?field.matches.map(match=><div key={match.path}><p className="break-all font-mono text-sm">{match.path}</p>{match.note&&<p className="my-2 text-sm">{match.note}</p>}<Json value={match.value}/></div>):<p className="text-sm">This step does not record that field. Inspect the complete input and output below.</p>}</aside>}
        {reviews.length>0&&<aside aria-label="Review notes" className="space-y-3 rounded-lg border-2 border-amber-400 bg-amber-50 p-4 text-slate-900 dark:bg-amber-950 dark:text-amber-50"><h3 className="font-semibold">Review notes</h3>{reviews.map(r=><div key={r.field}><p><strong>{r.severity}</strong> · <code>{r.field}</code></p><p className="mt-1 text-sm leading-6">{r.detail}</p></div>)}</aside>}
        {(outer||children.length>0)&&<aside className="space-y-2 rounded border p-3 text-sm"><p>This call returns after its nested steps complete. The replay lists calls in start order.</p><div className="flex flex-wrap gap-2">{children.map(child=><button key={child.id} onClick={()=>setIndex(recording.events.indexOf(child))} className="rounded border px-2 py-1">{child.id} · {child.title}</button>)}</div></aside>}
        <details><summary className="font-semibold">Input: expand full data</summary><Json value={event.input}/></details>
        <div><h3 className="mb-2 font-semibold">{outer||children.length?"Completed response":"Output: recorded data"}</h3>{outer||children.length?<details><summary>Expand response</summary><Json value={event.output}/></details>:<Json value={event.output}/>}{event.error&&<p className="mt-2 break-all text-red-700">{event.error}</p>}</div>
        {event.judgment!=null&&<details><summary>Raw judgment</summary><Json value={event.judgment}/></details>}
        {calls.length>0&&<details><summary>Model requests, responses, and costs</summary><Json value={calls}/></details>}
      </section>
    </div>
    <details><summary>Original initialization graph</summary><p className="my-3 text-sm">Initialization after save and reload: {recording.initialization_unchanged===true?"Unchanged":recording.initialization_unchanged===false?"Changed":"Final reload unavailable"}. Predictions are recorded in the reasoning graph.</p><KnowledgeGraphViewer data={parseKnowledgeGraph(recording.initialization)}/></details>
    <details><summary>About the recording</summary><p className="mt-3 text-sm">{recording.recording_note}</p></details>
  </main>;
}
