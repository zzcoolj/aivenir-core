"use client";

import { useMemo, useState } from "react";
import { ReactFlow, Background, Controls, MarkerType } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import type { ForecastState, ScenarioGraph } from "./types";
import KnowledgeLink from "./KnowledgeLink";

export default function ScenarioViewer({ graph, state }: { graph: ScenarioGraph; state: ForecastState }) {
  const [selected, setSelected] = useState("root");
  const { nodes, edges } = useMemo(() => {
    const baseStyle = { width: 320, fontSize: 16, lineHeight: 1.6, padding: 16 };
    const nodes = [{ id: "root", position: { x: 210, y: 0 }, data: { label: "· Relevant knowledge that has been stored" },
      style: { ...baseStyle, background: "#eff6ff", color: "#172554", border: "2px solid #3b82f6" } }];
    const edges = [];
    for (const [p, path] of graph.paths.entries()) {
      for (const [s, step] of path.steps.entries()) {
        const id = `${p}-${s}`;
        nodes.push({ id, position: { x: graph.paths.length === 1 ? 210 : p * 420, y: 180 + s * 270 },
          data: { label: step.event }, style: { ...baseStyle, background: "#fff", color: "#0f172a", border: "2px dashed #64748b" } });
        edges.push({ id: `to-${id}`, source: s === 0 ? "root" : `${p}-${s - 1}`, target: id,
          label: s === 0 ? `Possible route ${p + 1}` : "If the previous step occurs and conditions are established",
          style: { stroke: "#64748b", strokeWidth: 2 }, labelStyle: { fill: "#334155", fontSize: 14 },
          markerEnd: { type: MarkerType.ArrowClosed }, type: "smoothstep" });
      }
    }
    return { nodes, edges };
  }, [graph]);
  const [p, s] = selected.split("-").map(Number);
  const path = graph.paths[p];
  const step = path?.steps[s];
  return <section className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-700 dark:bg-slate-900">
    <h2 className="text-xl font-semibold">Scenario map . Possible course of development</h2>
    <p className="my-3 text-sm text-slate-600 dark:text-slate-300">The dotted frames are speculative; the connection indicates conditional follow-up, not necessarily. This presentation {graph.paths.length} . You can scale, drag and click on the node to see the full description below the figure.</p>
    <div className="space-y-4">
      <div className="h-[680px] min-w-0 rounded-lg border bg-slate-50" aria-label="Scenario road map">
        <ReactFlow nodes={nodes.map(node => ({ ...node, selected: selected === node.id }))} edges={edges} fitView fitViewOptions={{ padding: 0.12 }} minZoom={0.3} maxZoom={1.8} colorMode="light"
          nodesConnectable={false} nodesDraggable={false} elementsSelectable
          onNodeClick={(_, node) => setSelected(node.id)}>
          <Background /><Controls showInteractive={false} style={{ color: "#0f172a" }} />
        </ReactFlow>
      </div>
      <div id="scenario-details" tabIndex={-1} className="min-w-0 scroll-mt-4 space-y-3 rounded-lg bg-slate-50 p-4 text-slate-900 dark:bg-slate-800 dark:text-slate-100" aria-live="polite">
        {selected === "root" || !step ? <><h3 className="font-semibold">What information does the promotion start with?</h3><p className="text-sm">Below are the saved information from KG for reference when generating subsequent scenarios. Click the number to view the original text and source.</p>{state.knowledge_graph.facts.map(f => <p key={f.id} className="text-sm"><KnowledgeLink id={f.id} /> · {f.statement}</p>)}{!state.knowledge_graph.facts.length && <p>No reviewed knowledge, only source material.</p>}</> : <>
          <h3 className="font-semibold">{path.title}</h3><p>{step.event}</p>
          <h4 className="font-semibold">Under what circumstances could such a step occur?</h4><p>{step.condition}</p>
          <h4 className="font-semibold">Why consider this route?</h4><p>{path.explanation}</p>
          <h4 className="font-semibold">What's the theory?</h4><p>{path.conjecture}</p>
          <p className="text-sm">The route is based on · Click to see the original and source:{path.fact_ids.length ? path.fact_ids.map(id => <KnowledgeLink key={id} id={id} />) : "Model does not cite specific knowledge numbers"}</p>
        </>}
      </div>
    </div>
    {!graph.paths.length && <p className="mt-3">This time, there is no showable route.</p>}
    <p className="mt-4 whitespace-pre-wrap text-sm">Material and exploration limitations:{graph.limitation}</p>
    <details className="mt-3 rounded-lg border p-3"><summary className="cursor-pointer">Full scenario raw data</summary><pre className="mt-3 overflow-auto whitespace-pre-wrap break-words text-xs">{JSON.stringify(graph, null, 2)}</pre></details>
  </section>;
}
