"""
Loop edge detection service
Use DFS to detect the loop in the diagram and mark the edges that form the loop.
"""

import json
import logging
from typing import List, Dict, Set, Tuple, Optional
from dataclasses import dataclass, field
from collections import defaultdict

logger = logging.getLogger(__name__)


@dataclass
class CycleInfo:
    """Circular information"""
    cycle_path: List[str]  # Forming a cyclic node path
    cycle_edge_id: str     # The side forming the loop ID.
    cycle_type: str        # Cycle type: 'self_loop', 'feedback', 'iteration'


@dataclass
class CycleDetectionResult:
    """Loop detection results"""
    has_cycles: bool
    cycles: List[CycleInfo] = field(default_factory=list)
    cycle_edge_ids: Set[str] = field(default_factory=set)
    total_edges: int = 0
    cycle_edges_count: int = 0


class CycleDetectionService:
    """
    Loop edge detection service

    Uses DFS to detect cycles in directed graphs and identify the edges that form cycles (back edges).
    """

    def detect_cycles(
        self,
        nodes: List[Dict],
        edges: List[Dict],
    ) -> CycleDetectionResult:
        """
        Detect all cycles in the detection diagram.

        Using DFS to traverse and detect the loop, and mark all edges on the loop path (not only the back edge).

        Args:
            nodes: Node list, each node must have an 'id' field.
            edges: edge list, each edge needs to have 'id', 'source'/'source_id', 'target'/'target_id' fields.

        Returns:
            CycleDetectionResult: Contains all detected cyclic information.
        """
        # Build adjacency table: node_id -> [(target_id, edge_id), ...]
        graph: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
        # Side lookup table: (source, target) -> edge_id
        edge_lookup: Dict[Tuple[str, str], str] = {}

        for edge in edges:
            source = edge.get("source") or edge.get("source_id")
            target = edge.get("target") or edge.get("target_id")
            edge_id = edge.get("id")

            if source and target and edge_id:
                graph[source].append((target, edge_id))
                edge_lookup[(source, target)] = edge_id

        # DFS Status
        cycles: List[CycleInfo] = []
        visited: Set[str] = set()
        rec_stack: Set[str] = set()  # Recursive stack (nodes on the current DFS path)
        path: List[str] = []          # Current path
        path_edges: List[str] = []    # Edge on the current path ID.

        def dfs(node: str) -> None:
            """DFS Traverse detection loop"""
            visited.add(node)
            rec_stack.add(node)
            path.append(node)

            for neighbor, edge_id in graph[node]:
                if neighbor not in visited:
                    # Not visited before, continue DFS.
                    path_edges.append(edge_id)
                    dfs(neighbor)
                    path_edges.pop()
                elif neighbor in rec_stack:
                    # Found back edge! Forming a loop.
                    # Find the position of the starting point of the loop in the path.
                    try:
                        cycle_start_idx = path.index(neighbor)
                        cycle_path = path[cycle_start_idx:] + [neighbor]
                        # Collect all edges on the cycle path (including back edge)
                        cycle_edges = path_edges[cycle_start_idx:] + [edge_id]
                    except ValueError:
                        cycle_path = [node, neighbor]
                        cycle_edges = [edge_id]

                    # Confirm cycle type
                    cycle_len = len(cycle_path) - 1  # Remove duplicate starting points
                    if node == neighbor:
                        cycle_type = "self_loop"
                    elif cycle_len == 2:
                        cycle_type = "feedback"  # A -> B -> A
                    else:
                        cycle_type = "iteration"  # Multi-node loop

                    # Creates CycleInfo for each edge in the loop (marks all edges participating in the loop)
                    for ce_id in cycle_edges:
                        cycles.append(CycleInfo(
                            cycle_path=cycle_path,
                            cycle_edge_id=ce_id,
                            cycle_type=cycle_type,
                        ))

                    logger.debug(
                        f"Detected cycle: {' -> '.join(cycle_path)} "
                        f"(type: {cycle_type}, edges: {cycle_edges})"
                    )

            path.pop()
            rec_stack.remove(node)

        # Execute DFS on all nodes (for handling disconnected graphs)
        node_ids = {n.get("id") for n in nodes if n.get("id")}
        # Also includes side and middle references but may not be nodes in the nodes list.
        for edge in edges:
            source = edge.get("source") or edge.get("source_id")
            target = edge.get("target") or edge.get("target_id")
            if source:
                node_ids.add(source)
            if target:
                node_ids.add(target)

        # Sort to ensure a deterministic result.
        for node_id in sorted(node_ids):
            if node_id and node_id not in visited:
                dfs(node_id)

        # Collect cyclic edge ID (de-duplicate)
        cycle_edge_ids = {c.cycle_edge_id for c in cycles}

        result = CycleDetectionResult(
            has_cycles=len(cycles) > 0,
            cycles=cycles,
            cycle_edge_ids=cycle_edge_ids,
            total_edges=len(edges),
            cycle_edges_count=len(cycle_edge_ids),
        )

        if result.has_cycles:
            logger.info(
                f"Cycle detection complete: found {result.cycle_edges_count} cycle edge(s) "
                f"in {result.total_edges} total edges"
            )

        return result

    def mark_cycle_edges(
        self,
        edges: List[Dict],
        cycle_result: CycleDetectionResult,
    ) -> List[Dict]:
        """
        Marking circular edge

        Add the is_cycle_edge and cycle_info fields for each edge.

        Args:
            edges: edge list
            cycle_result: Cyclic detection results

        Returns:
            The updated side list has added the is_cycle_edge and cycle_info fields.
        """
        # Create edge ID -> Mapping of information in a loop
        edge_cycle_info: Dict[str, Dict] = {}
        for cycle in cycle_result.cycles:
            if cycle.cycle_edge_id not in edge_cycle_info:
                edge_cycle_info[cycle.cycle_edge_id] = {
                    "cycle_path": cycle.cycle_path,
                    "cycle_type": cycle.cycle_type,
                }

        # Update edge
        updated_edges = []
        for edge in edges:
            edge_id = edge.get("id")
            is_cycle = edge_id in cycle_result.cycle_edge_ids

            updated_edge = {**edge}
            updated_edge["is_cycle_edge"] = is_cycle
            if is_cycle and edge_id in edge_cycle_info:
                updated_edge["cycle_info"] = json.dumps(
                    edge_cycle_info[edge_id],
                    ensure_ascii=False
                )
            else:
                updated_edge["cycle_info"] = None

            updated_edges.append(updated_edge)

        return updated_edges


# Single instance
_cycle_detection_service: Optional[CycleDetectionService] = None


def get_cycle_detection_service() -> CycleDetectionService:
    """Get a single-instance service order for cyclic detection"""
    global _cycle_detection_service
    if _cycle_detection_service is None:
        _cycle_detection_service = CycleDetectionService()
    return _cycle_detection_service


def detect_and_mark_cycles(
    nodes: List[Dict],
    edges: List[Dict],
) -> Tuple[List[Dict], CycleDetectionResult]:
    """
    Convenient function: Detect and mark loop edges

    Args:
        nodes: Node list
        edges: edge list

    Returns:
        (Side list marked, detection results)
    """
    service = get_cycle_detection_service()
    result = service.detect_cycles(nodes, edges)

    if result.has_cycles:
        marked_edges = service.mark_cycle_edges(edges, result)
        return marked_edges, result
    else:
        # No loop, still need to add the is_cycle_edge=False field.
        marked_edges = [
            {**e, "is_cycle_edge": False, "cycle_info": None}
            for e in edges
        ]
        return marked_edges, result
