import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { ReactNode } from "react";
import dagre from "dagre";

function wrapLines(text: string, limit = 44) {
  const lines: string[] = []; let row = "", width = 0;
  for (const char of text) {
    const size = char.charCodeAt(0) > 255 ? 2 : 1;
    if (width + size > limit) { lines.push(row); row = ""; width = 0; }
    row += char; width += size;
  }
  return [...lines, row];
}

// Layout hints change presentation only; all nodes, edges and labels still come from the Wiki.
function layoutMainPath(graph: dagre.graphlib.Graph, path: string[]) {
  if (path.some(id => !graph.hasNode(id))) throw new Error("Unknown node in Wiki main path");
  const bypasses=graph.edges().filter(e=>path.includes(e.v)&&path.includes(e.w)&&
    (path.indexOf(e.w)<=path.indexOf(e.v)||path.indexOf(e.w)>path.indexOf(e.v)+1));
  const center = Math.max(450,285+55*(bypasses.length-1)), side = center+620;
  let top = 24;
  for (const id of path) {
    const node = graph.node(id);
    node.x = center; node.y = top + node.height / 2;
    top += node.height + 72;
  }
  const sideNodes=graph.nodes().filter(id=>!path.includes(id));
  const downwardExits=sideNodes.filter(id=>!(graph.outEdges(id)||[]).length);
  for (const id of sideNodes) {
    const incoming = graph.inEdges(id) || [];
    const anchor = incoming.map(edge => graph.node(edge.v)).sort((a,b)=>b.y-a.y)[0];
    if (!anchor) throw new Error("Side node needs an incoming edge");
    const node=graph.node(id);
    const x=side;
    Object.assign(node, { x, y: anchor.x===x?anchor.y+anchor.height/2+72+node.height/2:anchor.y });
  }
  for(const id of downwardExits){
    if(!graph.hasNode(id)) throw new Error("Unknown downward exit in Wiki diagram");
    graph.node(id).y=graph.node(path[path.length-1]).y;
  }
  // Nested bypasses share an ordering: shorter ranges inside, longer ranges outside.
  const lanes=new Map(bypasses.sort((a,b)=>
    Math.abs(graph.node(a.v).y-graph.node(a.w).y)-Math.abs(graph.node(b.v).y-graph.node(b.w).y))
    .map((edge,index)=>[edge.name,center-260-index*55]));
  let sideReturnLane=0;
  for (const edgeId of graph.edges()) {
    const edge = graph.edge(edgeId), from = graph.node(edgeId.v), to = graph.node(edgeId.w);
    if(downwardExits.includes(edgeId.w)){
      const incoming=graph.inEdges(edgeId.w)!;
      const index=incoming.findIndex(e=>e.name===edgeId.name);
      const port=to.x+(index-(incoming.length-1)/2)*16;
      edge.points=[{x:from.x+from.width/2,y:from.y},{x:port,y:from.y},{x:port,y:to.y-to.height/2}];
      edge.x=from.x+from.width/2+150;edge.y=from.y-12;
      edge.labelLines=wrapLines(edge.label,24);
    }else if (to.x===from.x&&to.x!==center) {
      if(to.y>from.y){
        edge.points=[{x:from.x,y:from.y+from.height/2},{x:to.x,y:to.y-to.height/2}];
        edge.x=from.x+22;edge.y=(from.y+from.height/2+to.y-to.height/2)/2;
      }else{
        const rail=from.x+270;
        edge.points=[{x:from.x+from.width/2,y:from.y},{x:rail,y:from.y},{x:rail,y:to.y},{x:to.x+to.width/2,y:to.y}];
        edge.x=rail+30;edge.y=from.y+24;
      }
      edge.labelLines=wrapLines(edge.label,20);
    } else if (to.x > center) {
      const rail = (from.x+from.width/2+to.x-to.width/2)/2;
      edge.points = [{x:from.x+from.width/2,y:from.y},{x:rail,y:from.y},
        {x:rail,y:to.y},{x:to.x-to.width/2,y:to.y}];
      edge.x = rail; edge.y = from.y - 10;
      edge.labelLines = wrapLines(edge.label, 20);
    } else if (from.x>center) {
      const rail=center+270+sideReturnLane++*65;
      edge.points=[{x:from.x-from.width/2,y:from.y},{x:rail,y:from.y},{x:rail,y:to.y},{x:to.x+to.width/2,y:to.y}];
      edge.x=rail+55;edge.y=from.y+24;
      edge.labelLines=wrapLines(edge.label,20);
    } else if (to.y <= from.y) {
      const rail = lanes.get(edgeId.name)!;
      edge.points = [{x:from.x-from.width/2,y:from.y},{x:rail,y:from.y},
        {x:rail,y:to.y},{x:to.x-to.width/2,y:to.y}];
      edge.x = (rail + from.x-from.width/2)/2; edge.y = from.y + 24;
      edge.labelLines = wrapLines(edge.label, 18);
    } else if (path.includes(edgeId.v) && path.includes(edgeId.w) && path.indexOf(edgeId.w) > path.indexOf(edgeId.v) + 1) {
      // A forward branch that skips steps must go around their nodes.
      const rail = lanes.get(edgeId.name)!;
      edge.points = [{x:from.x-from.width/2,y:from.y},{x:rail,y:from.y},
        {x:rail,y:to.y},{x:to.x-to.width/2,y:to.y}];
      edge.x = (rail + to.x-to.width/2)/2; edge.y = from.y + 28;
      edge.labelLines = wrapLines(edge.label, Math.max(6, Math.floor((to.x-to.width/2-rail-20)/8)));
    } else {
      edge.points = [{x:from.x,y:from.y+from.height/2},{x:to.x,y:to.y-to.height/2}];
      edge.x = center + 22; edge.y = (from.y+from.height/2+to.y-to.height/2)/2;
      edge.labelLines = wrapLines(edge.label, 20);
    }
  }
  graph.setGraph({...graph.graph(),width:Math.max(...graph.nodes().map(id=>graph.node(id).x+graph.node(id).width/2),...graph.edges().flatMap(id=>graph.edge(id).points.map((p:{x:number})=>p.x)))+50,
    height:Math.max(top,...graph.nodes().map(id=>graph.node(id).y+graph.node(id).height/2+24))});
}

