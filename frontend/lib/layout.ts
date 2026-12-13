/**
 *lagre.js Auto Layout Tool
 :: A hierarchical layout for decision-making trees
 */

import dagre from "dagre";
import { Node, Edge } from "./api";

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
        probability: node.metadata?.event_semantics === "kg-coexisting-events-v1" ? undefined : node.probability,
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
      return 180; // Final Node
    case "initial":
      return 150; // Initial Status Node
    case "step":
      return 160; // Path Step Node
    case "keyDecision":
      return 160; // Key decision-making points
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
      return 100; // The final node is higher
    case "initial":
      return 80; // Initial Status Node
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

  // Check whether it is a critical decision point (LLM semantic annotation, indicating the moment when important choices need to be made)
  // Supports both new field names is_key_decision and old field names is_branch_point simultaneously (backward compatible)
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
        borderColor: "#10b981", // green
        borderWidth: 3,
        backgroundColor: "#d1fae5",
      };
    case "excluded":
      return {
        borderColor: "#ef4444", // red
        borderWidth: 2,
        backgroundColor: "#fee2e2",
        opacity: 0.5,
      };
    default:
      return {
        borderColor: "#e2e8f0", // slate
        borderWidth: 1,
        backgroundColor: "#ffffff",
      };
  }
}

/**
 :: Return colour based on probability
 */
export function getProbabilityColor(probability?: number): string {
  if (!probability) return "#94a3b8"; // slate-400

  if (probability >= 0.7) return "#10b981"; // green
  if (probability >= 0.4) return "#f59e0b"; // amber
  return "#ef4444"; // red
}

// ============================================================================
// Time-Based Layout (time driven layout)
// ============================================================================

/**
 * Parsing Time String to Date Object
 * Supported formats: YYYY-MM-DD, YYYY-MM, YYYY year MM month
 */
function parseTimeString(timeStr?: string): Date | null {
  if (!timeStr) return null;

  try {
    // YYYY-MM-DD
    if (/^\d{4}-\d{2}-\d{2}$/.test(timeStr)) {
      return new Date(timeStr);
    }
    // YYYY-MM-DDT... (ISO datetime - take date part)
    if (/^\d{4}-\d{2}-\d{2}T/.test(timeStr)) {
      return new Date(timeStr.slice(0, 10));
    }
    // YYYY-MM
    if (/^\d{4}-\d{2}$/.test(timeStr)) {
      return new Date(timeStr + "-15"); // Medium-Use Month
    }
    // YYYY year MM month
    const match = timeStr.match(/^(\d{4})年(\d{1,2})月/);
    if (match) {
      return new Date(`${match[1]}-${match[2].padStart(2, "0")}-15`);
    }
    // Try direct parsing
    const parsed = new Date(timeStr);
    if (!isNaN(parsed.getTime())) {
      return parsed;
    }
  } catch {
    // Parsing failed
  }
  return null;
}

/**
 * Get the time of the node (prefer actual_time, then predicted_time)
 */
function getNodeTime(node: Node): Date | null {
  return parseTimeString(node.actual_time) || parseTimeString(node.predicted_time);
}

/**
 :: Check whether the node collection has sufficient time information to use a time-driven layout
 */
export function hasTimeData(nodes: Node[]): boolean {
  const nodesWithTime = nodes.filter((n) => getNodeTime(n) !== null);
  // At least 30% node has time information to enable the time-driven layout
  return nodesWithTime.length >= nodes.length * 0.3;
}

/**
 :: Time frame of access
 */
export function getTimeRange(nodes: Node[]): { min: Date; max: Date } | null {
  const times = nodes
    .map((n) => getNodeTime(n))
    .filter((t): t is Date => t !== null);

  if (times.length === 0) return null;

  return {
    min: new Date(Math.min(...times.map((t) => t.getTime()))),
    max: new Date(Math.max(...times.map((t) => t.getTime()))),
  };
}

/**
 :: Calculate the depth of nodes (at the shortest distance from root)
 :: For decision-making on tree layout to ensure that paternity is visible on the X axis
 */
