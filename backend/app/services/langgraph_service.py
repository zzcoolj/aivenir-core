"""
LangGraph Service - Predictive workflow with ultimate priority
Implementing the core logic of End State First.

Workflow:
1. generate_end_states_node - Generates 3-5 possible end state scenarios based on Context
2. generate_paths_node - Generate arrival paths for each endpoint.
3. (Stage 3) regenerate_from_reality_node - Re-generated based on real labels
"""

import asyncio
import json
import logging
import math
import time
import uuid
from typing import TypedDict, List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field

from langgraph.graph import StateGraph, END

from app.config import settings
from app.config_llm import get_llm_config_for_task, NodeMergeConfig, GenerationConfig
from app.prompts.templates import (
    PROMPT_GENERATE_END_STATES,
    PROMPT_GENERATE_PATHS,
    render_prompt,
)
from app.prompts.utils import (
    format_stakeholders_summary,
    format_key_indicators,
    infer_output_language,
    validate_json_structure,
)
from app.services.llm_service import LLMService, LLMResponse, get_llm_service
from app.services.rate_limiter import get_rate_limiter, wait_for_rate_limit
from app.services.node_merger_service import NodeMergerService, get_node_merger_service

logger = logging.getLogger(__name__)


# ============================================================================
# State Definition
# ============================================================================

class GraphState(TypedDict):
    """LangGraph Status definition"""
    # Input
    project_id: str
    context: str
    stakeholders: List[Dict[str, Any]]

    # Configuration
    max_end_states: int
    num_paths_per_end_state: int
    max_path_depth: int
    enable_node_merge: bool  # Is node merging enabled?
    style_prefix: Optional[str]  # Image text style prefix (used only in Demo mode)

    # Intermediate result
    end_states: List[Dict[str, Any]]
    paths: List[Dict[str, Any]]
    nodes: List[Dict[str, Any]]  # All nodes (including step nodes and endpoint nodes)
    edges: List[Dict[str, Any]]  # All sides

    # Metadata
    llm_calls: List[Dict[str, Any]]  # Records all LLM calls
    errors: List[str]

    # Control flow
    current_end_state_index: int


@dataclass
class SimulationResult:
    """Simulation results"""
    success: bool
    end_states: List[Dict[str, Any]] = field(default_factory=list)
    paths: List[Dict[str, Any]] = field(default_factory=list)
    nodes: List[Dict[str, Any]] = field(default_factory=list)
    edges: List[Dict[str, Any]] = field(default_factory=list)
    llm_calls: List[Dict[str, Any]] = field(default_factory=list)
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    errors: List[str] = field(default_factory=list)
    node_merge_result: Optional[Dict[str, Any]] = None  # Node merge result


# ============================================================================
# Auxiliary function
# ============================================================================

def _remap_path_step_ids(paths: List[Dict[str, Any]], end_state_id: str) -> None:
    """
    Re-map the step ID in the path and add the end_state prefix to ensure uniqueness.

    LLM When generating a path for each end state, the same step ID mode is used (such as step-1-1, step-2-1),
    This will cause the shared node ID to be used by different end states, resulting in conflicts.
    This function adds the end_state prefix to each step ID to ensure global uniqueness.

    Args:
        paths: Path list (will be modified in place)
        end_state_id: Final result ID, used to generate a unique prefix.
    """
    # Extract the short prefix of end_state_id.
    # Supports two formats:
    # - Old format "end-state-1" -> "es1"
    # - UUID format "a1b2c3d4-..." -> "es-a1b2c3d4" (take the first 8 digits)
    if end_state_id.startswith("end-state-"):
        es_prefix = end_state_id.replace("end-state-", "es")
    else:
        # UUID format, take the first 8 digits as the prefix.
        es_prefix = f"es-{end_state_id[:8]}"

    for path in paths:
        path["end_state_id"] = end_state_id

        # Re-map path ID
        old_path_id = path.get("id", "")
        path["id"] = f"{es_prefix}-{old_path_id}"

        # Re-map each step's ID and dependencies
        steps = path.get("steps", [])
        id_mapping = {}  # Old ID -> New ID

        for step in steps:
            old_step_id = step.get("id", "")
            new_step_id = f"{es_prefix}-{old_step_id}"
            id_mapping[old_step_id] = new_step_id
            step["id"] = new_step_id

        # Update dependencies references
        for step in steps:
            if "dependencies" in step:
                step["dependencies"] = [
                    id_mapping.get(dep, dep) for dep in step["dependencies"]
                ]


# ============================================================================
# Node function
# ============================================================================

