"""
Linear Reasoning Service - Linear Reasoning Workflow

implements a linear reasoning mode that enables gradual evolution, suitable for scenarios with continuous development and incomplete information (such as international news analysis and stock tracking).

Workflow:
1. initialize_linear_simulation - Initialize linear reasoning (create starting node)
2. generate_next_steps_node - Generate the next possible developments from the current frontier.
3. merge_similar_nodes_node - Merge similar nodes (optional)

Note: This mode has no concept of an end; the tree can grow infinitely.
"""

import json
import logging
import uuid
from typing import TypedDict, List, Dict, Any, Optional
from dataclasses import dataclass, field
from datetime import datetime

from langgraph.graph import StateGraph, END

from app.config_llm import (
    get_llm_config_for_task,
    LinearReasoningDefaults,
    LinearReasoningLLM,
    NodeMergeConfig,
)
from app.prompts.templates import (
    PROMPT_LINEAR_GENERATE_NEXT_STEPS,
    PROMPT_LINEAR_DETECT_END_STATE,
    render_prompt,
)
from app.prompts.utils import infer_output_language
from app.services.llm_service import get_llm_service
from app.services.rate_limiter import wait_for_rate_limit
from app.services.node_merger_service import get_node_merger_service

logger = logging.getLogger(__name__)


# ============================================================================
# State Definition
# ============================================================================

class LinearGraphState(TypedDict):
    """Linear reasoning LangGraph state definition"""
    # Input
    project_id: str
    context: str

    # Configuration
    max_total_steps: int
    max_branches_per_step: int
    merge_frequency: int  # Merge once for every N steps (0=disable)
    detect_end_states: bool
    end_state_probability_threshold: float

    # Status
    current_step: int
    current_frontier: List[str]  # Current frontier node IDs

    # Picture data
    nodes: List[Dict[str, Any]]
    edges: List[Dict[str, Any]]
    detected_end_states: List[str]  # Nodes IDs have been detected as terminal nodes.

    # Metadata
    llm_calls: List[Dict[str, Any]]
    errors: List[str]


@dataclass
class LinearStepResult:
    """Single step simulation results"""
    success: bool
    step_number: int = 0
    new_nodes: List[Dict[str, Any]] = field(default_factory=list)
    new_edges: List[Dict[str, Any]] = field(default_factory=list)
    new_frontier: List[str] = field(default_factory=list)
    merged_count: int = 0
    llm_calls: List[Dict[str, Any]] = field(default_factory=list)
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    errors: List[str] = field(default_factory=list)


@dataclass
class LinearSimulationResult:
    """Complete linear reasoning results"""
    success: bool
    nodes: List[Dict[str, Any]] = field(default_factory=list)
    edges: List[Dict[str, Any]] = field(default_factory=list)
    current_frontier: List[str] = field(default_factory=list)
    detected_end_states: List[str] = field(default_factory=list)
    current_step: int = 0
    llm_calls: List[Dict[str, Any]] = field(default_factory=list)
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    errors: List[str] = field(default_factory=list)


# ============================================================================
# Auxiliary function
# ============================================================================

def generate_node_id() -> str:
    """Generated node ID"""
    return str(uuid.uuid4())


def format_reality_info(checkpoints: Optional[List[Dict]]) -> str:
    """
    Format the RealityCheckpoint list as prompt context.

    Args:
        checkpoints: RealityCheckpoint record list

    Returns:
        Formatted string, used for LLM prompt.
    """
    if not checkpoints:
        return "No reality-review information."

    type_map = {
        "confirmed": "The user confirmed that this step happened.",
        "modified": "The user said this step happened with changes.",
        "rejected": "The user said this step did not happen or differed materially.",
        # The type of end state mode is also compatible with processing.
        "better": "The actual outcome was better than expected.",
        "expected": "The actual outcome matched expectations.",
        "worse": "The actual outcome was worse than expected.",
        "different": "The actual outcome was materially different.",
    }

    lines = []
    for cp in checkpoints:
        outcome_type = cp.get("outcome_type", "")
        type_desc = type_map.get(outcome_type, outcome_type)
        lines.append(f"**Review status**: {type_desc}")

        if cp.get("actual_outcome"):
            lines.append(f"**Actual outcome**: {cp['actual_outcome']}")
        if cp.get("user_notes"):
            lines.append(f"**User notes**: {cp['user_notes']}")
        if cp.get("new_facts"):
            facts = cp["new_facts"]
            if isinstance(facts, str):
                try:
                    facts = json.loads(facts)
                except:
                    facts = [facts]
            if facts:
                lines.append(f"**New facts**: {', '.join(facts)}")
        lines.append("")  # Airspace separation

    return "\n".join(lines).strip() if lines else "No reality-review information."


