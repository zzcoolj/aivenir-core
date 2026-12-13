/** Read-only projection of the current KG, including its evidence nodes. */
export type KGKind = "Actor" | "Capability" | "Constraint" | "Fact" | "Evidence";
export interface KGNode { id: string; type: KGKind; label: string; description: string; sources: string[]; assertions: string[] }
export interface KGEdge { id: string; source: string; target: string; type: string; sources: string[]; assertions: string[] }
export interface KGStatement { id: string; subject?: string; kind: string; text: string; sources: string[]; validDate?: string | null }
export interface KGSource { id: string; title: string; url?: string; publishedDate?: string; content?: string }
export interface KGData { nodes: KGNode[]; edges: KGEdge[]; statements: KGStatement[]; sources: KGSource[]; question?: string; scope?: string }

type ObjectValue = Record<string, unknown>;
const object = (value: unknown): ObjectValue => {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("Expected an object");
  return value as ObjectValue;
};
const list = (value: unknown): unknown[] => {
  if (!Array.isArray(value)) throw new Error("Expected an array");
  return value;
};
const text = (value: unknown): string => {
  if (typeof value !== "string" || !value.trim()) throw new Error("Expected nonempty text");
  return value;
};
const optionalText = (value: unknown) => typeof value === "string" ? value : undefined;
const ids = (value: unknown) => list(value).map(text);
const kind = (value: unknown): KGKind => {
  if (!["Actor", "Capability", "Constraint", "Fact", "Evidence"].includes(String(value))) throw new Error("Unknown node type");
  return value as KGKind;
};

export function parseKnowledgeGraph(input: unknown): KGData {
  let root = object(input);
  if (root.linear_input) root = object(root.linear_input);
  if (root.initialization) root = object(root.initialization);
  const brief = root.brief ? object(root.brief) : {};
  const graph = root.knowledge_graph ? object(root.knowledge_graph) : root;
  const rawNodes = list(graph.nodes).map(object);
  const sources: KGSource[] = rawNodes.filter(n => n.type === "Evidence").map(n => ({
    id: text(n.id), title: text(n.label), url: optionalText(n.url), publishedDate: optionalText(n.published_date), content: optionalText(n.content),
  }));
  const sourceIds = new Set(sources.map(s => s.id));
  const nodes: KGNode[] = rawNodes.map(n => ({ id: text(n.id), type: kind(n.type), label: text(n.label),
    description: optionalText(n.description) ?? "", sources: n.type === "Evidence" ? [text(n.id)] : ids(n.evidence_ids),
    assertions: n.type === "Fact" ? [text(n.id)] : [],
  }));
  const nodeMap = new Map(nodes.map(n => [n.id, n]));
  if (nodeMap.size !== nodes.length) throw new Error("Duplicate KG node ID");
  const seenEdges = new Set<string>();
  const edges: KGEdge[] = list(graph.edges).map((value, i) => {
    const e = object(value), type = text(e.type), source = text(e.source), target = text(e.target);
    const expected = { has_capability: ["Actor", "Capability"], constrained_by: ["Actor", "Constraint"], about: ["Fact", "Actor"] }[type];
    const key = JSON.stringify([source, type, target]);
    if (seenEdges.has(key)) throw new Error("Duplicate KG edge");
    seenEdges.add(key);
    if (!expected || nodeMap.get(source)?.type !== expected[0] || nodeMap.get(target)?.type !== expected[1]) throw new Error("Invalid edge endpoints");
    return { id: `relation_${i}`, source, target, type, sources: ids(e.evidence_ids), assertions: [] };
  });
  for (const item of [...nodes, ...edges]) {
    if (item.sources.some(id => !sourceIds.has(id))) throw new Error("Missing evidence node");
    if (!("label" in item && item.type === "Evidence") && item.sources.length === 0) throw new Error("Knowledge node needs evidence");
  }
  // Citation IDs stored in the KG become visible links; no second source store is created.
  for (const n of nodes.filter(n => n.type !== "Evidence")) for (const source of n.sources) {
    edges.push({ id: `evidence_${n.id}_${source}`, source: n.id, target: source, type: "supported_by", sources: [source], assertions: n.assertions });
  }
  const statements: KGStatement[] = rawNodes.filter(n => n.type === "Fact").map(n => ({
    id: text(n.id), kind: "state", text: text(n.label), sources: ids(n.evidence_ids), validDate: optionalText(n.valid_date) ?? null,
    subject: edges.find(e => e.source === n.id && e.type === "about")?.target,
  }));
  if (nodes.length > 500 || edges.length > 1000) throw new Error("KG exceeds viewer size limit");
  return { nodes, edges, statements, sources, question: optionalText(brief.question), scope: typeof brief.scope === "string" ? brief.scope : brief.scope ? [optionalText(object(brief.scope).include), optionalText(object(brief.scope).exclude) ? `Excluded: ${optionalText(object(brief.scope).exclude)}` : undefined].filter(Boolean).join("; ") : undefined };
}

export function safeSourceURL(value?: string): string | undefined {
  if (!value) return undefined;
  try { const url = new URL(value); return ["http:", "https:"].includes(url.protocol) ? value : undefined; }
  catch { return undefined; }
}