async def generate_end_states_node(state: GraphState) -> GraphState:
    """
    Node 1: Generate the end result

    Input: context, stakeholders
    Output: end_states
    """
    start_time = time.time()
    logger.info(f"Generating end states for project {state['project_id']}")

    # Waiting rate limit
    await wait_for_rate_limit()

    # Prepare Prompt
    stakeholders_summary = format_stakeholders_summary(state["stakeholders"])

    prompt = render_prompt(
        PROMPT_GENERATE_END_STATES,
        context=state["context"],
        stakeholders_summary=stakeholders_summary,
        max_end_states=state["max_end_states"],
        output_language=infer_output_language(state["context"]),
    )

    # Application style prefix (Demo mode only)
    if state.get("style_prefix"):
        prompt = state["style_prefix"] + prompt

    # Call LLM (using unified configuration - app/config_llm.py)
    llm_service = get_llm_service()
    config = get_llm_config_for_task("end_states")
    response = await llm_service.generate(
        prompt,
        expect_json=True,
        temperature=config["temperature"],
        max_tokens=config["max_tokens"],
        timeout=config["timeout"],
        reasoning={"enabled": False},
    )

    # Record calls
    call_record = {
        "node": "generate_end_states",
        "model": llm_service.model,
        "success": response.success,
        "input_tokens": response.input_tokens,
        "output_tokens": response.output_tokens,
        "cost_usd": response.reported_cost_usd or 0.0,
        "latency_ms": response.latency_ms,
    }
    state["llm_calls"].append(call_record)

    if not response.success:
        state["errors"].append(f"End states generation failed: {response.error}")
        return state

    # Analysis results
    data = response.parsed_json
    if not data:
        state["errors"].append("Failed to parse end states JSON")
        return state

    # Verification structure
    errors = validate_json_structure(data, ["end_states"])
    if errors:
        state["errors"].extend(errors)
        return state

    # Extraction of the final outcome
    end_states = data.get("end_states", [])[: state["max_end_states"]]

    # Verify and normalize the mutually exclusive final probabilities when the model deviation allows for an acceptable error.
    probabilities = [es.get("probability") for es in end_states]
    if any(
        not isinstance(probability, (int, float))
        or isinstance(probability, bool)
        or not math.isfinite(probability)
        or probability < 0
        or probability > 1
        for probability in probabilities
    ):
        state["errors"].append("End state probabilities must be finite non-negative numbers")
        return state

    total_prob = sum(probabilities)
    if total_prob <= 0:
        state["errors"].append("End state probabilities must have a positive total")
        return state

    if not (0.95 <= total_prob <= 1.05):
        logger.warning(
            "End state probabilities sum to %s; normalizing mutually exclusive outcomes",
            total_prob,
        )
        normalized = [round(probability / total_prob, 6) for probability in probabilities]
        normalized[-1] = round(1.0 - sum(normalized[:-1]), 6)
        for end_state, probability in zip(end_states, normalized):
            end_state["probability"] = probability

    # Forcefully use UUID to replace the ID returned by LLM, ensuring global uniqueness.
    # Note: LLM will return ID in the "end-state-1" format according to the prompt example, which will cause conflicts between different projects.
    for i, es in enumerate(end_states):
        es["id"] = str(uuid.uuid4())

    state["end_states"] = end_states

    elapsed = time.time() - start_time
    logger.info(f"generate_end_states_node completed in {elapsed:.2f}s ({len(end_states)} end states)")

    return state


async def generate_paths_node(state: GraphState) -> GraphState:
    """
    Node 2: Generate parallel paths for each endpoint.

    Input: context, stakeholders, end_states
    Output: paths (generate a num_paths_per_end_state path for each end_state)

    Optimization: Use asyncio.gather to process all path generation for the final results in parallel,
          Significant reduction in total runtime (from N×single calls to max(single calls))
    """
    start_time = time.time()

    if not state["end_states"]:
        state["errors"].append("No end states to generate paths for")
        return state

    llm_service = get_llm_service()
    stakeholders_summary = format_stakeholders_summary(state["stakeholders"])

    async def _generate_path_for_end_state(
        end_state: Dict[str, Any]
    ) -> Tuple[Dict[str, Any], Any, Dict[str, Any]]:
        """
        Generates a path for a single endpoint (can be executed in parallel)

        Returns:
            (end_state, response, call_record)
        """
        es_label = end_state.get('label', 'Unknown')
        logger.info(f"[Parallel] Starting path generation for: {es_label}")

        # Waiting rate limit
        await wait_for_rate_limit()

        # Prepare Prompt
        prompt = render_prompt(
            PROMPT_GENERATE_PATHS,
            context=state["context"],
            stakeholders_summary=stakeholders_summary,
            end_state_label=end_state.get("label", ""),
            end_state_description=end_state.get("description", ""),
            end_state_indicators=format_key_indicators(end_state.get("key_indicators", [])),
            end_state_time_to_reach=end_state.get("time_to_reach", "Unknown"),
            num_paths=state["num_paths_per_end_state"],
            max_depth=state["max_path_depth"],
            output_language=infer_output_language(state["context"]),
        )

        # Application style prefix (Demo mode only)
        if state.get("style_prefix"):
            prompt = state["style_prefix"] + prompt

        # Call LLM (using unified configuration - app/config_llm.py)
        config = get_llm_config_for_task("paths")
        response = await llm_service.generate(
            prompt,
            expect_json=True,
            temperature=config["temperature"],
            max_tokens=config["max_tokens"],
            timeout=config["timeout"],
            reasoning={"enabled": False},
        )

        # Record calls
        call_record = {
            "node": "generate_paths",
            "model": llm_service.model,
            "end_state_id": end_state.get("id"),
            "success": response.success,
            "input_tokens": response.input_tokens,
            "output_tokens": response.output_tokens,
            "cost_usd": response.reported_cost_usd or 0.0,
            "latency_ms": response.latency_ms,
        }

        logger.info(f"[Parallel] Completed path generation for: {es_label} (success={response.success})")
        return (end_state, response, call_record)

    # Parallel execution of generating all paths
    logger.info(f"Starting parallel path generation for {len(state['end_states'])} end states")
    tasks = [_generate_path_for_end_state(es) for es in state["end_states"]]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    # Processing results
    all_paths = []
    for result in results:
        # Handling abnormal situations
        if isinstance(result, Exception):
            state["errors"].append(f"Path generation failed with exception: {result}")
            logger.error(f"Path generation exception: {result}")
            continue

        end_state, response, call_record = result

        # Record calls
        state["llm_calls"].append(call_record)

        if not response.success:
            state["errors"].append(
                f"Path generation failed for {end_state.get('label')}: {response.error}"
            )
            continue

        # Analysis results
        data = response.parsed_json
        if not data:
            state["errors"].append(f"Failed to parse paths JSON for {end_state.get('label')}")
            continue

        # Extraction path
        paths = data.get("paths", [])[: state["num_paths_per_end_state"]]

        # Re-map step ID (avoid using the same step ID for paths with different end states)
        _remap_path_step_ids(paths, end_state.get("id", "unknown"))

        all_paths.extend(paths)
        logger.info(f"Generated {len(paths)} paths for {end_state.get('label')}")

    state["paths"] = all_paths

    # Build nodes and edges from the path (for subsequent nodes to merge with)
    nodes, edges = _build_graph_from_paths(
        all_paths,
        state["end_states"],
        output_language=infer_output_language(state["context"]),
    )
    state["nodes"] = nodes
    state["edges"] = edges
    logger.info(f"Built graph: {len(nodes)} nodes, {len(edges)} edges")

    elapsed = time.time() - start_time
    logger.info(f"generate_paths_node completed in {elapsed:.2f}s (parallel mode, {len(state['end_states'])} end states)")

    return state


