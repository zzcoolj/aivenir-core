"""
Node merging service - Post-decision tree processing
Used to identify and merge nodes with semantic similarity, optimizing decision tree structure.

Functions:
1. Identify similar node groups
2. Merge nodes and reconstruct the graph structure.
3. Recalculate the final probability
"""

import json
import logging
from typing import List, Dict, Any, Optional, Set
from dataclasses import dataclass, field

from app.prompts.templates import PROMPT_MERGE_SIMILAR_NODES, render_prompt
from app.services.llm_service import LLMService, get_llm_service
from app.services.rate_limiter import wait_for_rate_limit
from app.config_llm import get_llm_config_for_task

logger = logging.getLogger(__name__)


@dataclass
class MergeGroup:
    """Merged group information"""
    group_id: str
    similar_node_ids: List[str]
    similarity_reason: str
    merged_node_label: str
    merged_node_description: str
    representative_id: str
    confidence: float


@dataclass
class NodeMergeResult:
    """Node merge result"""
    success: bool
    merge_groups: List[MergeGroup] = field(default_factory=list)
    standalone_nodes: List[str] = field(default_factory=list)
    nodes_before: int = 0
    nodes_after: int = 0
    merged_nodes: List[Dict[str, Any]] = field(default_factory=list)  # Merged nodes
    merged_edges: List[Dict[str, Any]] = field(default_factory=list)  # Side after remapping
    edges_remapped: int = 0
    end_state_probabilities_updated: bool = False
    reasoning: str = ""
    llm_call_cost: float = 0.0
    errors: List[str] = field(default_factory=list)
    merge_map: Dict[str, str] = field(default_factory=dict)  # Mapping of old node ID -> new representative node ID.