// Read the node/edge syntax used by this Wiki diagram; labels and branches stay in the Wiki.
function layout(source: string) {
  const graph = new dagre.graphlib.Graph({ multigraph: true });
  graph.setGraph({ rankdir: "TB", nodesep: 80, ranksep: 55, marginx: 24, marginy: 24 });
  graph.setDefaultEdgeLabel(() => ({}));
  const mainPath = source.match(/%%\s*main-path:\s*([^\n]+)/)?.[1].trim().split(/\s+/);
  for (const line of source.trim().split("\n").slice(1)) {
    if (line.trim().startsWith("%%")) continue;
    for (const match of line.matchAll(/(\w+)(\[|\{)"([^"]+)"(?:\]|\})/g)) {
      const original = match[3].split(/<br\s*\/?\s*>/);
      const lines = original.flatMap(text => wrapLines(text));
      graph.setNode(match[1], { title: original[0], lines, decision: match[2] === "{", width: 380, height: match[2] === "{" ? 82 : lines.length * 24 + 34 });
    }
    const edge = line.match(/^\s*(\w+)(?:\["[^"]+"\]|\{"[^"]+"\})?\s*-->\s*(?:\|([^|]+)\|\s*)?(\w+)/);
    if (!edge) throw new Error(`Unsupported Wiki flowchart line: ${line}`);
    graph.setEdge(edge[1], edge[3], { label: edge[2] || "", width: edge[2] ? 130 : 0, height: edge[2] ? 22 : 0 }, String(graph.edgeCount()));
  }
  if (mainPath) layoutMainPath(graph, mainPath); else dagre.layout(graph);
  return graph;
}

export default function WikiFlowchart({ source, active = [], branch, onSelect, onSelectField, fieldNames = [], toolbarHost, controlsHost, navigation, help, title = "Initialization workflow", readableByDefault = false }: { source: string; active?: string[]; branch?: "U" | "B"; onSelect?: (id: string) => void; onSelectField?: (id: string, field: string) => void; fieldNames?: string[]; toolbarHost?: HTMLElement | null; controlsHost?: HTMLElement | null; navigation?: ReactNode; help?: ReactNode; title?: string; readableByDefault?: boolean }) {
  const graph = useMemo(() => layout(source), [source]);
  const container = useRef<HTMLDivElement>(null);
  const selected = active[0];
  const [zoom, setZoom] = useState(100);
  const [readable, setReadable] = useState(readableByDefault);
  const changeZoom = (delta: number) => setZoom(value => Math.min(300, Math.max(50, value + delta)));
  useEffect(() => {
    const viewport = container.current;
    if (!viewport) return;
    const wheel = (event: WheelEvent) => {
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault();
      if (event.deltaY !== 0) changeZoom(event.deltaY < 0 ? 25 : -25);
    };
    viewport.addEventListener("wheel", wheel, { passive: false });
    return () => viewport.removeEventListener("wheel", wheel);
  }, []);
  useEffect(() => {
    if (!selected) return;
    const viewport = container.current;
    const node = viewport?.querySelector(`[data-flow-node="${selected}"]`);
    if (viewport && node) {
      const bounds = node.getBoundingClientRect(), parent = viewport.getBoundingClientRect();
      viewport.scrollTop += bounds.top - parent.top - viewport.clientHeight / 2 + bounds.height / 2;
      viewport.scrollLeft += bounds.left - parent.left - viewport.clientWidth / 2 + bounds.width / 2;
    }
  }, [selected, zoom, readable]);
  const actions=<div className="flex flex-wrap items-center justify-between gap-3">
    {navigation}
    <div role="group" aria-label="Workflow zoom" className="flex flex-wrap items-center gap-2 text-sm">
      <button type="button" aria-label="Zoom out of the workflow" disabled={zoom === 50} onClick={() => changeZoom(-25)} className="rounded border px-3 py-1 disabled:opacity-40">−</button>
      <output aria-label="Workflow zoom level" className="min-w-12 text-center">{zoom}%</output>
      <button type="button" aria-label="Zoom into the workflow" disabled={zoom === 300} onClick={() => changeZoom(25)} className="rounded border px-3 py-1 disabled:opacity-40">+</button>
      <button type="button" onClick={() => { setReadable(false); setZoom(100); }} className="rounded border px-3 py-1">Fit width</button>
      <button type="button" onClick={() => { setReadable(true); setZoom(100); }} className="rounded border px-3 py-1">{onSelect?"Focus on the current step":"Readable text"}</button>
    </div>
  </div>;
  const toolbar=<div className="space-y-3">
    <div><h2 className="font-semibold">{title}</h2><p className="mt-1 text-sm text-slate-500">{onSelect?'The current step is blue. Scroll to explore, or use Focus for readable text and Fit width for the full diagram.':'Scroll to explore. Use Readable text for detail and Fit width for the full diagram.'} Hold Ctrl or Command while scrolling to zoom.</p></div>
    {help}
    {controlsHost===undefined?actions:null}
  </div>;
  return <div className="space-y-3">
    {toolbarHost===undefined?toolbar:toolbarHost?createPortal(toolbar,toolbarHost):null}
    {controlsHost?createPortal(actions,controlsHost):null}
    <div ref={container} className="max-h-[70vh] overflow-auto rounded-xl border bg-white dark:border-slate-700 dark:bg-slate-900" data-testid="wiki-flowchart">
      <svg viewBox={`0 0 ${graph.graph().width} ${graph.graph().height}`} className="block h-auto max-w-none" style={{ width: readable ? `${graph.graph().width! * zoom / 100}px` : `${zoom}%` }} role="group" aria-label={title}>
        <defs><marker id="wiki-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="context-stroke" /></marker></defs>
        {graph.edges().map(e => {
          const edge = graph.edge(e);
          const isBranch = e.v === "Q" && e.w === branch;
          const failure = e.w === "X";
          return <g key={e.name} data-flow-edge={`${e.v}-${e.w}`}><path d={edge.points.map((p: { x: number; y: number }, i: number) => `${i ? "L" : "M"} ${p.x} ${p.y}`).join(" ")} fill="none" stroke={isBranch ? "#2563eb" : failure ? "#d6a0a0" : "#94a3b8"} strokeDasharray={failure?"5 5":undefined} strokeWidth={isBranch ? 3 : failure ? 1 : 1.5} markerEnd="url(#wiki-arrow)" />{edge.label && <text x={edge.x} y={edge.y} textAnchor="middle" className={`${failure?"fill-red-400":"fill-slate-600 dark:fill-slate-300"} text-[13px]`}>{(edge.labelLines||[edge.label]).map((line:string,i:number)=><tspan key={i} x={edge.x} dy={i?18:0}>{line}</tspan>)}</text>}</g>;
        })}
        {graph.nodes().map(id => {
          const node = graph.node(id) as dagre.Node & { title: string; lines: string[]; decision: boolean }, current = active.includes(id);
          const classes = current ? "fill-blue-100 stroke-blue-600 dark:fill-blue-950" : id === "X" ? "fill-red-50 stroke-red-300 dark:fill-red-950" : "fill-slate-50 stroke-slate-300 dark:fill-slate-800 dark:stroke-slate-600";
          return <g key={id} data-flow-node={id} aria-current={current ? "step" : undefined} role={onSelect?"button":"group"} tabIndex={onSelect&&id!=="X"?0:undefined} aria-label={node.title} onClick={onSelect?() => onSelect(id):undefined} onKeyDown={onSelect?e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(id); } }:undefined} className={onSelect&&id!=="X"?"cursor-pointer":""}>
            {node.decision ? <polygon points={`${node.x},${node.y-node.height/2} ${node.x+node.width/2},${node.y} ${node.x},${node.y+node.height/2} ${node.x-node.width/2},${node.y}`} className={classes} strokeWidth={current ? 3 : 1.5} /> : <rect x={node.x-node.width/2} y={node.y-node.height/2} width={node.width} height={node.height} rx="12" className={classes} strokeWidth={current ? 3 : 1.5} />}
            <text x={node.x} y={node.y-(node.lines.length-1)*12+5} textAnchor="middle" className={`text-[15px] ${current ? "fill-blue-900 font-semibold dark:fill-blue-100" : "fill-slate-900 dark:fill-slate-100"}`}>{node.lines.map((text: string, i: number) => <tspan key={i} x={node.x} dy={i ? 24 : 0}>{onSelectField ? text.split(/([a-z][a-z0-9_]*\b)/g).map((part,j)=>fieldNames.includes(part)?<tspan key={j} role="button" tabIndex={0} aria-label={`Inspect field ${part}`} className="cursor-pointer underline decoration-dotted" onClick={e=>{e.stopPropagation();onSelectField(id,part);}} onKeyDown={e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();e.stopPropagation();onSelectField(id,part);}}}>{part}</tspan>:part) : text}</tspan>)}</text>
          </g>;
        })}
      </svg>
    </div>
  </div>;
}