async def merge_similar_nodes_node(state: GraphState) -> GraphState:
    """
    Node 3 (Optional): Merge similar nodes

    Input: nodes, edges, end_states
    Output: Updated nodes, edges, end_states (with merged probabilities)
    """
    if not state.get("enable_node_merge", False):
        logger.info("Node restructure disabled, skipping")
        return state

    logger.info(f"🔄 Starting node restructure for project {state['project_id']}")

    # Building nodes and edges from paths
    nodes, edges = _build_graph_from_paths(
        state["paths"],
        state["end_states"],
        output_language=infer_output_language(state["context"]),
    )
    state["nodes"] = nodes
    state["edges"] = edges

    logger.info(f"Built graph before restructure: {len(nodes)} nodes, {len(edges)} edges")

    # Call node merging service
    merger_service = get_node_merger_service()
    merge_result = await merger_service.merge_similar_nodes(
        nodes=nodes,
        edges=edges,
        end_states=state["end_states"],
        confidence_threshold=NodeMergeConfig.CONFIDENCE_THRESHOLD,
        output_language=infer_output_language(state["context"]),
    )

    if not merge_result.success:
        logger.error(f"❌ Node restructure failed: {merge_result.errors}")
        state["errors"].extend(merge_result.errors)
        return state

    # Statistical merged information
    merged_count = sum(len(group.similar_node_ids) - 1 for group in merge_result.merge_groups)
    group_count = len(merge_result.merge_groups)

    logger.info(f"✅ Node restructure completed: {group_count} merge groups, {merged_count} nodes merged")

    if group_count == 0:
        logger.info("ℹ️ No similar nodes found to merge")
    else:
        for i, group in enumerate(merge_result.merge_groups, 1):
            logger.info(f"  Group {i}: Merged {len(group.similar_node_ids)} nodes (confidence: {group.confidence:.2f})")

    # Update status (using merged nodes and edges)
    state["nodes"] = merge_result.merged_nodes
    state["edges"] = merge_result.merged_edges

    logger.info(f"Graph after restructure: {len(state['nodes'])} nodes, {len(state['edges'])} edges")

    # Record LLM calls (if any)
    if merge_result.llm_call_cost > 0:
        state["llm_calls"].append({
            "node": "merge_similar_nodes",
            "model": llm_service.model if 'llm_service' in dir() else "unknown",
            "success": True,
            "input_tokens": 0,
            "output_tokens": 0,
            "latency_ms": 0,
        })
        logger.info(f"Node restructure LLM call recorded")

    # Update final probability (if there are any changes)
    # TODO: Extract new probabilities from merge_result and update end_states.

    logger.info(f"Node merge complete: {merge_result.nodes_before} -> {merge_result.nodes_after} nodes")
    logger.info(f"Merged {len(merge_result.merge_groups)} groups, remapped {merge_result.edges_remapped} edges")

    return state


