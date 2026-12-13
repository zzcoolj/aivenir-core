import { useMemo, useState } from "react";
import dagre from "dagre";

export type EventNode = { id: string; label: string; node_type?: string; description?: string; reasoning_step: number; reality_status: string; extra_data?: unknown; actual_outcome?: string | null; actual_time?: string|null; predicted_time?:string|null };
export type EventGraph = { current_step: number; nodes: EventNode[]; edges: { id: string; source_id: string; target_id: string }[]; frontier_node_ids: string[] };
function needsVerification(node:EventNode) {
  const extra=node.extra_data as {event_semantics?:string;watcher_validation?:{outcome?:string}}|undefined;
  return node.reality_status==="pending"&&extra?.event_semantics==="kg-coexisting-events-v1"&&extra?.watcher_validation?.outcome==="unknown";
}
const statuses: Record<string,string> = {pending:"Pending",happened:"Marked as observed",excluded:"Excluded"};
function statusLabel(node:EventNode) {
  const outcome=(node.extra_data as {watcher_validation?:{outcome?:string}}|undefined)?.watcher_validation?.outcome;
  return ({confirmed:"Confirmed",modified:"Modified",rejected:"Rejected",unknown:"Unverified"} as Record<string,string>)[outcome||""]||statuses[node.reality_status]||node.reality_status;
}
function lines(text: string) {
  const rows: string[]=[];
  let row="",width=0;
  for (const char of text) {
    const size=char.charCodeAt(0)>255?2:1;
    if(width+size>38){rows.push(row);row="";width=0;}
    row+=char;width+=size;
  }
  rows.push(row);
  return rows.length>4?[...rows.slice(0,3),rows[3].slice(0,-1)+"…"]:rows;
}
export default function ReasoningGraph({data,saved=true}:{data:EventGraph;saved?:boolean}) {
  const [selectedId,setSelectedId]=useState<string|null>(null);
  const selected=data.nodes.find(n=>n.id===selectedId);
  const [zoom,setZoom]=useState(100);
  const [fit,setFit]=useState(false);
  const extra=selected?.extra_data as Record<string,unknown>|undefined;
  const initial=extra?.initial_state as Record<string,unknown>|undefined;
  const graph=useMemo(()=>{
    const g=new dagre.graphlib.Graph();
    g.setGraph({rankdir:"LR",nodesep:30,ranksep:60,marginx:15,marginy:15});
    g.setDefaultEdgeLabel(()=>({}));
    for(const n of data.nodes)g.setNode(n.id,{width:310,height:150,lines:lines(n.label)});
    for(const e of data.edges)g.setEdge(e.source_id,e.target_id);
    dagre.layout(g);return g;
  },[data]);
  return <section aria-label="Reasoning graph at this step" className="space-y-3">
    <h3 className="font-semibold">{data.current_step===0?"Reasoning graph: starting node created":"Reasoning graph: round "+data.current_step+""}{!saved?" (unsaved)":""}</h3>
    <p className="text-sm">The graph shows the starting node and candidate events. Their current status: {saved?"saved":"created but unsaved"}. Select a node to inspect it.</p>
    <div className="flex flex-wrap items-center gap-2 text-xs"><span className="rounded bg-emerald-50 px-2 py-1 text-emerald-900">Green: marked as observed</span><span className="rounded bg-blue-50 px-2 py-1 text-blue-900">Blue: pending</span><span className="rounded bg-slate-100 px-2 py-1 text-slate-700">Gray: excluded</span></div>
    <p className="text-xs text-slate-500">The starting node marks the reasoning baseline. Inspect other nodes to see their verification results and evidence.</p>
    <div role="group" aria-label="Event graph zoom" className="flex flex-wrap items-center gap-2 text-sm"><button aria-label="Zoom out of the event graph" disabled={zoom===50} onClick={()=>setZoom(z=>Math.max(50,z-25))} className="rounded border px-2 py-1 disabled:opacity-40">−</button><span>{zoom}%</span><button aria-label="Zoom into the event graph" disabled={zoom===300} onClick={()=>setZoom(z=>Math.min(300,z+25))} className="rounded border px-2 py-1 disabled:opacity-40">+</button><button onClick={()=>{setFit(true);setZoom(100);}} className="rounded border px-2 py-1">Fit event graph</button><button onClick={()=>{setFit(false);setZoom(100);}} className="rounded border px-2 py-1">Readable text</button></div>
    <div className="max-h-96 overflow-auto rounded border" data-testid="reasoning-graph" data-node-count={data.nodes.length}>
      <svg viewBox={`0 0 ${graph.graph().width} ${graph.graph().height}`} style={{width:fit?`${zoom}%`:`${graph.graph().width!*zoom/100}px`}} className="block h-auto max-w-none" role="group" aria-label={saved?"Saved event graph":"Unsaved starting graph"}>
        <defs><marker id="reasoning-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="#94a3b8" /></marker></defs>
        {graph.edges().map(e=><path key={`${e.v}:${e.w}`} d={graph.edge(e).points.map((p:{x:number;y:number},i:number)=>`${i?"L":"M"} ${p.x} ${p.y}`).join(" ")} stroke="#94a3b8" fill="none" markerEnd="url(#reasoning-arrow)" />)}
        {data.nodes.map(n=>{const pos=graph.node(n.id) as dagre.Node & {lines:string[]};return <g key={n.id} data-event-id={n.id} role="button" tabIndex={0} aria-label={`Inspect event ${n.label}`} onClick={()=>setSelectedId(n.id)} onKeyDown={e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();setSelectedId(n.id);}}} className="cursor-pointer">
          <rect x={pos.x-155} y={pos.y-75} width={310} height={150} rx={10} fill={n.reality_status==="pending"?"#eff6ff":n.reality_status==="excluded"?"#f1f5f9":"#ecfdf5"} stroke={selected?.id===n.id?"#2563eb":"#94a3b8"} strokeWidth={selected?.id===n.id?3:1} />
          <text x={pos.x-140} y={pos.y-52} fill="#475569" fontSize={12}>{n.node_type==="initial"?"Starting point":`Round ${n.reasoning_step}`} · {statusLabel(n)}</text>
          {needsVerification(n)&&<text x={pos.x-140} y={pos.y+62} fill="#92400e" fontSize={12} data-testid="pending-verification-badge">Needs another check</text>}
          <text x={pos.x} y={pos.y-25} textAnchor="middle" fill="#172033" fontSize={14}>{pos.lines.map((line:string,i:number)=><tspan key={i} x={pos.x} dy={i?23:0}>{line}</tspan>)}</text>
        </g>})}
      </svg>
    </div>
    {selected?<div aria-label="Event details" className="space-y-3 rounded border border-blue-400 p-3 text-sm">
      <div className="flex items-start justify-between gap-2"><h4 className="font-semibold">{selected.node_type==="initial"?"Starting node":"Candidate event"}</h4><button onClick={()=>setSelectedId(null)} className="shrink-0 underline">Close event details</button></div>
      {needsVerification(selected)&&<p className="rounded bg-amber-50 p-2 text-amber-950">Evidence is insufficient. A later check can revisit this prediction. It stays outside the knowledge graph.</p>}
      <p>{selected.label}</p><p className="text-xs text-slate-500">{statusLabel(selected)} · {selected.node_type==="initial"?"Reasoning baseline":`Round ${selected.reasoning_step}`} · ID {selected.id}</p>
      {selected.node_type==="initial"?<><p>The starting node stores the initialization summary, observations, inquiry IDs, and saved reasoning basis.</p><p>{String(initial?.summary||selected.description||"")}</p>{initial?.observations!=null&&<div><h5 className="font-semibold">Starting observations · observations</h5><pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all text-xs">{JSON.stringify(initial.observations,null,2)}</pre></div>}</>:<>
        {extra?.window_start===null&&extra?.window_end===null&&<p>The predicted date is unknown. The next check date only schedules a review.</p>}
        <p>A candidate describes a possible action. Its assumptions and expected effects still need evidence even if the action occurs.</p>
        {selected.actual_outcome&&<div className="rounded bg-purple-50 p-2 text-purple-950"><strong>Recorded outcome · actual_outcome</strong><p>{selected.actual_outcome}</p></div>}
        {!!extra?.watcher_validation&&<div className="rounded border p-3"><h5 className="font-semibold">Reality check · watcher_validation</h5><pre className="max-h-56 overflow-auto whitespace-pre-wrap break-all text-xs">{JSON.stringify(extra.watcher_validation,null,2)}</pre></div>}
        {selected.actual_time&&<p>Recorded date · actual_time: {selected.actual_time}</p>}
        {extra&&[["Next check date","next_check_date"],["Last successful check","last_checked_date"],["Prediction start","window_start"],["Prediction end","window_end"],["Conditions","conditions"],["Possible effects","state_changes"],["Supporting fact IDs","fact_ids"],["Additional assumptions","assumptions"],["Inquiry IDs","gap_ids"],["Indicators","indicators"]].map(([label,key])=>extra[key]!=null&&<div key={key}><h5 className="font-semibold">{label} · {key}</h5><pre className="max-h-48 overflow-auto whitespace-pre-wrap break-all text-xs">{JSON.stringify(extra[key],null,2)}</pre></div>)}
      </>}
      <details><summary>Full node data</summary><pre className="max-h-96 overflow-auto whitespace-pre-wrap break-all text-xs">{JSON.stringify(selected,null,2)}</pre></details>
    </div>:<p className="text-xs text-slate-500">Select a node to inspect its data.</p>}
  </section>;
}