def format_event_timeline(nodes: List[Dict], edges: List[Dict], target_node_id: str) -> str:
    """
    Format event timeline (the path from the starting point to the target node)
    """
    if not nodes:
        return "No prior events."

    # Find the target node
    target_node = next((n for n in nodes if n.get("id") == target_node_id), None)
    if not target_node:
        return "Target node not found."

    # Build parent-child relationships (compatible with both source_id/target_id and source/target formats)
    parent_map = {}
    for edge in edges:
        target = edge.get("target_id") or edge.get("target")
        source = edge.get("source_id") or edge.get("source")
        if target and source:
            parent_map[target] = source

    # Trace path
    path = []
    current_id = target_node_id
    visited = set()

    while current_id and current_id not in visited:
        visited.add(current_id)
        node = next((n for n in nodes if n.get("id") == current_id), None)
        if node:
            path.append(node)
        current_id = parent_map.get(current_id)

    path.reverse()

    if not path:
        return "No prior events."

    # Formatting
    timeline_parts = []
    for i, node in enumerate(path):
        step = node.get("reasoning_step", i + 1)
        label = node.get("label", "Unknown event")
        prob = node.get("probability", 0)
        timeline_parts.append(f"[Step {step}] {label} (probability: {prob:.0%})")

    return "\n".join(timeline_parts)


# ============================================================================
# Core services
# ============================================================================