function calculateTopologicalDepth(
  nodes: Node[],
  edges: Edge[]
): { depths: Map<string, number>; maxDepth: number } {
  // Build the adjacency table
  const adjacencyList = new Map<string, string[]>();
  edges.forEach((edge) => {
    if (!adjacencyList.has(edge.source)) {
      adjacencyList.set(edge.source, []);
    }
    adjacencyList.get(edge.source)!.push(edge.target);
  });

  // Found root node (no entry)
  const hasIncoming = new Set(edges.map((e) => e.target));
  const rootNodes = nodes.filter((n) => !hasIncoming.has(n.id));

  // BFS Calculation depth
  const depths = new Map<string, number>();
  const queue: { nodeId: string; depth: number }[] = rootNodes.map((n) => ({
    nodeId: n.id,
    depth: 0,
  }));
  const visited = new Set<string>();
  let maxDepth = 0;

  while (queue.length > 0) {
    const { nodeId, depth } = queue.shift()!;
    if (visited.has(nodeId)) continue;
    visited.add(nodeId);

    depths.set(nodeId, depth);
    maxDepth = Math.max(maxDepth, depth);

    const children = adjacencyList.get(nodeId) || [];
    children.forEach((childId) => {
      if (!visited.has(childId)) {
        queue.push({ nodeId: childId, depth: depth + 1 });
      }
    });
  }

  // Deal with unvised isolated nodes
  nodes.forEach((node) => {
    if (!depths.has(node.id)) {
      depths.set(node.id, 0);
    }
  });

  return { depths, maxDepth };
}

/**
 :: High-level layout (top view)
 * X-axis = depth of pouncer (paternity left, child right)
 *Y axis = branch/path
 * Time = supporting information, shown on node
 *
 * The return value includes canvasWidth and the time range for each depth layer, used for non-linear time axis tick marks.
 */