def _build_graph_from_paths(
    paths: List[Dict[str, Any]],
    end_states: List[Dict[str, Any]],
    output_language: str = "English",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Build nodes and edges from the path list

    Returns:
        (nodes, edges)
    """
    # `initial` is a stable, virtual graph root. Persistence replaces it with
    # the database node, but keeping it here makes generation, merge, snapshot
    # and persistence consume one canonical graph.
    initial_copy = {
        "English": ("Current situation", "Starting point"),
        "French": ("Situation actuelle", "Point de départ"),
        "Chinese": ("当前状态", "起点"),
    }
    initial_label, initial_description = initial_copy.get(
        output_language,
        initial_copy["English"],
    )
    nodes = [{
        "id": "initial",
        "label": initial_label,
        "description": initial_description,
        "node_type": "initial",
        "probability": 1.0,
        "reality_status": "happened",
    }]
    edges = []
    node_ids_seen = {"initial"}
    edge_ids_seen = set()  # Prevent repeated edges

    # Add endpoint
    for end_state in end_states:
        node = {
            "id": end_state["id"],
            "label": end_state["label"],
            "description": end_state.get("description", ""),
            "node_type": "end_state",
            "probability": end_state.get("probability", 0),
            "end_state_id": end_state["id"],  # Correctly set up association
        }
        nodes.append(node)
        node_ids_seen.add(end_state["id"])

    # Extract nodes and edges from each path
    for path in paths:
        path_id = path.get("id")
        end_state_id = path.get("end_state_id")
        steps = path.get("steps", [])

        prev_step_id = "initial"
        for step in steps:
            step_id = step.get("id")

            # Add step nodes (if you haven't seen them before)
            if step_id not in node_ids_seen:
                node = {
                    "id": step_id,
                    "label": step.get("label", ""),
                    "description": step.get("description", ""),
                    "node_type": "step",
                    "path_id": path_id,
                    "end_state_id": end_state_id,
                    "step_number": step.get("step_number"),
                    "probability": step.get("probability"),
                    "extra_data": json.dumps({
                        "stakeholder_impacts": step.get("stakeholder_impacts", {}),
                        "is_key_decision": step.get("is_key_decision", False),
                        "estimated_duration": step.get("estimated_duration", ""),
                    })
                }
                nodes.append(node)
                node_ids_seen.add(step_id)

            edge_id = f"edge-{prev_step_id}-{step_id}"
            if edge_id not in edge_ids_seen:
                edge = {
                    "id": edge_id,
                    "source": prev_step_id,
                    "target": step_id,
                    # The root has no conditional branch probability.
                    "probability": 1.0 if prev_step_id == "initial" else step.get("probability", 1.0),
                }
                edges.append(edge)
                edge_ids_seen.add(edge_id)

            prev_step_id = step_id

        # Connect the final step to the end (if you haven't seen it before)
        if prev_step_id != "initial" and end_state_id:
            edge_id = f"edge-{prev_step_id}-{end_state_id}"
            if edge_id not in edge_ids_seen:
                edge = {
                    "id": edge_id,
                    "source": prev_step_id,
                    "target": end_state_id,
                    "probability": 1.0,
                }
                edges.append(edge)
                edge_ids_seen.add(edge_id)

    # Detect and mark the loop edge
    from app.services.cycle_detection_service import detect_and_mark_cycles
    edges, cycle_result = detect_and_mark_cycles(nodes, edges)
    if cycle_result.has_cycles:
        logger.info(
            f"Graph contains {cycle_result.cycle_edges_count} cycle edge(s)"
        )

    logger.info(f"_build_graph_from_paths: Built {len(nodes)} nodes, {len(edges)} edges from {len(paths)} paths")
    # Details of the first few sides before printing
    for i, edge in enumerate(edges[:5]):
        logger.info(f"  Edge {i}: {edge.get('source')} -> {edge.get('target')}")

    return nodes, edges


def should_continue_paths(state: GraphState) -> str:
    """Decide whether to continue generating the path"""
    if state["errors"]:
        return END
    return "generate_paths"


# ============================================================================
# Workflow construction
# ============================================================================

def build_simulation_workflow() -> StateGraph:
    """
    Build a simulation workflow

    Process: start -> generate_end_states -> generate_paths -> end.

    After path generation, SimulationService executes the unified node merging stage; here is retained
    Pure generated images, convenient for reusing in the real-world update workflow.
    """
    workflow = StateGraph(GraphState)

    # Add node
    workflow.add_node("generate_end_states", generate_end_states_node)
    workflow.add_node("generate_paths", generate_paths_node)

    # Settings entrance
    workflow.set_entry_point("generate_end_states")

    # Add edge
    workflow.add_edge("generate_end_states", "generate_paths")
    workflow.add_edge("generate_paths", END)

    return workflow


# ============================================================================
# Main service
# ============================================================================

class SimulationService:
    """
    Simulation Service - Packaging LangGraph Workflow

    Usage example:
        service = SimulationService()
        result = await service.run_simulation(
            project_id="proj-123",
            context="We need to decide...",
            stakeholders=[{"name": "CEO", "leverage": 9, ...}],
        )

    The complete process prioritizing the final outcome includes node merging: the path is first generated independently, and then by the same one.
    NodeMergerService will rewrite the confirmed common event into a picture.
    """

    def __init__(self):
        self.workflow = build_simulation_workflow()
        self._compiled = self.workflow.compile()

    async def run_simulation(
        self,
        project_id: str,
        context: str,
        stakeholders: List[Dict[str, Any]],
        max_end_states: Optional[int] = None,
        num_paths_per_end_state: Optional[int] = None,
        max_path_depth: Optional[int] = None,
        mode: str = "end_state_first",
        node_merger_service: Optional[NodeMergerService] = None,
        style_prefix: Optional[str] = None,  # Image text style prefix (used only in Demo mode)
    ) -> SimulationResult:
        """
        Runs a complete simulation workflow

        Args:
            project_id: Project ID
            context: Scenario description
            stakeholders: list of stakeholders
            max_end_states: Maximum final count (default from configuration)
            num_paths_per_end_state: Number of paths to each end (default from configuration)
            max_path_depth: Maximum path depth (default from configuration)
            mode: Simulation mode (end_state_first, linear)
            node_merger_service: Can be injected into a combiner; Demo uses its own limited LLM,
                The main product uses the default merger.
            style_prefix: Text style prefix for images, used to control the style of generated text (available only in Demo mode)

        Returns:
            SimulationResult Object
        """
        # Initialization status
        initial_state: GraphState = {
            "project_id": project_id,
            "context": context,
            "stakeholders": stakeholders,
            "max_end_states": max_end_states or GenerationConfig.MAX_END_STATES,
            "num_paths_per_end_state": num_paths_per_end_state or GenerationConfig.MAX_PATHS_PER_END_STATE,
            "max_path_depth": max_path_depth or GenerationConfig.MAX_PATH_DEPTH,
            "enable_node_merge": False,  # The real-time update workflow will retain this internal status.
            "style_prefix": style_prefix,  # Image text style prefix
            "end_states": [],
            "paths": [],
            "nodes": [],
            "edges": [],
            "llm_calls": [],
            "errors": [],
            "current_end_state_index": 0,
        }

        logger.info(f"Starting simulation for project {project_id} with mode: {mode}")

        try:
            # Running workflow
            final_state = await self._compiled.ainvoke(initial_state)

            node_merge_result = None
            if mode == "end_state_first" and not final_state["errors"]:
                merger = node_merger_service or get_node_merger_service()
                node_merge_result = await merger.merge_similar_nodes(
                    nodes=final_state["nodes"],
                    edges=final_state["edges"],
                    end_states=final_state["end_states"],
                    confidence_threshold=NodeMergeConfig.CONFIDENCE_THRESHOLD,
                    output_language=infer_output_language(context),
                )
                final_state["llm_calls"].append({
                    "node": "node_merge",
                    "model": merger.llm_service.model,
                    "success": node_merge_result.success,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "cost_usd": node_merge_result.llm_call_cost,
                })
                if not node_merge_result.success:
                    final_state["errors"].extend(
                        f"Node merge failed: {error}"
                        for error in node_merge_result.errors
                    )
                elif node_merge_result.merge_groups:
                    final_state["nodes"] = node_merge_result.merged_nodes
                    final_state["edges"] = node_merge_result.merged_edges

            # Calculate total
            total_tokens = sum(call.get("input_tokens", 0) + call.get("output_tokens", 0)
                               for call in final_state["llm_calls"])
            total_cost = sum(call.get("cost_usd", 0) for call in final_state["llm_calls"])

            success = len(final_state["errors"]) == 0 and len(final_state["end_states"]) > 0

            return SimulationResult(
                success=success,
                end_states=final_state["end_states"],
                paths=final_state["paths"],
                nodes=final_state.get("nodes", []),
                edges=final_state.get("edges", []),
                llm_calls=final_state["llm_calls"],
                total_tokens=total_tokens,
                total_cost_usd=total_cost,
                errors=final_state["errors"],
                node_merge_result=(
                    {
                        "groups": len(node_merge_result.merge_groups),
                        "nodes_before": node_merge_result.nodes_before,
                        "nodes_after": node_merge_result.nodes_after,
                        "reasoning": node_merge_result.reasoning,
                    }
                    if node_merge_result else None
                ),
            )

        except Exception as e:
            logger.error(f"Simulation failed: {e}")
            return SimulationResult(
                success=False,
                errors=[str(e)],
            )


# ============================================================================
# Convenient function
# ============================================================================

_default_service: Optional[SimulationService] = None


def get_simulation_service() -> SimulationService:
    """Get default simulation service (single instance)"""
    global _default_service
    if _default_service is None:
        _default_service = SimulationService()
    return _default_service


async def run_quick_simulation(
    project_id: str,
    context: str,
    stakeholders: List[Dict[str, Any]],
) -> SimulationResult:
    """Fast running simulation (using default configuration)"""
    service = get_simulation_service()
    return await service.run_simulation(project_id, context, stakeholders)


# ============================================================================
# Reality-based Regeneration (Stage 3)
# ============================================================================

async def regenerate_from_reality_node(state: GraphState) -> GraphState:
    """
    Node: Regenerate paths based on real markers.

    Input: context, stakeholders, reality_checkpoints, remaining_end_states.
    Output: new_paths (a new path from the real node to the remaining terminal)
    """
    from app.prompts.templates import PROMPT_REGENERATE_FROM_REALITY
    from app.prompts.utils import (
        format_end_states_summary,
        format_reality_timeline,
        format_pruned_branches,
    )

    logger.info(f"Regenerating paths from reality for project {state['project_id']}")

    reality_checkpoints = state.get("reality_checkpoints", [])
    if not reality_checkpoints:
        logger.warning("⚠️ No reality checkpoints found - probability update SKIPPED! "
                      "This usually means `reality_checkpoints` was not passed to the state.")
        return state

    # Get the latest real-time markers
    latest_checkpoint = reality_checkpoints[-1]
    reality_node = latest_checkpoint.get("node", {})

    # Get the remaining end state (not excluded)
    remaining_end_states = [
        es for es in state["end_states"]
        if es.get("id") not in state.get("excluded_end_state_ids", [])
    ]

    if not remaining_end_states:
        state["errors"].append("No remaining end states after pruning")
        return state

    # There is only one distribution that has no remaining probabilities to be judged at the final stage: it is necessarily 1.
    # This both avoids meaningless model calls and ensures that the predictions after real pruning can be stably delivered.
    if len(remaining_end_states) == 1:
        remaining_end_states[0]["probability"] = 1.0
        logger.info(
            "Only one remaining end state for project %s; set probability to 1.0 without LLM",
            state["project_id"],
        )
        return state

    # Waiting rate limit
    await wait_for_rate_limit()

    # Prepare Prompt
    stakeholders_summary = format_stakeholders_summary(state["stakeholders"])
    end_states_summary = format_end_states_summary(remaining_end_states)
    pruned_branches_summary = format_pruned_branches(
        state.get("excluded_node_ids", []),
        state.get("all_nodes", {})
    )

    prompt = render_prompt(
        PROMPT_REGENERATE_FROM_REALITY,
        original_context=state["context"],
        reality_node_label=reality_node.get("label", "Unknown"),
        reality_node_description=reality_node.get("description", ""),
        reality_marked_at=latest_checkpoint.get("marked_at", "Unknown"),
        reality_actual_outcome=latest_checkpoint.get("actual_outcome", ""),
        reality_user_notes=latest_checkpoint.get("user_notes", ""),
        new_facts=latest_checkpoint.get("new_facts", ""),
        pruned_branches=pruned_branches_summary,
        remaining_end_states=end_states_summary,
    )

    # Call LLM (using unified configuration - app/config_llm.py)
    llm_service = get_llm_service()
    config = get_llm_config_for_task("regenerate")
    response = await llm_service.generate(
        prompt,
        expect_json=True,
        temperature=config["temperature"],
        max_tokens=config["max_tokens"],
        timeout=config["timeout"],
    )

    # Record calls
    call_record = {
        "node": "regenerate_from_reality",
        "model": llm_service.model,
        "success": response.success,
        "input_tokens": response.input_tokens,
        "output_tokens": response.output_tokens,
        "cost_usd": response.reported_cost_usd or 0.0,
        "latency_ms": response.latency_ms,
    }
    state["llm_calls"].append(call_record)

    if not response.success:
        state["errors"].append(f"Regeneration failed: {response.error}")
        return state

    # Analysis results
    data = response.parsed_json
    if not data:
        state["errors"].append("Failed to parse regeneration JSON")
        return state

    # Update final probability
    if "updated_end_state_probabilities" in data:
        probability_updates = data["updated_end_state_probabilities"]
        for es in state["end_states"]:
            if es["id"] in probability_updates:
                old_prob = es["probability"]
                es["probability"] = probability_updates[es["id"]]
                logger.info(
                    f"Updated {es['label']} probability: {old_prob:.2f} -> {es['probability']:.2f}"
                )

    # Add the newly generated path (need to group by end_state_id and re-map step ID)
    new_paths = data.get("new_paths", [])
    if new_paths:
        # Group by end_state_id.
        paths_by_end_state: Dict[str, List[Dict[str, Any]]] = {}
        for path in new_paths:
            es_id = path.get("end_state_id", "unknown")
            if es_id not in paths_by_end_state:
                paths_by_end_state[es_id] = []
            paths_by_end_state[es_id].append(path)

        # Re-map the step for each path group step ID.
        for es_id, paths in paths_by_end_state.items():
            _remap_path_step_ids(paths, es_id)
            state["paths"].extend(paths)

    logger.info(f"Regenerated {len(new_paths)} new paths from reality")

    return state


async def regenerate_simulation_from_reality(
    project_id: str,
    context: str,
    stakeholders: List[Dict[str, Any]],
    reality_checkpoints: List[Dict[str, Any]],
    existing_end_states: List[Dict[str, Any]],
    excluded_node_ids: List[str],
    excluded_end_state_ids: List[str],
    mode: str = "probability_only",
    pending_nodes_reference: Optional[List[Dict[str, Any]]] = None,
    old_end_states_reference: Optional[List[Dict[str, Any]]] = None,
    latest_happened_node_id: Optional[str] = None,
    initial_node_id: Optional[str] = None,
    first_happened_node_id: Optional[str] = None,
) -> SimulationResult:
    """
    Generates simulations based on real markers (supports multiple modes)

    Refer to the FUTURE_VISION.md "Core Operation Reference" chapter.

    Args:
        project_id: Project ID
        context: Original scenario
        stakeholders: Stakeholders
        reality_checkpoints: Real marker point list
        existing_end_states: Current termination (for the full_regen mode, the field is empty; for the regen_paths mode, it only contains valid termination).
        excluded_node_ids: Excluded node ID.
        excluded_end_state_ids: The eliminated final ID.
        mode: Update mode
            - "probability_only": Only update probability.
            - "regen_paths": Replan the path (the final outcome remains unchanged)
            - "full_regen": Comprehensive re-prediction
        pending_nodes_reference: Old pending nodes (as a reference for LLM)
        old_end_states_reference: Old end state (full_regen mode as reference)
        latest_happened_node_id: The latest happened node ID (the start of the new path)
        initial_node_id: Starting node ID (used for regen_paths mode)
        first_happened_node_id: The first happened node ID (target connected from the start point)

    Returns:
        SimulationResult - Includes updated probabilities, new paths, and new nodes.
    """
    from app.prompts.templates import (
        PROMPT_REGENERATE_FROM_REALITY,
        render_prompt,
    )
    from app.prompts.utils import (
        format_stakeholders_summary,
        format_end_states_summary,
        format_pruned_branches,
    )

    logger.info(f"Starting reality-based regeneration for project {project_id}, mode={mode}")

    # Determine whether node restructuring is enabled based on the mode (regen_paths and full_regen need to be restructured)
    enable_merge = mode in ["regen_paths", "full_regen"]

    # Initialization status
    initial_state: GraphState = {
        "project_id": project_id,
        "context": context,
        "stakeholders": stakeholders,
        "max_end_states": GenerationConfig.MAX_END_STATES,
        "num_paths_per_end_state": GenerationConfig.MAX_PATHS_PER_END_STATE,
        "max_path_depth": GenerationConfig.MAX_PATH_DEPTH,
        "end_states": existing_end_states,
        "paths": [],
        "nodes": [],
        "edges": [],
        "llm_calls": [],
        "errors": [],
        "current_end_state_index": 0,
        "reality_checkpoints": reality_checkpoints,
        "excluded_node_ids": excluded_node_ids,
        "excluded_end_state_ids": excluded_end_state_ids,
        "enable_node_merge": enable_merge,
    }

    try:
        # ====================================================================
        # Mode 1: Update probability only
        # ====================================================================
        if mode == "probability_only":
            final_state = await regenerate_from_reality_node(initial_state)

        # ====================================================================
        # Mode 2: Replan the path (destination remains unchanged)
        # Simplified approach: Use the existing nodes as the new context background, and then directly call the path generation function.
        # ====================================================================
        elif mode == "regen_paths":
            # 1. Build a new context (including the background of existing reality)
            new_context = context
            if reality_checkpoints:
                new_context += "\n\n# [Important Background] Facts that have occurred \n"
                new_context += "The following events have already occurred, and this is the current starting point status: \n."
                for cp in reality_checkpoints:
                    node_info = cp.get("node", {})
                    new_context += f"- {node_info.get('label', '')}: {node_info.get('description', '')}\n"
                    if cp.get("actual_outcome"):
                        new_context += f"  (Actual result: {cp.get('actual_outcome')}) \n"
                new_context += "\n based on the above-mentioned facts, plan the subsequent paths to each destination. \n"

            # 2. Initialize the state, prepare to generate the path (reuse the initial simulation logic)
            final_state = {
                "project_id": project_id,
                "context": new_context,
                "stakeholders": stakeholders,
                "max_end_states": len(existing_end_states),
                "num_paths_per_end_state": initial_state.get("num_paths_per_end_state", 2),
                "max_path_depth": initial_state.get("max_path_depth", 3),
                "enable_node_merge": enable_merge,  # Enable node restructuring
                "end_states": existing_end_states,  # Use the existing end state
                "paths": [],
                "nodes": [],
                "edges": [],
                "llm_calls": [],
                "errors": [],
                "current_end_state_index": 0,
                # Fields required for probability updates (copied from initial_state)
                "reality_checkpoints": reality_checkpoints,
                "excluded_end_state_ids": excluded_end_state_ids,
                "excluded_node_ids": excluded_node_ids,
            }

            # 3. Generate direct path calls (reuse the initial simulation logic)
            logger.info(f"regen_paths: Generating new paths for {len(existing_end_states)} end states")
            final_state = await generate_paths_node(final_state)
            logger.info(f"regen_paths: Generated {len(final_state.get('paths', []))} paths")

            # 4. Build nodes and edges from the path
            if final_state["paths"]:
                nodes, edges = _build_graph_from_paths(
                    final_state["paths"],
                    final_state["end_states"],
                    output_language=infer_output_language(context),
                )

                # 5. Add key connection edges
                # 5a. From the starting point (initial) to the first happened node.
                if initial_node_id and first_happened_node_id:
                    edge_id = f"edge-{initial_node_id}-{first_happened_node_id}"
                    edges.append({
                        "id": edge_id,
                        "source": initial_node_id,
                        "target": first_happened_node_id,
                        "probability": 1.0,
                    })
                    logger.info(f"Connected initial node {initial_node_id} to first happened node {first_happened_node_id}")

                # 5b. The first step from the happened node to each new path.
                if latest_happened_node_id:
                    connected_first_steps = set()
                    for path in final_state["paths"]:
                        steps = path.get("steps", [])
                        if steps:
                            first_step_id = steps[0].get("id")
                            if first_step_id and first_step_id not in connected_first_steps:
                                edge_id = f"edge-{latest_happened_node_id}-{first_step_id}"
                                edges.append({
                                    "id": edge_id,
                                    "source": latest_happened_node_id,
                                    "target": first_step_id,
                                    "probability": steps[0].get("probability", 1.0),
                                })
                                connected_first_steps.add(first_step_id)
                                logger.info(f"Connected happened node {latest_happened_node_id} to {first_step_id}")

                final_state["nodes"] = nodes
                final_state["edges"] = edges
                logger.info(f"regen_paths: Built {len(nodes)} nodes, {len(edges)} edges")

                # 6. Update call probability (reuse the logic of probability_only)
                logger.info("regen_paths: Updating end state probabilities...")
                final_state = await regenerate_from_reality_node(final_state)

                # Update the terminal probability in the update node (synchronize the probability of end_states to nodes)
                end_state_probs = {es["id"]: es.get("probability", 0) for es in final_state["end_states"]}
                for node in final_state["nodes"]:
                    if node.get("node_type") == "end_state" and node["id"] in end_state_probs:
                        node["probability"] = end_state_probs[node["id"]]

                logger.info(f"regen_paths: Probabilities updated for {len(end_state_probs)} end states")

                # 7. Node reconstruction (merge similar nodes)
                if enable_merge:
                    logger.info("regen_paths: Starting node merge...")
                    final_state = await merge_similar_nodes_node(final_state)
                    logger.info(f"regen_paths: Node merge complete, {len(final_state.get('nodes', []))} nodes remaining")

                    # Re-add key connection edges (node merging may reconstruct the graph structure)
                    # 7a. From the starting point (initial) to the first happened node.
                    if initial_node_id and first_happened_node_id:
                        edge_id = f"edge-{initial_node_id}-{first_happened_node_id}"
                        # Check if it exists
                        existing_edge_ids = {e.get("id") for e in final_state["edges"]}
                        if edge_id not in existing_edge_ids:
                            final_state["edges"].append({
                                "id": edge_id,
                                "source": initial_node_id,
                                "target": first_happened_node_id,
                                "probability": 1.0,
                            })
                            logger.info(f"regen_paths: Re-connected initial node {initial_node_id} to first happened node {first_happened_node_id}")

                    # 7b. The first step from the happened node to each new path.
                    if latest_happened_node_id:
                        existing_edge_ids = {e.get("id") for e in final_state["edges"]}
                        connected_first_steps = set()
                        for path in final_state["paths"]:
                            steps = path.get("steps", [])
                            if steps:
                                first_step_id = steps[0].get("id")
                                if first_step_id and first_step_id not in connected_first_steps:
                                    edge_id = f"edge-{latest_happened_node_id}-{first_step_id}"
                                    if edge_id not in existing_edge_ids:
                                        final_state["edges"].append({
                                            "id": edge_id,
                                            "source": latest_happened_node_id,
                                            "target": first_step_id,
                                            "probability": steps[0].get("probability", 1.0),
                                        })
                                        logger.info(f"regen_paths: Re-connected happened node {latest_happened_node_id} to {first_step_id}")
                                    connected_first_steps.add(first_step_id)
            else:
                logger.warning("regen_paths: No paths generated")

        # ====================================================================
        # Mode 3: Comprehensive re-prediction
        # ====================================================================
        elif mode == "full_regen":
            # Preparing reference information
            reference_info = "\n\n# Previous prediction (for reference, you can refer to it but do not have to follow it completely) \n"
            if old_end_states_reference:
                reference_info += "## Previous ending: \n"
                for es in old_end_states_reference[:5]:
                    reference_info += f"- {es.get('label', '')}: {es.get('description', '')}\n"
            if pending_nodes_reference:
                reference_info += "## Previous path nodes: \n"
                for node in pending_nodes_reference[:10]:
                    reference_info += f"- {node.get('label', '')}: {node.get('description', '')}\n"

            # Update context
            initial_state["context"] = context + reference_info
            initial_state["end_states"] = []  # Clear, needs to be regenerated

            # Generate a new end state first
            final_state = await generate_end_states_node(initial_state)

            if not final_state["errors"]:
                # Then generate the path
                final_state = await generate_paths_node(final_state)

                # Construct nodes and edges from paths
                if final_state["paths"]:
                    nodes, edges = _build_graph_from_paths(
                        final_state["paths"],
                        final_state["end_states"],
                        output_language=infer_output_language(context),
                    )

                    # Add key connection edges (same logic as the regen_paths mode)
                    # 1. From the starting point (initial) to the first happened node.
                    if initial_node_id and first_happened_node_id:
                        edge_id = f"edge-{initial_node_id}-{first_happened_node_id}"
                        edges.append({
                            "id": edge_id,
                            "source": initial_node_id,
                            "target": first_happened_node_id,
                            "probability": 1.0,
                        })
                        logger.info(f"full_regen: Connected initial node {initial_node_id} to first happened node {first_happened_node_id}")

                    # 2. From the latest happened node to the first step of each new path.
                    if latest_happened_node_id:
                        connected_first_steps = set()
                        for path in final_state["paths"]:
                            steps = path.get("steps", [])
                            if steps:
                                first_step_id = steps[0].get("id")
                                if first_step_id and first_step_id not in connected_first_steps:
                                    edge_id = f"edge-{latest_happened_node_id}-{first_step_id}"
                                    edges.append({
                                        "id": edge_id,
                                        "source": latest_happened_node_id,
                                        "target": first_step_id,
                                        "probability": steps[0].get("probability", 1.0),
                                    })
                                    connected_first_steps.add(first_step_id)
                                    logger.info(f"full_regen: Connected happened node {latest_happened_node_id} to {first_step_id}")

                    final_state["nodes"] = nodes
                    final_state["edges"] = edges
                    logger.info(f"full_regen: Built {len(nodes)} nodes, {len(edges)} edges")

                    # Node reconstruction (merge similar nodes)
                    if enable_merge:
                        logger.info("full_regen: Starting node merge...")
                        final_state = await merge_similar_nodes_node(final_state)
                        logger.info(f"full_regen: Node merge complete, {len(final_state.get('nodes', []))} nodes remaining")

                        # Re-add key connection edges (node merging may reconstruct the graph structure)
                        # From the starting point (initial) to the first happened node.
                        if initial_node_id and first_happened_node_id:
                            edge_id = f"edge-{initial_node_id}-{first_happened_node_id}"
                            existing_edge_ids = {e.get("id") for e in final_state["edges"]}
                            if edge_id not in existing_edge_ids:
                                final_state["edges"].append({
                                    "id": edge_id,
                                    "source": initial_node_id,
                                    "target": first_happened_node_id,
                                    "probability": 1.0,
                                })
                                logger.info(f"full_regen: Re-connected initial node {initial_node_id} to first happened node {first_happened_node_id}")

                        # The first step from the happened node to each new path.
                        if latest_happened_node_id:
                            existing_edge_ids = {e.get("id") for e in final_state["edges"]}
                            connected_first_steps = set()
                            for path in final_state["paths"]:
                                steps = path.get("steps", [])
                                if steps:
                                    first_step_id = steps[0].get("id")
                                    if first_step_id and first_step_id not in connected_first_steps:
                                        edge_id = f"edge-{latest_happened_node_id}-{first_step_id}"
                                        if edge_id not in existing_edge_ids:
                                            final_state["edges"].append({
                                                "id": edge_id,
                                                "source": latest_happened_node_id,
                                                "target": first_step_id,
                                                "probability": steps[0].get("probability", 1.0),
                                            })
                                            logger.info(f"full_regen: Re-connected happened node {latest_happened_node_id} to {first_step_id}")
                                        connected_first_steps.add(first_step_id)

        else:
            return SimulationResult(
                success=False,
                errors=[f"Unknown regeneration mode: {mode}"],
            )

        # Calculate total
        total_tokens = sum(
            call.get("input_tokens", 0) + call.get("output_tokens", 0)
            for call in final_state["llm_calls"]
        )
        total_cost = sum(call.get("cost_usd", 0) for call in final_state["llm_calls"])

        success = len(final_state["errors"]) == 0

        return SimulationResult(
            success=success,
            end_states=final_state["end_states"],
            paths=final_state["paths"],
            nodes=final_state.get("nodes", []),
            edges=final_state.get("edges", []),
            llm_calls=final_state["llm_calls"],
            total_tokens=total_tokens,
            total_cost_usd=total_cost,
            errors=final_state["errors"],
        )

    except Exception as e:
        logger.error(f"Reality-based regeneration failed: {e}", exc_info=True)
        return SimulationResult(
            success=False,
            errors=[str(e)],
        )
