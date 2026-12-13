/**
 :: Chart structure validation support tool
 * Used to verify the correctness of the verification diagram during the E2E test.
 */

export interface GraphNode {
  id: string;
  node_type: 'initial' | 'step' | 'end_state';
  label: string;
  reality_status?: 'pending' | 'happened' | 'excluded';
  metadata?: Record<string, any>;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
}

export interface GraphValidationResult {
  isValid: boolean;
  errors: string[];
  warnings: string[];
}

/**
 :: Verify all sides pointing to the nodes
 */
export function validateEdgeReferences(
  nodes: GraphNode[],
  edges: GraphEdge[]
): GraphValidationResult {
  const nodeIds = new Set(nodes.map(n => n.id));
  const errors: string[] = [];
  const warnings: string[] = [];

  for (const edge of edges) {
    if (!nodeIds.has(edge.source)) {
      errors.push(`Edge ${edge.id} refers to missing source node ${edge.source}.`);
    }
    if (!nodeIds.has(edge.target)) {
      errors.push(`Edge ${edge.id} refers to missing target node ${edge.target}.`);
    }
    if (edge.source === edge.target) {
      warnings.push(`Edge ${edge.id} loops back to its source node.`);
    }
  }

  return {
    isValid: errors.length === 0,
    errors,
    warnings,
  };
}

/**
 * BFS verifies the reachability from the initial node to the terminal node.
 */
export function validateReachability(
  nodes: GraphNode[],
  edges: GraphEdge[]
): GraphValidationResult {
  const errors: string[] = [];
  const warnings: string[] = [];

  // Initial Node found
  const initialNode = nodes.find(n => n.node_type === 'initial');
  if (!initialNode) {
    errors.push('The initial node is missing.');
    return { isValid: false, errors, warnings };
  }

  // Build the adjacency table
  const adjacencyList = new Map<string, string[]>();
  for (const edge of edges) {
    if (!adjacencyList.has(edge.source)) {
      adjacencyList.set(edge.source, []);
    }
    adjacencyList.get(edge.source)!.push(edge.target);
  }

  // BFS starting from the initial node.
  const reachable = new Set<string>();
  const queue = [initialNode.id];

  while (queue.length > 0) {
    const current = queue.shift()!;
    if (reachable.has(current)) continue;
    reachable.add(current);

    const neighbors = adjacencyList.get(current) || [];
    for (const neighbor of neighbors) {
      if (!reachable.has(neighbor)) {
        queue.push(neighbor);
      }
    }
  }

  // Checks whether all non-excluded nodes can be reached
  for (const node of nodes) {
    if (node.reality_status === 'excluded') continue;
    if (!reachable.has(node.id)) {
      errors.push(`Node ${node.id} (${node.label}) is unreachable from the initial node.`);
    }
  }

  // Check if all final nodes can be reached
  const endStateNodes = nodes.filter(n => n.node_type === 'end_state');
  for (const endState of endStateNodes) {
    if (endState.reality_status === 'excluded') continue;
    if (!reachable.has(endState.id)) {
      errors.push(`End state ${endState.id} (${endState.label}) is unreachable from the initial node.`);
    }
  }

  return {
    isValid: errors.length === 0,
    errors,
    warnings,
  };
}

/**
 :: Check for isolated nodes (except initial nodes)
 */