export function getTopologyLayout(
  nodes: Node[],
  edges: Edge[],
  options?: {
    depthSpacing?: number; // Spacing between layers, default 250px
  }
): {
  nodes: LayoutNode[];
  edges: LayoutEdge[];
  timeRange: { min: Date; max: Date } | null;
  canvasWidth: number;
  depthTimeRanges?: Map<number, { min: Date; max: Date }>; // Timescale for each depth
} {
  const depthSpacing = options?.depthSpacing ?? 250;
  const timeRange = getTimeRange(nodes);

  // Calculating Pop-Up Depth
  const { depths, maxDepth } = calculateTopologicalDepth(nodes, edges);

  // Layout Parameter
  const padding = 100;
  const nodeWidth = 180;
  const nodeHeight = 100;
  const verticalGap = 60;

  // Calculating canvas width: based on maximum depth
  const canvasWidth = Math.max(
    1200,
    padding * 2 + nodeWidth + maxDepth * depthSpacing
  );

  // Calculate the time horizon for each depth layer (for non-linear time axes)
  const depthTimeRanges = new Map<number, { min: Date; max: Date }>();
  const depthTimes = new Map<number, Date[]>();

  nodes.forEach((node) => {
    const depth = depths.get(node.id) ?? 0;
    const time = getNodeTime(node);
    if (time) {
      if (!depthTimes.has(depth)) {
        depthTimes.set(depth, []);
      }
      depthTimes.get(depth)!.push(time);
    }
  });

  depthTimes.forEach((times, depth) => {
    if (times.length > 0) {
      depthTimeRanges.set(depth, {
        min: new Date(Math.min(...times.map((t) => t.getTime()))),
        max: new Date(Math.max(...times.map((t) => t.getTime()))),
      });
    }
  });

  // Calculating X Coordinates (based on pounce depth)
  const getXPosition = (node: Node): number => {
    const depth = depths.get(node.id) ?? 0;
    return padding + depth * depthSpacing;
  };

  // Build branch structure (for Y-axis distribution)
  const adjacencyList = new Map<string, string[]>();
  edges.forEach((edge) => {
    if (!adjacencyList.has(edge.source)) {
      adjacencyList.set(edge.source, []);
    }
    adjacencyList.get(edge.source)!.push(edge.target);
  });

  // Found root nodes
  const hasIncoming = new Set(edges.map((e) => e.target));
  const rootNodes = nodes.filter((n) => !hasIncoming.has(n.id));

  // BFS Distribution Y coordinate (nodes in the same branch are on the same line)
  const yPositions = new Map<string, number>();
  let currentY = padding;

  const visited = new Set<string>();
  const queue: { nodeId: string; branch: number }[] = rootNodes.map((n, i) => ({
    nodeId: n.id,
    branch: i,
  }));

  // Record the Y position of each branch
  const branchYMap = new Map<number, number>();

  while (queue.length > 0) {
    const { nodeId, branch } = queue.shift()!;

    if (visited.has(nodeId)) continue;
    visited.add(nodeId);

    // Get or allocate the Y position of the branch
    if (!branchYMap.has(branch)) {
      branchYMap.set(branch, currentY);
      currentY += nodeHeight + verticalGap;
    }

    yPositions.set(nodeId, branchYMap.get(branch)!);

    // Handle subpoints
    const children = adjacencyList.get(nodeId) || [];
    children.forEach((childId, idx) => {
      if (!visited.has(childId)) {
        // The first child inherits the parent branch and the other children create a new branch
        const childBranch = idx === 0 ? branch : branchYMap.size;
        queue.push({ nodeId: childId, branch: childBranch });
      }
    });
  }

  // Collision detection: no overlap of nodes at the same depth (X coordinates)
  const depthGroups = new Map<number, string[]>();
  nodes.forEach((node) => {
    const depth = depths.get(node.id) ?? 0;
    if (!depthGroups.has(depth)) {
      depthGroups.set(depth, []);
    }
    depthGroups.get(depth)!.push(node.id);
  });

  const minSpacing = nodeHeight + verticalGap;

  depthGroups.forEach((nodeIds) => {
    if (nodeIds.length <= 1) return;

    // Sort by Y Coordinates
    nodeIds.sort((a, b) => (yPositions.get(a) ?? 0) - (yPositions.get(b) ?? 0));

    // Detection and repair of overlaps
    for (let i = 1; i < nodeIds.length; i++) {
      const prevY = yPositions.get(nodeIds[i - 1])!;
      const currY = yPositions.get(nodeIds[i])!;
      if (currY - prevY < minSpacing) {
        const newY = prevY + minSpacing;
        yPositions.set(nodeIds[i], newY);
        // Update currentY in case subsequent nodes also need to be moved
        currentY = Math.max(currentY, newY + minSpacing);
      }
    }
  });

  // Deal with unvised isolated nodes
  nodes.forEach((node) => {
    if (!yPositions.has(node.id)) {
      yPositions.set(node.id, currentY);
      currentY += nodeHeight + verticalGap;
    }
  });

  // Generate Layout Results
  const layoutedNodes: LayoutNode[] = nodes.map((node) => {
    const nodeType = getNodeType(node);

    // If there's a place for sustainability, use it first.
    let position: { x: number; y: number };
    if (hasValidPosition(node)) {
      position = {
        x: node.position!.x!,
        y: node.position!.y!,
      };
    } else {
      position = {
        x: getXPosition(node),
        y: yPositions.get(node.id) || padding,
      };
    }

    return {
      id: node.id,
      type: nodeType,
      data: {
        label: node.label,
        description: node.description,
        probability: node.metadata?.event_semantics === "kg-coexisting-events-v1" ? undefined : node.probability,
        realityStatus: node.reality_status,
        metadata: node.metadata,
        predictedTime: node.metadata?.event_semantics === "kg-coexisting-events-v1" ? undefined : node.predicted_time,
        actualTime: node.actual_time,
        sources: node.sources,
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

  return { nodes: layoutedNodes, edges: layoutedEdges, timeRange, canvasWidth, depthTimeRanges };
}

// ============================================================================
// Timeline Layout (time-scale layout - transplant from website)
// ============================================================================

/**
 :: Time-scaled layout (time axis view)
 *X Axis = time-scaled linear map + minimum spacing guaranteed
 *Y axis = grid line allocation (dagre only for sorting reference)
 *
 :: Algorithms:
 * 1. dagre LR Get Y sorting reference
 :: 2. Time proportional X positioning (linear segment + minimum spacing mandatory)
 * 3. At the same time, internal BFS chain detection + horizontal offset
 :: 4. Group by final X distribution by grid lines
 :: 5. Cross-bar overlap resolution
 */
export function getTimelineLayout(
  nodes: Node[],
  edges: Edge[]
): {
  nodes: LayoutNode[];
  edges: LayoutEdge[];
  timeRange: { min: Date; max: Date } | null;
  canvasWidth: number;
  depthTimeRanges?: Map<number, { min: Date; max: Date }>;
  timeToX?: (date: Date) => number;
} {
  const timeRange = getTimeRange(nodes);
  const { depths } = calculateTopologicalDepth(nodes, edges);

  const padding = 100;
  const nodeWidth = 180;
  const nodeHeight = 150;

  // Calculating the time range for each depth layer
  const depthTimeRanges = new Map<number, { min: Date; max: Date }>();
  const depthTimes = new Map<number, Date[]>();

  nodes.forEach((node) => {
    const depth = depths.get(node.id) ?? 0;
    const time = getNodeTime(node);
    if (time) {
      if (!depthTimes.has(depth)) {
        depthTimes.set(depth, []);
      }
      depthTimes.get(depth)!.push(time);
    }
  });

  depthTimes.forEach((times, depth) => {
    if (times.length > 0) {
      depthTimeRanges.set(depth, {
        min: new Date(Math.min(...times.map((t) => t.getTime()))),
        max: new Date(Math.max(...times.map((t) => t.getTime()))),
      });
    }
  });

  // ---- Step 1: dagre LR Get Y sorting reference ----
  const dagreGraph = new dagre.graphlib.Graph();
  dagreGraph.setDefaultEdgeLabel(() => ({}));
  dagreGraph.setGraph({
    rankdir: "LR",
    nodesep: 60,
    ranksep: 150,
    align: undefined,
    ranker: "network-simplex",
    marginx: padding,
    marginy: padding,
  });

  nodes.forEach((node) => {
    dagreGraph.setNode(node.id, { width: nodeWidth, height: nodeHeight });
  });
  edges.forEach((edge) => {
    dagreGraph.setEdge(edge.source, edge.target);
  });
  dagre.layout(dagreGraph);

  const dagrePositions = new Map<string, { x: number; y: number }>();
  nodes.forEach((node) => {
    const pos = dagreGraph.node(node.id);
    if (pos) {
      dagrePositions.set(node.id, { x: pos.x, y: pos.y - nodeHeight / 2 });
    }
  });

  // - Step 2: Time in Proportional X Positioning -
  const nodeTimes = new Map<string, Date>();
  nodes.forEach((node) => {
    const time = getNodeTime(node);
    if (time) nodeTimes.set(node.id, time);
  });

  const allTimes = Array.from(nodeTimes.values());
  const globalMinMs = allTimes.length > 0 ? Math.min(...allTimes.map(t => t.getTime())) : 0;
  const globalMaxMs = allTimes.length > 0 ? Math.max(...allTimes.map(t => t.getTime())) : 0;
  const totalDurationMs = globalMaxMs - globalMinMs;
  const totalDays = totalDurationMs / (1000 * 60 * 60 * 24);

  // pixelsPerDay: Basic pixel-based scaling over time
  const pixelsPerDay = totalDays > 0 ? Math.max(55, 4500 / totalDays) : 55;

  // Collect only point of time to calculate original linear X
  const uniqueTimeMs = [...new Set(allTimes.map(t => t.getTime()))].sort((a, b) => a - b);
  const rawUsableWidth = Math.ceil(totalDays * pixelsPerDay);
  const rawXs = uniqueTimeMs.map(t => {
    if (totalDurationMs === 0) return padding;
    return padding + ((t - globalMinMs) / totalDurationMs) * rawUsableWidth;
  });

  // Minimum spacing forced: push when adjacent time points are < 220px
  const minTimePointGap = nodeWidth + 40;
  const adjustedXs = [...rawXs];
  for (let i = 1; i < adjustedXs.length; i++) {
    if (adjustedXs[i] - adjustedXs[i - 1] < minTimePointGap) {
      adjustedXs[i] = adjustedXs[i - 1] + minTimePointGap;
    }
  }

  // Canvas width
  const tailPx = 300;
  const lastAdjX = adjustedXs.length > 0 ? adjustedXs[adjustedXs.length - 1] : padding;
  const canvasWidth = Math.max(1200, lastAdjX + nodeWidth + tailPx);

  // Segmented linear timeToX: Shared between tree nodes, scale, and external components.
  const timeToX = (date: Date): number => {
    const t = date.getTime();
    const n = uniqueTimeMs.length;
    if (n === 0) return padding;
    if (n === 1) return adjustedXs[0];
    if (t <= uniqueTimeMs[0]) {
      const slope = (adjustedXs[1] - adjustedXs[0]) / (uniqueTimeMs[1] - uniqueTimeMs[0]);
      return adjustedXs[0] + slope * (t - uniqueTimeMs[0]);
    }
    if (t >= uniqueTimeMs[n - 1]) {
      const slope = (adjustedXs[n - 1] - adjustedXs[n - 2]) / (uniqueTimeMs[n - 1] - uniqueTimeMs[n - 2]);
      return adjustedXs[n - 1] + slope * (t - uniqueTimeMs[n - 1]);
    }
    for (let i = 0; i < n - 1; i++) {
      if (t >= uniqueTimeMs[i] && t <= uniqueTimeMs[i + 1]) {
        const frac = (t - uniqueTimeMs[i]) / (uniqueTimeMs[i + 1] - uniqueTimeMs[i]);
        return adjustedXs[i] + frac * (adjustedXs[i + 1] - adjustedXs[i]);
      }
    }
    return adjustedXs[n - 1];
  };

  // No time node: plug in with a depth neighbour
  const depthAvgTime = new Map<number, number>();
  depthTimes.forEach((times, depth) => {
    const avg = times.reduce((sum, t) => sum + t.getTime(), 0) / times.length;
    depthAvgTime.set(depth, avg);
  });

  const knownDepths = Array.from(depthAvgTime.keys()).sort((a, b) => a - b);
  const getInterpolatedTime = (depth: number): number => {
    if (depthAvgTime.has(depth)) return depthAvgTime.get(depth)!;
    if (knownDepths.length === 0) return globalMinMs;
    if (knownDepths.length === 1) return depthAvgTime.get(knownDepths[0])!;
    let lower = knownDepths[0];
    let upper = knownDepths[knownDepths.length - 1];
    for (let i = 0; i < knownDepths.length - 1; i++) {
      if (knownDepths[i] <= depth && knownDepths[i + 1] >= depth) {
        lower = knownDepths[i];
        upper = knownDepths[i + 1];
        break;
      }
    }
    if (lower === upper) return depthAvgTime.get(lower)!;
    const frac = (depth - lower) / (upper - lower);
    return depthAvgTime.get(lower)! * (1 - frac) + depthAvgTime.get(upper)! * frac;
  };

  // Node base X = Time map (time-consuming, no time-plug)
  const getBaseX = (node: Node): number => {
    const time = nodeTimes.get(node.id);
    if (time) return timeToX(time);
    const depth = depths.get(node.id) ?? 0;
    return timeToX(new Date(getInterpolatedTime(depth)));
  };

  // - Step 3: Grid Layout -
  // 3a: At the same time, internal BFS chain detection + horizontal offset
  const edgeSourceToTargets = new Map<string, Set<string>>();
  edges.forEach((edge) => {
    if (!edgeSourceToTargets.has(edge.source)) edgeSourceToTargets.set(edge.source, new Set());
    edgeSourceToTargets.get(edge.source)!.add(edge.target);
  });

  const timeGroups = new Map<number, string[]>();
  nodes.forEach((node) => {
    const col = Math.round(getBaseX(node));
    if (!timeGroups.has(col)) timeGroups.set(col, []);
    timeGroups.get(col)!.push(node.id);
  });

  const xOffsets = new Map<string, number>();
  const subColGap = nodeWidth + 30;

  timeGroups.forEach((nodeIds) => {
    if (nodeIds.length <= 1) {
      nodeIds.forEach(id => xOffsets.set(id, 0));
      return;
    }
    const groupSet = new Set(nodeIds);

    // Look for parentless groups.
    const hasParentInGroup = new Set<string>();
    nodeIds.forEach(id => {
      edgeSourceToTargets.forEach((targets, src) => {
        if (groupSet.has(src) && targets.has(id)) hasParentInGroup.add(id);
      });
    });

    const localDepth = new Map<string, number>();
    const roots = nodeIds.filter(id => !hasParentInGroup.has(id));
    roots.forEach(id => localDepth.set(id, 0));

    const bfsQueue = [...roots];
    while (bfsQueue.length > 0) {
      const cur = bfsQueue.shift()!;
      const children = edgeSourceToTargets.get(cur);
      if (!children) continue;
      children.forEach(child => {
        if (groupSet.has(child) && !localDepth.has(child)) {
          localDepth.set(child, (localDepth.get(cur) ?? 0) + 1);
          bfsQueue.push(child);
        }
      });
    }

    nodeIds.forEach(id => {
      xOffsets.set(id, (localDepth.get(id) ?? 0) * subColGap);
    });
  });

  // Final X = baseX + Internal offset
  const getXPosition = (node: Node): number => getBaseX(node) + (xOffsets.get(node.id) ?? 0);

  // 3b: Distribution by final X grouping grid lines
  const columns = new Map<number, string[]>();
  nodes.forEach((node) => {
    const col = Math.round(getXPosition(node));
    if (!columns.has(col)) columns.set(col, []);
    columns.get(col)!.push(node.id);
  });

  const rowGap = 65;
  const rowHeight = nodeHeight + rowGap;

  const nodeById = new Map(nodes.map(n => [n.id, n]));

  const yPositions = new Map<string, number>();
  columns.forEach(nodeIds => {
    const sorted = [...nodeIds].sort((a, b) => {
      return (dagrePositions.get(a)?.y ?? 0) - (dagrePositions.get(b)?.y ?? 0);
    });
    // Move a row down to the full excruded column
    const allExcluded = nodeIds.every(id => nodeById.get(id)?.reality_status === 'excluded');
    const rowOffset = allExcluded ? 1 : 0;
    sorted.forEach((id, row) => {
      yPositions.set(id, padding + (row + rowOffset) * rowHeight);
    });
  });

  // 3c: Cross-bar overlap resolution
  const allNodePositions = nodes.map(node => ({
    id: node.id,
    x: getXPosition(node),
    y: yPositions.get(node.id) ?? padding,
  }));
  allNodePositions.sort((a, b) => a.x - b.x || a.y - b.y);
  for (let i = 0; i < allNodePositions.length; i++) {
    for (let j = i + 1; j < allNodePositions.length; j++) {
      const a = allNodePositions[i];
      const b = allNodePositions[j];
      if (b.x - a.x >= nodeWidth) break;
      if (Math.abs(b.y - a.y) < rowHeight) {
        b.y = a.y + rowHeight;
        yPositions.set(b.id, b.y);
      }
    }
  }

  // Canvas width adjustment
  let maxXRight = canvasWidth;
  nodes.forEach((node) => {
    maxXRight = Math.max(maxXRight, getXPosition(node) + nodeWidth + padding);
  });

  // Generate Layout Results
  const layoutedNodes: LayoutNode[] = nodes.map((node) => {
    const nodeType = getNodeType(node);

    let position: { x: number; y: number };
    if (hasValidPosition(node)) {
      position = {
        x: node.position!.x!,
        y: node.position!.y!,
      };
    } else {
      position = {
        x: getXPosition(node),
        y: yPositions.get(node.id) || padding,
      };
    }

    return {
      id: node.id,
      type: nodeType,
      data: {
        label: node.label,
        description: node.description,
        probability: node.metadata?.event_semantics === "kg-coexisting-events-v1" ? undefined : node.probability,
        realityStatus: node.reality_status,
        metadata: node.metadata,
        predictedTime: node.metadata?.event_semantics === "kg-coexisting-events-v1" ? undefined : node.predicted_time,
        actualTime: node.actual_time,
        sources: node.sources,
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

  const finalCanvasWidth = Math.max(canvasWidth, maxXRight);
  return { nodes: layoutedNodes, edges: layoutedEdges, timeRange, canvasWidth: finalCanvasWidth, depthTimeRanges, timeToX };
}

/**
 * Formatting Time Display
 */
export function formatTimeDisplay(timeStr?: string): string {
  if (!timeStr) return "";

  const date = parseTimeString(timeStr);
  if (!date) return timeStr;

  const year = date.getFullYear();
  const month = date.getMonth() + 1;
  const day = date.getDate();

  // If mid-month (15 days) only the year is shown
  if (day === 15 && timeStr.length <= 7) {
    return `${year}Year${month}Month`;
  }

  return `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}
