"use client";
import { useEffect, useMemo, useRef } from "react";
import cytoscape, { type Core } from "cytoscape";
import fcose from "cytoscape-fcose";
cytoscape.use(fcose);
import type { KGTranslate } from "./types";
import type { KGData } from "./knowledge-graph";

export type KGSelection = { kind: "node" | "edge"; id: string } | null;
export const kgColors = { Actor: "#2563eb", Capability: "#059669", Constraint: "#d97706", Fact: "#7c3aed", Evidence: "#64748b" };
const networkLayout = { name: "fcose", quality: "default", animate: false, randomize: true, fit: true, padding: 35,
  nodeDimensionsIncludeLabels: true, nodeRepulsion: () => 14000, idealEdgeLength: () => 120,
  componentSpacing: 85, numIter: 900 };

export default function KnowledgeNetwork({ data, selection, onSelect, showEvidence, expanded = false, translate: t }: {
  translate: KGTranslate; data: KGData; selection: KGSelection; onSelect: (value: KGSelection) => void; showEvidence: boolean; expanded?: boolean;
}) {
  const container = useRef<HTMLDivElement>(null);
  const network = useRef<Core | null>(null);
  const select = useRef(onSelect);
  useEffect(() => { select.current = onSelect; }, [onSelect]);
  const serializedElements = JSON.stringify((() => {
    const nodes = data.nodes.filter(n => showEvidence || n.type !== "Evidence");
    const ids = new Set(nodes.map(n => n.id));
    return [
      ...nodes.map((n, i) => ({ data: { id: n.id, label: n.label.length > 18 ? n.label.slice(0, 17) + "…" : n.label,
        kind: n.type, color: kgColors[n.type] },
        position: { x: 300 * Math.cos(i * 2 * Math.PI / nodes.length), y: 300 * Math.sin(i * 2 * Math.PI / nodes.length) } })),
      ...data.edges.filter(e => ids.has(e.source) && ids.has(e.target)).map(e => ({ data: { id: e.id, source: e.source,
        target: e.target, label: t(`relation.${e.type}`) }, classes: e.type === "supported_by" ? "evidence" : "" })),
    ];
  })());
  const elements = useMemo(() => JSON.parse(serializedElements) as cytoscape.ElementDefinition[], [serializedElements]);
  useEffect(() => {
    if (!container.current) return;
    const cy = cytoscape({ container: container.current, elements,
      minZoom: 0.15, maxZoom: 3, wheelSensitivity: 0.2,
      style: [
        { selector: "node", style: { width: 34, height: 34, "background-color": "data(color)",
          label: "data(label)", "font-size": 12, color: "#334155", "text-wrap": "wrap", "text-max-width": 110,
          "text-valign": "bottom", "text-margin-y": 7, "text-background-color": "#ffffff",
          "text-background-opacity": 0.88, "text-background-padding": "2px", "border-width": 2, "border-color": "#ffffff" } },
        { selector: 'node[kind = "Actor"]', style: { width: 52, height: 52, "font-size": 14, "font-weight": "bold" } },
        { selector: 'node[kind = "Evidence"]', style: { shape: "round-rectangle", width: 30, height: 30 } },
        { selector: "edge", style: { width: 1.3, "line-color": "#94a3b8", "target-arrow-color": "#94a3b8",
          "target-arrow-shape": "triangle", "curve-style": "bezier", opacity: 0.65, "arrow-scale": 0.7,
          "font-size": 11, "text-background-color": "#ffffff", "text-background-opacity": 1, "text-background-padding": "3px" } },
        { selector: "edge.evidence", style: { "line-style": "dashed", opacity: 0.3 } },
        { selector: ".dim", style: { opacity: 0.12, "text-opacity": 0.12 } },
        { selector: ".focus", style: { "border-width": 4, "border-color": "#0f172a" } },
        { selector: "edge.focus", style: { width: 2.5, opacity: 1, "line-color": "#2563eb", "target-arrow-color": "#2563eb", label: "data(label)" } },
      ] as cytoscape.StylesheetJson, layout: networkLayout });
    network.current = cy;
    cy.on("tap", "node", event => select.current({ kind: "node", id: event.target.id() }));
    cy.on("tap", "edge", event => select.current({ kind: "edge", id: event.target.id() }));
    cy.on("tap", event => { if (event.target === cy) select.current(null); });
    const resize = new ResizeObserver(() => { cy.resize(); cy.fit(undefined, 35); });
    resize.observe(container.current);
    return () => { resize.disconnect(); cy.destroy(); network.current = null; };
  }, [elements]);
  useEffect(() => {
    const cy = network.current;
    if (!cy) return;
    cy.elements().removeClass("dim focus");
    if (!selection) return;
    const chosen = cy.getElementById(selection.id);
    if (!chosen.length) return;
    const neighborhood = selection.kind === "node" ? chosen.closedNeighborhood() : chosen.union(chosen.connectedNodes());
    cy.elements().not(neighborhood).addClass("dim");
    chosen.addClass("focus");
    neighborhood.edges().addClass("focus");
  }, [selection, elements]);
  function focusRelations() {
    const cy = network.current;
    const canvas = container.current;
    if (!cy || !selection || !canvas) return;
    const chosen = cy.getElementById(selection.id);
    if (!chosen.length) return;
    if (expanded) {
      const section = canvas.closest("section");
      const header = section?.firstElementChild;
      if (section && header) {
        const top = canvas.getBoundingClientRect().top - section.getBoundingClientRect().top + section.scrollTop;
        section.scrollTo({top: Math.max(0, top - header.getBoundingClientRect().height - 8), behavior: "instant"});
      }
    } else canvas.scrollIntoView({block: "center", behavior: "instant"});
    cy.fit(selection.kind === "node" ? chosen.closedNeighborhood() : chosen.union(chosen.connectedNodes()), 65);
  }
  return <div className="relative">
    <div className={`${expanded ? "h-[calc(100dvh-280px)] min-h-[300px]" : "h-[620px]"} bg-slate-50`} ref={container} data-testid="kg-canvas" data-selected-id={selection?.id || ""}
      data-node-count={elements.filter(e => !('source' in e.data)).length} data-edge-count={elements.filter(e => 'source' in e.data).length}
      role="img" aria-label={t("networkLabel")} data-engine="cytoscape-fcose" />
    <div className="absolute bottom-3 left-3 flex w-fit max-w-[calc(100%_-_1.5rem)] flex-wrap gap-1 rounded-lg border bg-white p-1 text-sm text-slate-900 shadow-sm">
      <button aria-label={t("zoomIn")} className="rounded px-3 py-2 hover:bg-slate-100" onClick={() => { const cy=network.current; if(cy) cy.zoom(Math.min(3,cy.zoom()*1.25)); }}>＋</button>
      <button aria-label={t("zoomOut")} className="rounded px-3 py-2 hover:bg-slate-100" onClick={() => { const cy=network.current; if(cy) cy.zoom(Math.max(0.15,cy.zoom()/1.25)); }}>−</button>
      <button className="rounded px-3 py-2 hover:bg-slate-100" onClick={() => network.current?.fit(undefined,35)}>{t("fitGraph")}</button>
      <button className="rounded px-3 py-2 hover:bg-slate-100" onClick={() => network.current?.layout(networkLayout).run()}>{t("relayout")}</button>
      {selection && <button className="rounded px-3 py-2 hover:bg-slate-100" onClick={focusRelations}>{t("focusRelations")}</button>}
    </div>
  </div>;
}
