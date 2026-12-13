/**
 *lagre.js Auto Layout Tool
 :: A hierarchical layout for decision-making trees
 */

import dagre from "dagre";
import type { Node, Edge } from "../types";

export interface LayoutNode {
  id: string;
  position: { x: number; y: number };
  data: any;
  type?: string;
}

export interface LayoutEdge {
  id: string;
  source: string;
  target: string;
  label?: string;
  data?: any;
}

/**
 :: Check whether the nodes are effective for sustainability
 */
function hasValidPosition(node: Node): boolean {
  return (
    node.position !== undefined &&
    node.position.x !== undefined &&
    node.position.y !== undefined &&
    node.position.x !== null &&
    node.position.y !== null
  );
}

/**
 :: Use dagre for hierarchical layouts
 * If node has a durability position, priority is given; otherwise the dagre calculation is used
 */
export function getLayoutedElements(
  nodes: Node[],
  edges: Edge[],
  direction: "TB" | "LR" = "TB"
): { nodes: LayoutNode[]; edges: LayoutEdge[] } {
  // Calculate the layout position of all nodes first with Dagre
  const dagreGraph = new dagre.graphlib.Graph();
  dagreGraph.setDefaultEdgeLabel(() => ({}));

  const isHorizontal = direction === "LR";
  dagreGraph.setGraph({
    rankdir: direction,
    nodesep: isHorizontal ? 80 : 70,
    ranksep: isHorizontal ? 150 : 130,
    align: undefined,
    ranker: "network-simplex",
    marginx: 40,
    marginy: 40,
  });

  // Add node
  nodes.forEach((node) => {
    const nodeWidth = getNodeWidth(node);
    const nodeHeight = getNodeHeight(node);
    dagreGraph.setNode(node.id, { width: nodeWidth, height: nodeHeight });
  });

  // Add edge
  edges.forEach((edge) => {
    dagreGraph.setEdge(edge.source, edge.target);
  });

  // Execute Layout
  dagre.layout(dagreGraph);

  // Retrieve node position after layout, and give preference to node if it has a permanent location
  const layoutedNodes: LayoutNode[] = nodes.map((node) => {
    const nodeWithPosition = dagreGraph.node(node.id);
    const nodeType = getNodeType(node);

    // Prefer Durable Positions, otherwise the position calculated using dagre
    let position: { x: number; y: number };
    if (hasValidPosition(node)) {
      position = {
        x: node.position!.x!,
        y: node.position!.y!,
      };
    } else {
      position = {
        // Dagre returns node centre, needs to be adjusted to top left corner
        x: nodeWithPosition.x - getNodeWidth(node) / 2,
        y: nodeWithPosition.y - getNodeHeight(node) / 2,
      };
    }

    return {
      id: node.id,
      type: nodeType,
      data: {
        label: node.label,
        description: node.description,
        probability: node.probability,
        realityStatus: node.reality_status,
        metadata: node.metadata,
      },
      position,
    };
  });

  const layoutedEdges: LayoutEdge[] = edges.map((edge) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    label: edge.action_label,
    data: {
      probability: edge.probability,
      is_cycle_edge: edge.is_cycle_edge,
      cycle_info: edge.cycle_info,
    },
  }));

  return { nodes: layoutedNodes, edges: layoutedEdges };
}

/**
 :: Returns different widths according to node type
 */
function getNodeWidth(node: Node): number {
  const type = getNodeType(node);
  switch (type) {
    case "endState":
      return 180;
    case "initial":
      return 150;
    case "step":
      return 160;
    case "keyDecision":
      return 160;
    default:
      return 150;
  }
}

/**
 :: Return to different heights according to node type
 */
function getNodeHeight(node: Node): number {
  const type = getNodeType(node);
  switch (type) {
    case "endState":
      return 100;
    case "initial":
      return 80;
    case "step":
      return 80;
    case "keyDecision":
      return 80;
    default:
      return 70;
  }
}

/**
 :: Type of judgement node
 */
function getNodeType(node: Node): string {
  if (node.node_type === "end_state") {
    return "endState";
  }

  if (node.node_type === "initial") {
    return "initial";
  }

  const isKeyDecision = node.metadata?.is_key_decision === true || node.metadata?.is_branch_point === true;
  if (isKeyDecision) {
    return "keyDecision";
  }

  if (node.node_type === "step") {
    return "step";
  }

  return "default";
}

/**
 :: Return node style to reality
 */
export function getNodeStyle(realityStatus?: string) {
  switch (realityStatus) {
    case "happened":
      return {
        borderColor: "#10b981",
        borderWidth: 3,
        backgroundColor: "#d1fae5",
      };
    case "excluded":
      return {
        borderColor: "#ef4444",
        borderWidth: 2,
        backgroundColor: "#fee2e2",
        opacity: 0.5,
      };
    default:
      return {
        borderColor: "#e2e8f0",
        borderWidth: 1,
        backgroundColor: "#ffffff",
      };
  }
}

/**
 :: Return colour based on probability
 */
export function getProbabilityColor(probability?: number): string {
  if (!probability) return "#94a3b8";

  if (probability >= 0.7) return "#10b981";
  if (probability >= 0.4) return "#f59e0b";
  return "#ef4444";
}