class LinearReasoningService:
    """Linear Reasoning Service"""

    def __init__(self):
        self.llm_service = get_llm_service()

    async def initialize(
        self,
        project_id: str,
        context: str,
        config: Optional[Dict] = None,
        initialization: Optional[Dict] = None,
    ) -> LinearSimulationResult:
        """
        Initialize linear reasoning

        Create starting node, set initial state
        """
        if initialization is not None:
            from app.services.linear_kg_service import KGLinearService
            generator = KGLinearService()
            try:
                node = await generator.initial(initialization)
                return LinearSimulationResult(success=True, nodes=[node], current_frontier=[node['id']], llm_calls=generator.calls,
                    total_tokens=sum(c['input_tokens']+c['output_tokens'] for c in generator.calls),
                    total_cost_usd=sum(c['cost_usd'] for c in generator.calls))
            except Exception as exc:
                return LinearSimulationResult(success=False, errors=[str(exc)], llm_calls=generator.calls)
        logger.info(f"Initializing linear reasoning for project {project_id}")

        # Using configuration or default values
        cfg = config or {}
        max_branches = cfg.get("max_branches_per_step", LinearReasoningDefaults.MAX_BRANCHES_PER_STEP)

        output_language = infer_output_language(context)
        initial_copy = {
            "English": ("Starting point", "Initial situation supplied by the user"),
            "French": ("Point de départ", "Situation initiale fournie par l’utilisateur"),
            "Chinese": ("当前状态", "基于用户描述的初始情境"),
        }
        initial_label, initial_description = initial_copy.get(
            output_language,
            initial_copy["English"],
        )

        # Create an initial node (the initial node represents the current reality, so reality_status = "happened")
        initial_node = {
            "id": generate_node_id(),
            "label": initial_label,
            "description": initial_description,
            "node_type": "initial",
            "probability": 1.0,
            "reasoning_step": 0,
            "is_frontier": True,
            "reality_status": "happened",
        }

        return LinearSimulationResult(
            success=True,
            nodes=[initial_node],
            edges=[],
            current_frontier=[initial_node["id"]],
            detected_end_states=[],
            current_step=0,
            llm_calls=[],
            total_tokens=0,
            total_cost_usd=0.0,
            errors=[],
        )

    async def advance_one_step(
        self,
        project_id: str,
        context: str,
        nodes: List[Dict],
        edges: List[Dict],
        current_frontier: List[str],
        current_step: int,
        config: Optional[Dict] = None,
        reality_checkpoints: Optional[List[Dict]] = None,
        initialization: Optional[Dict] = None,
    ) -> LinearStepResult:
        """
        Push forward

        Generate the next possible developments from each node of the current frontier.

        Args:
            reality_checkpoints: List of real-check points marked by users, including outcome_type, actual_outcome, etc.
        """
        if initialization is not None:
            from app.services.linear_kg_service import KGLinearService
            generator = KGLinearService()
            try:
                new_nodes, new_edges = await generator.next(nodes, current_frontier, current_step,
                    (config or {}).get('max_branches_per_step', 3))
                return LinearStepResult(success=True, step_number=current_step+1, new_nodes=new_nodes,
                    new_edges=new_edges, new_frontier=[n['id'] for n in new_nodes], llm_calls=generator.calls,
                    total_tokens=sum(c['input_tokens']+c['output_tokens'] for c in generator.calls),
                    total_cost_usd=sum(c['cost_usd'] for c in generator.calls))
            except Exception as exc:
                return LinearStepResult(success=False, errors=[str(exc)], llm_calls=generator.calls)
        logger.info(f"Advancing step {current_step + 1} for project {project_id}")

        cfg = config or {}
        max_branches = cfg.get("max_branches_per_step", LinearReasoningDefaults.MAX_BRANCHES_PER_STEP)
        merge_frequency = cfg.get("merge_frequency", LinearReasoningDefaults.MERGE_FREQUENCY)
        # Note: The linear reasoning mode has removed the endpoint detection configuration.

        new_step = current_step + 1
        all_new_nodes = []
        all_new_edges = []
        new_frontier = []
        all_llm_calls = []
        total_tokens = 0
        errors = []

        # Generate the next step for each frontier node.
        for frontier_id in current_frontier:
            frontier_node = next((n for n in nodes if n.get("id") == frontier_id), None)
            if not frontier_node:
                errors.append(f"Frontier node {frontier_id} not found")
                continue

            # Generate the next step
            logger.info(f"Generating next steps from node: {frontier_node.get('label')}")

            # Waiting rate limit
            await wait_for_rate_limit()

            # Formatting event timeline
            event_timeline = format_event_timeline(nodes, edges, frontier_id)

            # Format and review information (if any)
            reality_info = format_reality_info(reality_checkpoints)

            # Prepare Prompt
            prompt = render_prompt(
                PROMPT_LINEAR_GENERATE_NEXT_STEPS,
                context=context,
                event_timeline=event_timeline,
                reality_info=reality_info,
                current_node_label=frontier_node.get("label", ""),
                current_node_description=frontier_node.get("description", ""),
                current_probability=frontier_node.get("probability", 1.0),
                max_branches=max_branches,
                step_number=new_step,
                output_language=infer_output_language(context),
            )

            # Call LLM
            llm_config = get_llm_config_for_task("linear_step_generation")
            response = await self.llm_service.generate(
                prompt,
                expect_json=True,
                temperature=llm_config["temperature"],
                max_tokens=llm_config["max_tokens"],
                timeout=llm_config["timeout"],
                reasoning={"enabled": False},
            )

            # Record calls
            call_record = {
                "node": "linear_generate_next_steps",
                "model": self.llm_service.model,
                "from_node_id": frontier_id,
                "step_number": new_step,
                "success": response.success,
                "input_tokens": response.input_tokens,
                "output_tokens": response.output_tokens,
                "cost_usd": response.reported_cost_usd or 0.0,
                "latency_ms": response.latency_ms,
            }
            all_llm_calls.append(call_record)
            total_tokens += response.input_tokens + response.output_tokens

            if not response.success:
                errors.append(f"Step generation failed from {frontier_node.get('label')}: {response.error}")
                continue

            # Analysis results
            data = response.parsed_json
            if not data or "next_steps" not in data:
                errors.append(f"Failed to parse next steps JSON from {frontier_node.get('label')}")
                continue

            next_steps = data.get("next_steps", [])[:max_branches]
            parent_prob = frontier_node.get("probability", 1.0)

            for step in next_steps:
                # Create a new node
                node_id = generate_node_id()
                step_prob = step.get("probability", 0.33) * parent_prob

                new_node = {
                    "id": node_id,
                    "label": step.get("label", ""),
                    "description": step.get("description", ""),
                    "node_type": "step",  # Linear reasoning mode with no concept of an end.
                    "probability": step_prob,
                    "reasoning_step": new_step,
                    "is_frontier": True,  # All new nodes are frontier.
                    "reality_status": "pending",
                    "extra_data": json.dumps({
                        "key_indicators": step.get("key_indicators", []),
                        "estimated_duration": step.get("estimated_duration", ""),
                    }, ensure_ascii=False),
                }
                all_new_nodes.append(new_node)

                # Create a border
                new_edge = {
                    "id": generate_node_id(),
                    "source_id": frontier_id,
                    "target_id": node_id,
                    "probability": step.get("probability", 0.33),
                }
                all_new_edges.append(new_edge)

                # All new nodes are added to frontier (no terminal detection)
                new_frontier.append(node_id)

        # Update the status of is_frontier at the original frontier node.
        for node in nodes:
            if node.get("id") in current_frontier:
                node["is_frontier"] = False

        # Note: The terminal detection in the linear reasoning mode has been removed, and the tree can grow infinitely.

        # Optional: Node merging
        merged_count = 0
        if merge_frequency > 0 and new_step % merge_frequency == 0:
            # Merge new and old nodes
            all_nodes_for_merge = nodes + all_new_nodes
            all_edges_for_merge = edges + all_new_edges

            merge_result = await self._merge_similar_nodes(
                all_nodes_for_merge,
                all_edges_for_merge,
                context,
            )
            if merge_result["success"]:
                merged_count = merge_result.get("merged_count", 0)
                all_llm_calls.extend(merge_result.get("llm_calls", []))

                if merged_count > 0:
                    # Merge actually happened — extract only NEW nodes from result
                    merged_all_nodes = merge_result.get("merged_nodes", all_nodes_for_merge)
                    merged_all_edges = merge_result.get("merged_edges", all_edges_for_merge)
                    merge_map = merge_result.get("merge_map", {})

                    old_node_ids = {n.get("id") for n in nodes}
                    all_new_nodes = [n for n in merged_all_nodes if n.get("id") not in old_node_ids]

                    old_edge_ids = {e.get("id") for e in edges}
                    all_new_edges = [e for e in merged_all_edges if e.get("id") not in old_edge_ids]

                    # Update frontier: map merged frontier nodes to their representatives
                    all_merged_node_ids = {n.get("id") for n in merged_all_nodes}
                    updated_frontier = set()
                    for fid in new_frontier:
                        # If the frontier node is merged and mapped to the representative node.
                        mapped_id = merge_map.get(fid, fid)
                        if mapped_id in all_merged_node_ids:
                            updated_frontier.add(mapped_id)
                    new_frontier = list(updated_frontier)
                # If merged_count == 0, keep original all_new_nodes/all_new_edges unchanged

        # Detect and mark the loop edge
        from app.services.cycle_detection_service import detect_and_mark_cycles
        all_nodes_combined = nodes + all_new_nodes
        all_edges_combined = edges + all_new_edges
        _, cycle_result = detect_and_mark_cycles(all_nodes_combined, all_edges_combined)
        if cycle_result.has_cycles:
            logger.info(
                f"Linear step {new_step}: detected {cycle_result.cycle_edges_count} cycle edge(s)"
            )
            # Only mark the new edge
            all_new_edges, _ = detect_and_mark_cycles(all_nodes_combined, all_new_edges)

        return LinearStepResult(
            success=len(errors) == 0 or len(all_new_nodes) > 0,
            step_number=new_step,
            new_nodes=all_new_nodes,
            new_edges=all_new_edges,
            new_frontier=new_frontier,
            merged_count=merged_count,
            llm_calls=all_llm_calls,
            total_tokens=total_tokens,
            total_cost_usd=sum(call.get("cost_usd", 0.0) for call in all_llm_calls),
            errors=errors,
        )

    async def _detect_end_states(
        self,
        context: str,
        stakeholders_summary: str,
        nodes: List[Dict],
        edges: List[Dict],
        candidate_ids: List[str],
        threshold: float,
    ) -> tuple[List[str], List[Dict]]:
        """
        Detect which of the candidate nodes are in the terminal state.
        """
        detected = []
        llm_calls = []

        for node_id in candidate_ids:
            node = next((n for n in nodes if n.get("id") == node_id), None)
            if not node:
                continue

            await wait_for_rate_limit()

            event_timeline = format_event_timeline(nodes, edges, node_id)

            prompt = render_prompt(
                PROMPT_LINEAR_DETECT_END_STATE,
                context=context,
                node_label=node.get("label", ""),
                node_description=node.get("description", ""),
                node_probability=node.get("probability", 0),
                step_number=node.get("reasoning_step", 0),
                event_timeline=event_timeline,
                stakeholders_summary=stakeholders_summary,
            )

            llm_config = get_llm_config_for_task("linear_end_state_detection")
            response = await self.llm_service.generate(
                prompt,
                expect_json=True,
                temperature=llm_config["temperature"],
                max_tokens=llm_config["max_tokens"],
                timeout=llm_config["timeout"],
            )

            call_record = {
                "node": "linear_detect_end_state",
                "model": self.llm_service.model,
                "target_node_id": node_id,
                "success": response.success,
                "input_tokens": response.input_tokens,
                "output_tokens": response.output_tokens,
                "cost_usd": response.reported_cost_usd or 0.0,
                "latency_ms": response.latency_ms,
            }
            llm_calls.append(call_record)

            if response.success and response.parsed_json:
                data = response.parsed_json
                is_end = data.get("is_end_state", False)
                confidence = data.get("confidence", 0)

                if is_end and confidence >= threshold:
                    detected.append(node_id)
                    logger.info(
                        f"Detected end state: {node.get('label')} "
                        f"(confidence: {confidence:.2f}, type: {data.get('end_state_type')})"
                    )

        return detected, llm_calls

    async def _merge_similar_nodes(
        self,
        nodes: List[Dict],
        edges: List[Dict],
        context: str,
    ) -> Dict[str, Any]:
        """
        Call node merge service merges similar nodes.
        """
        try:
            merger_service = get_node_merger_service()

            # Filter out nodes of the initial and end_state types (only merge step nodes)
            step_nodes = [n for n in nodes if n.get("node_type") == "step"]

            if len(step_nodes) < 2:
                return {
                    "success": True,
                    "merged_count": 0,
                    "merged_nodes": nodes,
                    "merged_edges": edges,
                    "llm_calls": [],
                }

            result = await merger_service.merge_similar_nodes(
                nodes=step_nodes,
                edges=edges,
                end_states=[],  # Linear mode has no predefined endpoint.
                confidence_threshold=NodeMergeConfig.CONFIDENCE_THRESHOLD,
                output_language=infer_output_language(context),
            )

            if result.success:
                # The merged result only includes the step node; you need to add the initial and end_state nodes back.
                non_step_nodes = [n for n in nodes if n.get("node_type") != "step"]
                merged_nodes = non_step_nodes + result.merged_nodes

                return {
                    "success": True,
                    "merged_count": result.nodes_before - result.nodes_after,
                    "merged_nodes": merged_nodes,
                    "merged_edges": result.merged_edges,
                    "llm_calls": [{
                        "node": "node_merge",
                        "cost_usd": result.llm_call_cost,
                    }] if result.llm_call_cost > 0 else [],
                }

            return {
                "success": False,
                "errors": result.errors,
                "merged_nodes": nodes,
                "merged_edges": edges,
                "llm_calls": [],
            }

        except Exception as e:
            logger.error(f"Node merge failed: {e}")
            return {
                "success": False,
                "errors": [str(e)],
                "merged_nodes": nodes,
                "merged_edges": edges,
                "llm_calls": [],
            }


# ============================================================================
# Service single instance
# ============================================================================

_linear_reasoning_service: Optional[LinearReasoningService] = None


def get_linear_reasoning_service() -> LinearReasoningService:
    """Get a linear reasoning service single instance"""
    global _linear_reasoning_service
    if _linear_reasoning_service is None:
        _linear_reasoning_service = LinearReasoningService()
    return _linear_reasoning_service