class NodeMergerService:
    """
    Node Merge Service

    Usage example:
        service = NodeMergerService()
        result = await service.merge_similar_nodes(
            nodes=all_nodes,
            edges=all_edges,
            end_states=end_states,
        )
    """

    def __init__(self, llm_service: Optional[LLMService] = None):
        self.llm_service = llm_service or get_llm_service()

    async def merge_similar_nodes(
        self,
        nodes: List[Dict[str, Any]],
        edges: List[Dict[str, Any]],
        end_states: List[Dict[str, Any]],
        confidence_threshold: float = 0.7,
        output_language: str = "English",
    ) -> NodeMergeResult:
        """
        Merge similar nodes and reconstruct the graph structure.

        Args:
            nodes: List of all nodes
            edges: All edge list
            end_states: Final list
            confidence_threshold: Merge confidence threshold (do not merge if below this value)

        Returns:
            NodeMergeResult Object
        """
        logger.info(f"Starting node merge analysis for {len(nodes)} nodes")

        if len(nodes) < 2:
            logger.info("Less than 2 nodes, skipping merge")
            return NodeMergeResult(
                success=True,
                standalone_nodes=[n.get("id") for n in nodes],
                nodes_before=len(nodes),
                nodes_after=len(nodes),
                reasoning="Too few nodes to merge"
            )

        candidate_nodes = self._merge_candidates(nodes)
        if len(candidate_nodes) < 2:
            return NodeMergeResult(
                success=True,
                standalone_nodes=[n.get("id") for n in nodes],
                nodes_before=len(nodes),
                nodes_after=len(nodes),
                reasoning="Fewer than two pending step nodes with a known graph layer",
            )

        # The LLM proposes groups; the rule layer remains the authority on
        # membership, topology and what may be persisted.
        merge_analysis = await self._analyze_similarity(
            candidate_nodes,
            edges,
            nodes,
            output_language=output_language,
        )

        if not merge_analysis["success"]:
            return NodeMergeResult(
                success=False,
                errors=merge_analysis.get("errors", []),
                nodes_before=len(nodes),
                nodes_after=len(nodes),
            )

        merge_groups, rejected_groups = self._validate_merge_groups(
            merge_analysis["merge_groups"],
            candidate_nodes,
            confidence_threshold,
        )

        if not merge_groups:
            logger.info("No merge groups met the confidence threshold")
            return NodeMergeResult(
                success=True,
                standalone_nodes=[n.get("id") for n in nodes],
                nodes_before=len(nodes),
                nodes_after=len(nodes),
                reasoning=(
                    "No topology-safe, high-confidence merges found"
                    + (f" ({'; '.join(rejected_groups)})" if rejected_groups else "")
                ),
                llm_call_cost=merge_analysis.get("cost", 0.0),
            )

        logger.info(f"Found {len(merge_groups)} merge groups with confidence >= {confidence_threshold}")

        # Step 3: Execute merge
        merged_result = self._execute_merge(nodes, edges, merge_groups)

        # End-state probabilities are scenario estimates produced before paths
        # are expanded. A structural merge must not re-estimate them by counting
        # paths in the new DAG: shared nodes would double-count alternatives.

        return NodeMergeResult(
            success=True,
            merge_groups=merge_groups,
            standalone_nodes=merge_analysis.get("standalone_nodes", []),
            nodes_before=len(nodes),
            nodes_after=len(merged_result["nodes"]),
            merged_nodes=merged_result["nodes"],  # Add merged nodes
            merged_edges=merged_result["edges"],  # Add the edges after remapping
            edges_remapped=merged_result["edges_remapped"],
            end_state_probabilities_updated=False,
            reasoning=merge_analysis.get("summary", {}).get("reasoning", ""),
            llm_call_cost=merge_analysis.get("cost", 0.0),
            merge_map=merged_result.get("merge_map", {}),  # Mapping of old node ID -> new representative node ID.
        )

    @staticmethod
    def _node_layer(node: Dict[str, Any]) -> Optional[int]:
        """Return the graph layer used to keep a merge topologically safe."""
        value = node.get("step_number", node.get("reasoning_step"))
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    def _merge_candidates(self, nodes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Only pending step nodes with a known layer may enter an LLM proposal."""
        return [
            node for node in nodes
            if node.get("node_type") == "step"
            and node.get("reality_status", "pending") == "pending"
            and self._node_layer(node) is not None
        ]

    @staticmethod
    def _compact_text(value: Any, limit: int) -> str:
        """Keep merge prompts bounded without discarding a candidate's meaning."""
        if not isinstance(value, str):
            value = str(value or "")
        normalized = " ".join(value.split())
        return normalized if len(normalized) <= limit else f"{normalized[:limit - 1]}…"

    def _validate_merge_groups(
        self,
        raw_groups: Any,
        candidate_nodes: List[Dict[str, Any]],
        confidence_threshold: float,
    ) -> tuple[List[MergeGroup], List[str]]:
        """Accept only disjoint, same-layer groups anchored to real nodes.

        A language model may identify semantic similarity, but it must not be
        able to invent IDs, merge historical nodes, or collapse different graph
        layers. Those cases can disconnect the initial node or create cycles.
        """
        node_by_id = {node.get("id"): node for node in candidate_nodes}
        used_node_ids: Set[str] = set()
        accepted: List[MergeGroup] = []
        rejected: List[str] = []

        if not isinstance(raw_groups, list):
            return [], ["merge_groups is not a list"]

        for index, raw_group in enumerate(raw_groups, start=1):
            if not isinstance(raw_group, dict):
                rejected.append(f"group {index}: not an object")
                continue

            node_ids = raw_group.get("similar_node_ids")
            merged_node = raw_group.get("merged_node")
            if not isinstance(node_ids, list) or not isinstance(merged_node, dict):
                rejected.append(f"group {index}: missing members or merged node")
                continue

            unique_ids = list(dict.fromkeys(node_ids))
            representative_id = merged_node.get("representative_id")
            try:
                confidence = float(merged_node.get("confidence"))
            except (TypeError, ValueError):
                rejected.append(f"group {index}: invalid confidence")
                continue

            if (
                len(unique_ids) < 2
                or representative_id not in unique_ids
                or any(node_id not in node_by_id for node_id in unique_ids)
                or any(node_id in used_node_ids for node_id in unique_ids)
                or confidence < confidence_threshold
                or confidence > 1
            ):
                rejected.append(f"group {index}: invalid members, overlap, or confidence")
                continue

            layers = {self._node_layer(node_by_id[node_id]) for node_id in unique_ids}
            if len(layers) != 1:
                rejected.append(f"group {index}: nodes are from different graph layers")
                continue

            label = merged_node.get("label")
            description = merged_node.get("description")
            if not isinstance(label, str) or not label.strip() or not isinstance(description, str):
                rejected.append(f"group {index}: invalid merged text")
                continue

            accepted.append(MergeGroup(
                group_id=str(raw_group.get("group_id") or f"merge-{index}"),
                similar_node_ids=unique_ids,
                similarity_reason=str(raw_group.get("similarity_reason") or ""),
                merged_node_label=label.strip(),
                merged_node_description=description.strip(),
                representative_id=representative_id,
                confidence=confidence,
            ))
            used_node_ids.update(unique_ids)

        return accepted, rejected

    async def _analyze_similarity(
        self,
        nodes: List[Dict[str, Any]],
        edges: List[Dict[str, Any]],
        graph_nodes: List[Dict[str, Any]],
        output_language: str = "English",
    ) -> Dict[str, Any]:
        """
        Call LLM to analyze node similarity.

        Returns:
            {
                "success": bool,
                "merge_groups": [...],
                "standalone_nodes": [...],
                "summary": {...},
                "cost": float,
                "errors": [...]
            }
        """
        # Give the LLM immediate topology as context. Similar wording alone is
        # insufficient: the proposed node must be the same event/decision in
        # the same causal position, not merely the same topic.
        all_nodes_by_id = {node.get("id"): node for node in graph_nodes}
        predecessors: Dict[str, List[str]] = {}
        successors: Dict[str, List[str]] = {}
        for edge in edges:
            source = edge.get("source") or edge.get("source_id")
            target = edge.get("target") or edge.get("target_id")
            if source and target:
                predecessors.setdefault(target, []).append(source)
                successors.setdefault(source, []).append(target)

        def labels(node_ids: List[str]) -> List[str]:
            return [
                self._compact_text(
                    all_nodes_by_id.get(node_id, {}).get("label", node_id),
                    120,
                )
                for node_id in node_ids
            ]

        nodes_simplified = [
            {
                "id": node.get("id"),
                "label": self._compact_text(node.get("label"), 180),
                "description": self._compact_text(node.get("description"), 360),
                "graph_layer": self._node_layer(node),
                "predecessors": labels(predecessors.get(node.get("id"), [])),
                "successors": labels(successors.get(node.get("id"), [])),
            }
            for node in nodes
        ]

        nodes_json = json.dumps(nodes_simplified, ensure_ascii=False, separators=(",", ":"))

        # Render Prompt
        prompt = render_prompt(
            PROMPT_MERGE_SIMILAR_NODES,
            nodes_json=nodes_json,
            output_language=output_language,
        )

        # Waiting rate limit
        await wait_for_rate_limit()

        # The prompt permits at most three short groups, so a large generation
        # budget only invites verbose reasoning and causes provider truncation.
        config = get_llm_config_for_task("node_merge")
        response = await self.llm_service.generate(
            prompt,
            expect_json=True,
            temperature=config.get("temperature", 0.3),  # Low temperature ensures consistency
            max_tokens=config.get("max_tokens", 4096),
            timeout=config.get("timeout", 60.0),
            # Merge is a constrained JSON classification task. Leaving
            # reasoning enabled can consume the response budget before the
            # actual merge groups are emitted on larger graphs.
            reasoning={"enabled": False},
        )

        # Some providers still exhaust a completion on internal reasoning. A
        # fresh, shorter candidate list gives one controlled recovery chance;
        # failures after that remain explicit to the caller.
        if not response.success and "incomplete: length" in (response.error or ""):
            retry_nodes_json = json.dumps(
                [
                    {
                        "id": node["id"],
                        "label": node["label"],
                        "graph_layer": node["graph_layer"],
                    }
                    for node in nodes_simplified
                ],
                ensure_ascii=False,
                separators=(",", ":"),
            )
            retry_prompt = (
                "Your prior reply exceeded the output limit. Return only the "
                "JSON object now; omit every optional field except the exact "
                "group fields in the schema.\n\n"
                + render_prompt(
                    PROMPT_MERGE_SIMILAR_NODES,
                    nodes_json=retry_nodes_json,
                    output_language=output_language,
                )
            )
            await wait_for_rate_limit()
            response = await self.llm_service.generate(
                retry_prompt,
                expect_json=True,
                temperature=config.get("temperature", 0.3),
                max_tokens=min(config.get("max_tokens", 1200), 1024),
                timeout=config.get("timeout", 60.0),
                reasoning={"enabled": False},
            )

        if not response.success:
            logger.error(f"LLM call failed: {response.error}")
            return {
                "success": False,
                "errors": [f"LLM call failed: {response.error}"],
                "cost": 0.0,
            }

        data = response.parsed_json
        if not data:
            logger.error("Failed to parse JSON response")
            return {
                "success": False,
                "errors": ["Failed to parse merge analysis JSON"],
                "cost": self.llm_service.estimate_cost(response.input_tokens, response.output_tokens),
            }

        # Verification response structure
        if "merge_groups" not in data:
            logger.error("Missing 'merge_groups' in response")
            return {
                "success": False,
                "errors": ["Invalid response structure: missing 'merge_groups'"],
                "cost": self.llm_service.estimate_cost(response.input_tokens, response.output_tokens),
            }

        if not isinstance(data["merge_groups"], list):
            return {
                "success": False,
                "errors": ["Invalid response structure: merge_groups must be a list"],
                "cost": self.llm_service.estimate_cost(response.input_tokens, response.output_tokens),
            }

        logger.info(f"LLM identified {len(data['merge_groups'])} merge groups")

        return {
            "success": True,
            "merge_groups": data.get("merge_groups", []),
            "standalone_nodes": data.get("standalone_nodes", []),
            "summary": {
                "reasoning": data.get("reasoning", ""),
            },
            "cost": self.llm_service.estimate_cost(response.input_tokens, response.output_tokens),
        }

    def _execute_merge(
        self,
        nodes: List[Dict[str, Any]],
        edges: List[Dict[str, Any]],
        merge_groups: List[MergeGroup],
    ) -> Dict[str, Any]:
        """
        Merge and reconstruct the graph structure of execution nodes

        Returns:
            {
                "nodes": [...], # Nodes after merging
                "edges": [...], # Edges after remapping
                "edges_remapped": int, # Number of edges remapped
            }
        """
        # Groups have already been validated. Keep this function deterministic:
        # it only applies a sanctioned rewrite, never decides what is similar.
        merge_map: Dict[str, str] = {}
        removed_node_ids: Set[str] = set()

        node_by_id = {n.get("id"): n for n in nodes}

        for group in merge_groups:
            representative_id = group.representative_id
            for node_id in group.similar_node_ids:
                merge_map[node_id] = representative_id
                # Only non-representative nodes need to be removed.
                if node_id != representative_id:
                    removed_node_ids.add(node_id)

        logger.info(f"Merge map: {len(merge_map)} nodes, removing {len(removed_node_ids)} nodes")

        # Create new node list
        new_nodes = []

        # Add nodes that have not been removed (including nodes that represent nodes and nodes that do not participate in merging)
        for node in nodes:
            node_id = node.get("id")
            if node_id not in removed_node_ids:
                new_nodes.append({**node})

        # Update the label and description of the node representative (they are already in new_nodes).
        for group in merge_groups:
            representative_id = group.representative_id
            # Find the representative node in new_nodes and update it.
            for node in new_nodes:
                if node.get("id") == representative_id:
                    # Update label and description
                    node["label"] = group.merged_node_label
                    node["description"] = group.merged_node_description
                    # A merged node belongs to the graph, not one arbitrary
                    # original path/end state. Preserve its provenance instead.
                    node["path_id"] = None
                    node["end_state_id"] = None
                    raw_extra_data = node.get("extra_data", "{}")
                    if isinstance(raw_extra_data, dict):
                        extra_data = dict(raw_extra_data)
                    elif isinstance(raw_extra_data, str):
                        try:
                            extra_data = json.loads(raw_extra_data) if raw_extra_data else {}
                        except json.JSONDecodeError:
                            extra_data = {}
                    else:
                        extra_data = {}
                    extra_data["merged_from"] = group.similar_node_ids
                    extra_data["merge_confidence"] = group.confidence
                    extra_data["source_path_ids"] = sorted({
                        node_by_id.get(node_id, {}).get("path_id")
                        for node_id in group.similar_node_ids
                        if node_by_id.get(node_id, {}).get("path_id")
                    })
                    extra_data["source_end_state_ids"] = sorted({
                        node_by_id.get(node_id, {}).get("end_state_id")
                        for node_id in group.similar_node_ids
                        if node_by_id.get(node_id, {}).get("end_state_id")
                    })
                    node["extra_data"] = json.dumps(extra_data)
                    break
            else:
                logger.warning(f"Representative node {representative_id} not found in new_nodes, skipping merge group")

        # Re-map the edge
        new_edges = []
        edges_remapped = 0

        for edge in edges:
            source_id = edge.get("source") or edge.get("source_id")  # Compatible with two formats
            target_id = edge.get("target") or edge.get("target_id")  # Compatible with two formats

            # Mapped to a new node ID.
            new_source_id = merge_map.get(source_id, source_id)
            new_target_id = merge_map.get(target_id, target_id)

            # Check if remapping is required
            if new_source_id != source_id or new_target_id != target_id:
                edges_remapped += 1

            # Avoid self-looping (nodes after merging may point to themselves)
            if new_source_id == new_target_id:
                logger.debug(f"Skipping self-loop edge: {new_source_id} -> {new_target_id}")
                continue

            # Keep the first edge's probability. There is no valid generic way
            # to aggregate conditional probabilities after collapsing paths.
            if not any(e["source"] == new_source_id and e["target"] == new_target_id for e in new_edges):
                # Create a new edge (using the "source" and "target" fields)
                new_edge = {**edge}
                new_edge["source"] = new_source_id
                new_edge["target"] = new_target_id
                # Remove old field (if exists)
                new_edge.pop("source_id", None)
                new_edge.pop("target_id", None)
                new_edges.append(new_edge)

        logger.info(f"Merged {len(nodes)} nodes -> {len(new_nodes)} nodes")
        logger.info(f"Remapped {edges_remapped} edges, {len(edges)} -> {len(new_edges)} edges")

        # Same-layer validation makes a new cycle impossible for generated
        # paths; retain the defensive detector for imported/manual graphs.
        from app.services.cycle_detection_service import detect_and_mark_cycles
        new_edges, cycle_result = detect_and_mark_cycles(new_nodes, new_edges)
        if cycle_result.has_cycles:
            logger.info(
                f"Post-merge cycle detection: {cycle_result.cycle_edges_count} cycle edge(s)"
            )

        return {
            "nodes": new_nodes,
            "edges": new_edges,
            "edges_remapped": edges_remapped,
            "merge_map": merge_map,  # Mapping of old node ID -> new representative node ID.
            "cycle_info": {
                "has_cycles": cycle_result.has_cycles,
                "cycle_count": len(cycle_result.cycles),
            }
        }


# ============================================================================
# Convenient function
# ============================================================================

_default_service: Optional[NodeMergerService] = None


def get_node_merger_service() -> NodeMergerService:
    """Get default node merge service (single instance)"""
    global _default_service
    if _default_service is None:
        _default_service = NodeMergerService()
    return _default_service


async def quick_merge_nodes(
    nodes: List[Dict[str, Any]],
    edges: List[Dict[str, Any]],
    end_states: List[Dict[str, Any]],
) -> NodeMergeResult:
    """Quick merge nodes (using default configuration)"""
    service = get_node_merger_service()
    return await service.merge_similar_nodes(nodes, edges, end_states)