export function validateNoOrphanNodes(
  nodes: GraphNode[],
  edges: GraphEdge[]
): GraphValidationResult {
  const errors: string[] = [];
  const warnings: string[] = [];

  // Build a collection of in and out
  const nodesWithIncomingEdges = new Set<string>();
  const nodesWithOutgoingEdges = new Set<string>();

  for (const edge of edges) {
    nodesWithOutgoingEdges.add(edge.source);
    nodesWithIncomingEdges.add(edge.target);
  }

  for (const node of nodes) {
    const hasIncoming = nodesWithIncomingEdges.has(node.id);
    const hasOutgoing = nodesWithOutgoingEdges.has(node.id);

    // Initial. Just need to get out of here.
    if (node.node_type === 'initial') {
      if (!hasOutgoing && node.reality_status !== 'excluded') {
        warnings.push(`Initial node ${node.id} has no outgoing edges.`);
      }
      continue;
    }

    // end_state nodes only need to be entered.
    if (node.node_type === 'end_state') {
      if (!hasIncoming && node.reality_status !== 'excluded') {
        errors.push(`End state ${node.id} (${node.label}) has no incoming edges.`);
      }
      continue;
    }

    // Step Node requires both entry and exit (except excluded)
    if (node.reality_status !== 'excluded') {
      if (!hasIncoming) {
        errors.push(`Step ${node.id} (${node.label}) has no incoming edges.`);
      }
      if (!hasOutgoing) {
        warnings.push(`Step ${node.id} (${node.label}) has no outgoing edges and may be a leaf.`);
      }
    }
  }

  return {
    isValid: errors.length === 0,
    errors,
    warnings,
  };
}

/**
 :: Checking for duplicates
 */
export function validateNoDuplicateEdges(edges: GraphEdge[]): GraphValidationResult {
  const errors: string[] = [];
  const warnings: string[] = [];

  const edgeSet = new Set<string>();
  const duplicates: string[] = [];

  for (const edge of edges) {
    const key = `${edge.source}->${edge.target}`;
    if (edgeSet.has(key)) {
      duplicates.push(key);
    } else {
      edgeSet.add(key);
    }
  }

  if (duplicates.length > 0) {
    errors.push(`Duplicate edges: ${duplicates.join(', ')}`);
  }

  return {
    isValid: errors.length === 0,
    errors,
    warnings,
  };
}

/**
 :: Comprehensive validation chart structure
 */
export function validateGraph(
  nodes: GraphNode[],
  edges: GraphEdge[]
): GraphValidationResult {
  const allErrors: string[] = [];
  const allWarnings: string[] = [];

  // Run all authentications
  const validations = [
    validateEdgeReferences(nodes, edges),
    validateReachability(nodes, edges),
    validateNoOrphanNodes(nodes, edges),
    validateNoDuplicateEdges(edges),
  ];

  for (const result of validations) {
    allErrors.push(...result.errors);
    allWarnings.push(...result.warnings);
  }

  return {
    isValid: allErrors.length === 0,
    errors: allErrors,
    warnings: allWarnings,
  };
}

/**
 :: Comparison of price equivalence between the two sides (neglect order)
 */
export function compareEdgeSets(
  edgesA: GraphEdge[],
  edgesB: GraphEdge[]
): {
  match: boolean;
  onlyInA: string[];
  onlyInB: string[];
} {
  const setA = new Set(edgesA.map(e => `${e.source}->${e.target}`));
  const setB = new Set(edgesB.map(e => `${e.source}->${e.target}`));

  const onlyInA: string[] = [];
  const onlyInB: string[] = [];

  for (const key of setA) {
    if (!setB.has(key)) {
      onlyInA.push(key);
    }
  }

  for (const key of setB) {
    if (!setA.has(key)) {
      onlyInB.push(key);
    }
  }

  return {
    match: onlyInA.length === 0 && onlyInB.length === 0,
    onlyInA,
    onlyInB,
  };
}

/**
 :: Statistical chart structure information
 */
export function getGraphStats(nodes: GraphNode[], edges: GraphEdge[]): {
  totalNodes: number;
  initialNodes: number;
  stepNodes: number;
  endStateNodes: number;
  totalEdges: number;
  happenedNodes: number;
  excludedNodes: number;
  pendingNodes: number;
} {
  return {
    totalNodes: nodes.length,
    initialNodes: nodes.filter(n => n.node_type === 'initial').length,
    stepNodes: nodes.filter(n => n.node_type === 'step').length,
    endStateNodes: nodes.filter(n => n.node_type === 'end_state').length,
    totalEdges: edges.length,
    happenedNodes: nodes.filter(n => n.reality_status === 'happened').length,
    excludedNodes: nodes.filter(n => n.reality_status === 'excluded').length,
    pendingNodes: nodes.filter(n => n.reality_status === 'pending').length,
  };
}
