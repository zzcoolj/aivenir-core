"""
Simulate API routing
Provides end-result generation and path planning functions
"""

import json
import logging
import uuid
from typing import Optional, List, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field

from fastapi import APIRouter, Depends, BackgroundTasks, status as http_status
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db import crud, models
from app.config import settings
from app.config_llm import GenerationConfig
from app.services.langgraph_service import (
    get_simulation_service,
    SimulationResult,
    regenerate_simulation_from_reality,
)
from app.services.linear_reasoning_service import get_linear_reasoning_service
from app.exceptions import (
    ProjectNotFoundException,
    EndStateGenerationFailedException,
    PathGenerationFailedException,
    NodeNotFoundException,
    AivenirException,
    ErrorCode,
)

logger = logging.getLogger(__name__)

router = APIRouter()


# ============================================================================
# Request/Response Models
# ============================================================================

class SimulationRequest(BaseModel):
    """Simulated request parameters"""
    max_end_states: Optional[int] = Field(None, ge=1, le=10, description="Maximum number of endings")
    num_paths_per_end_state: Optional[int] = Field(None, ge=1, le=5, description="The number of paths to each final destination")
    max_path_depth: Optional[int] = Field(None, ge=1, le=10, description="Maximum depth of the path")
    mode: Optional[str] = Field(
        "end_state_first",
        description="Pushing mode: end_state_first, linear."
    )


class SimulationResponse(BaseModel):
    """Simulated response"""
    success: bool
    project_id: str
    version_id: Optional[str] = None  # Added: Created version ID.
    end_states_count: int
    paths_count: int
    total_tokens: int
    total_cost_usd: float
    errors: List[str] = []
    message: str


class SimulationStatusResponse(BaseModel):
    """Simulated state response"""
    project_id: str
    has_simulation: bool
    end_states_count: int
    nodes_count: int
    edges_count: int


class CostEstimateResponse(BaseModel):
    """Cost estimation response"""
    estimated_llm_calls: int
    estimated_tokens: int
    estimated_cost_usd: float
    breakdown: Dict[str, Any]


class RegenerateMode(str):
    """Prediction update mode

    Refer to the FUTURE_VISION.md "Core Operation Reference" chapter.
    """
    NONE = "none"                    # Option 0: Not necessary
    PROBABILITY_ONLY = "probability" # Option 1: Update probability only
    REGEN_PATHS = "paths"           # Option 2: Replan the path (the outcome remains the same)
    FULL_REGEN = "full"             # Option 3: Comprehensive re-prediction


class RegenerateRequest(BaseModel):
    """Prediction update request"""
    mode: str = Field(
        default="none",
        description="Update mode: none (not required), probability (updates only the probability), paths (replans paths), full (reprobes comprehensively)."
    )


class RegenerateResponse(BaseModel):
    """Predictive update response"""
    success: bool
    project_id: str
    mode: str
    new_version_id: Optional[str] = None
    updated_end_states_count: int = 0
    new_paths_count: int = 0
    new_nodes_count: int = 0
    deleted_nodes_count: int = 0
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    errors: List[str] = []
    message: str


# ============================================================================
# Helper Functions
# ============================================================================

def _find_topologically_deepest_happened_node(db: Session, project_id: str) -> tuple[Optional[str], Optional[str]]:
    """
    Find the deepest happened node in the topology by traversing the graph.

    Args:
        db: Database session
        project_id: Project ID

    Returns:
        (first_happened_node_id, latest_happened_node_id) - The shallowest and deepest happened nodes in topology ID.
    """
    from collections import defaultdict, deque

    # Get all nodes
    nodes = db.query(models.Node).filter(
        models.Node.project_id == project_id
    ).all()

    # Get all sides
    edges = db.query(models.Edge).filter(
        models.Edge.project_id == project_id
    ).all()

    if not nodes:
        return None, None

    # Build the adjacency table
    graph = defaultdict(list)
    for edge in edges:
        graph[edge.source_id].append(edge.target_id)

    # Find the initial node
    initial_node = next((n for n in nodes if n.node_type == "initial"), None)
    if not initial_node:
        return None, None

    # BFS traverses and records the depth of each node.
    queue = deque([initial_node.id])
    visited = {initial_node.id}
    depth = {initial_node.id: 0}

    # Record the happened node and its depth
    happened_nodes_with_depth = []

    while queue:
        node_id = queue.popleft()
        node = next((n for n in nodes if n.id == node_id), None)

        # If it is a happened node (excluding the initial node), record it.
        if node and node.reality_status == "happened" and node.node_type != "initial":
            happened_nodes_with_depth.append((node_id, depth[node_id]))

        for child_id in graph[node_id]:
            if child_id not in visited:
                visited.add(child_id)
                depth[child_id] = depth[node_id] + 1
                queue.append(child_id)

    if not happened_nodes_with_depth:
        return None, None

    # Sort by depth
    happened_nodes_with_depth.sort(key=lambda x: x[1])

    first_happened_node_id = happened_nodes_with_depth[0][0]
    latest_happened_node_id = happened_nodes_with_depth[-1][0]

    logger.info(f"[_find_topologically_deepest_happened_node] Found {len(happened_nodes_with_depth)} happened nodes")
    logger.info(f"[_find_topologically_deepest_happened_node] First: {first_happened_node_id} (depth {happened_nodes_with_depth[0][1]})")
    logger.info(f"[_find_topologically_deepest_happened_node] Latest: {latest_happened_node_id} (depth {happened_nodes_with_depth[-1][1]})")

    return first_happened_node_id, latest_happened_node_id


def _build_snapshot_data(
    result: SimulationResult,
    project_context: str,
    stakeholders: list[dict],
) -> dict:
    """
    Build snapshot data from SimulationResult.

    Args:
        result: simulation results
        project_context: Project background
        stakeholders: list of stakeholders

    Returns:
        Snapshot data dictionary, including project snapshots and picture data
    """
    # Build end_states snapshot
    end_states_snapshot = []
    for es_data in result.end_states:
        end_states_snapshot.append({
            "id": es_data.get("id", ""),
            "label": es_data.get("label", ""),
            "description": es_data.get("description", ""),
            "probability": es_data.get("probability", 0),
            "desirability": es_data.get("desirability"),
            "time_to_reach": es_data.get("time_to_reach"),
            "key_indicators": es_data.get("key_indicators", []),
        })

    # Build a node snapshot
    nodes_snapshot = []

    # Add initial node
    initial_node_id = str(uuid.uuid4())
    nodes_snapshot.append({
        "id": initial_node_id,
        "label": "Current status",
        "description": "Starting point",
        "node_type": "initial",
        "probability": 1.0,
        "position_x": 0,
        "position_y": 300,
    })

    # Check if there is data after node reconstruction
    use_merged_graph = result.nodes and len(result.nodes) > 0

    # Create endpoint nodes for each endpoint
    end_state_node_map = {}  # end_state_id -> node_id
    for es_data in result.end_states:
        es_id = es_data.get("id", "")
        node_id = str(uuid.uuid4())
        end_state_node_map[es_id] = node_id
        nodes_snapshot.append({
            "id": node_id,
            "label": es_data.get("label", ""),
            "description": es_data.get("description", ""),
            "node_type": "end_state",
            "probability": es_data.get("probability", 0),
            "end_state_id": es_id,
        })

    # Build edges snapshot
    edges_snapshot = []
    node_id_map = {"initial": initial_node_id}

    if use_merged_graph:
        # Use the merged picture
        for node_data in result.nodes:
            node_type = node_data.get("node_type", "step")
            if node_type in ("end_state", "initial"):
                continue

            node_id = str(uuid.uuid4())
            original_id = node_data.get("id", "")
            if original_id:
                node_id_map[original_id] = node_id

            nodes_snapshot.append({
                "id": node_id,
                "label": node_data.get("label", ""),
                "description": node_data.get("description", ""),
                "node_type": node_type,
                "probability": node_data.get("probability"),
                "path_id": node_data.get("path_id"),
                "step_number": node_data.get("step_number"),
                "end_state_id": node_data.get("end_state_id"),
                "extra_data": node_data.get("extra_data", {}),
            })

        # The canonical generated graph already contains initial -> first-step
        # edges. Map its virtual `initial` node to this snapshot's real node.
        for edge_data in result.edges:
            source_id = node_id_map.get(edge_data.get("source"))
            target_id = node_id_map.get(edge_data.get("target"))
            if not target_id:
                # It could be the final node.
                target_id = end_state_node_map.get(edge_data.get("target"))
            if source_id and target_id:
                edges_snapshot.append({
                    "id": str(uuid.uuid4()),
                    "source_id": source_id,
                    "target_id": target_id,
                    "probability": edge_data.get("probability"),
                })
    else:
        # Build from paths
        for path_data in result.paths:
            path_id = path_data.get("id", "")
            end_state_id = path_data.get("end_state_id", "")
            steps = path_data.get("steps", [])

            prev_node_id = initial_node_id

            for i, step in enumerate(steps):
                node_id = str(uuid.uuid4())
                original_id = step.get("id", "")
                if original_id:
                    node_id_map[original_id] = node_id

                nodes_snapshot.append({
                    "id": node_id,
                    "label": step.get("label", ""),
                    "description": step.get("description", ""),
                    "node_type": "step",
                    "probability": step.get("probability"),
                    "path_id": path_id,
                    "step_number": step.get("step_number", i + 1),
                    "end_state_id": end_state_id,
                    "extra_data": {
                        "is_key_decision": step.get("is_key_decision", False),
                        "estimated_duration": step.get("estimated_duration"),
                        "stakeholder_impacts": step.get("stakeholder_impacts", {}),
                        "dependencies": step.get("dependencies", []),
                    },
                })

                edges_snapshot.append({
                    "id": str(uuid.uuid4()),
                    "source_id": prev_node_id,
                    "target_id": node_id,
                    "probability": step.get("probability"),
                })

                prev_node_id = node_id

            # Connect to the endpoint node
            if end_state_id and end_state_id in end_state_node_map:
                edges_snapshot.append({
                    "id": str(uuid.uuid4()),
                    "source_id": prev_node_id,
                    "target_id": end_state_node_map[end_state_id],
                    "probability": None,
                })

    return {
        "context": project_context,
        "stakeholders": stakeholders,
        "end_states": end_states_snapshot,
        "nodes": nodes_snapshot,
        "edges": edges_snapshot,
    }


def _save_simulation_result_with_version(
    db: Session,
    project_id: str,
    result: SimulationResult,
    mode: str,
) -> str:
    """
    Save the simulation results as a new version.

    Args:
        db: Database session
        project_id: Project ID
        result: simulation results
        mode: Forwarding mode

    Returns:
        Created version ID
    """
    # Get project information for snapshots
    project = crud.get_project(db, project_id)
    stakeholders_snapshot = [
        {
            "id": s.id,
            "name": s.name,
            "leverage": s.leverage,
            "resistance": s.resistance,
            "relationship": s.relationship,
            "hidden_agenda": s.hidden_agenda,
        }
        for s in project.stakeholders
    ]

    # Build snapshot data (including project snapshots)
    snapshot_data = _build_snapshot_data(
        result,
        project_context=project.context,
        stakeholders=stakeholders_snapshot,
    )

    # Create a new version tree
    tree_id = str(uuid.uuid4())
    tree_number = crud.get_next_tree_number(db, project_id)

    # Create version metadata
    version_meta = {
        "mode": mode,
        "total_tokens": result.total_tokens,
        "total_cost_usd": result.total_cost_usd,
        "llm_calls": result.llm_calls,
    }

    # Create version records
    logger.info(f"[DEBUG] Creating new version for project {project_id}, tree_id={tree_id}, tree_number={tree_number}")
    version = crud.create_graph_version(
        db=db,
        project_id=project_id,
        tree_id=tree_id,
        tree_number=tree_number,
        version_number=1,
        source="simulation",
        snapshot_data=json.dumps(snapshot_data, ensure_ascii=False),
        parent_version_id=None,
        label=f"v1",
        version_metadata=json.dumps(version_meta, ensure_ascii=False),
    )
    logger.info(f"[DEBUG] Version created: {version.id}")

    # Update the current version of the project (the project has already been obtained earlier).
    project.current_version_id = version.id
    db.commit()
    logger.info(f"[DEBUG] Project current_version_id updated to {version.id}")

    # Save to the original table at the same time (compatible with existing code)
    _save_simulation_result(db, project_id, result)

    # Record LLM call log
    for call in result.llm_calls:
        crud.log_llm_call(
            db,
            project_id=project_id,
            prompt_type=call.get("node", "unknown"),
            model_name=call.get("model", "unknown"),
            input_tokens=call.get("input_tokens", 0),
            output_tokens=call.get("output_tokens", 0),
            latency_ms=call.get("latency_ms", 0),
            success=call.get("success", True),
        )

    return version.id


def _save_simulation_result(
    db: Session,
    project_id: str,
    result: SimulationResult,
) -> None:
    """
    Save the simulation results to the database

    Args:
        db: Database session
        project_id: Project ID
        result: simulation results
    """
    # Delete old data
    crud.clear_project_simulation(db, project_id)

    # Save EndStates and create the mapping LLM ID -> DB ID.
    llm_end_state_id_map = {}  # LLM generated ID -> database UUID.

    for es_data in result.end_states:
        llm_id = es_data.get("id", "")
        db_id = str(uuid.uuid4())  # Always use UUID as the database ID.
        llm_end_state_id_map[llm_id] = db_id

        end_state = models.EndState(
            id=db_id,
            project_id=project_id,
            label=es_data.get("label", ""),
            description=es_data.get("description", ""),
            probability=es_data.get("probability", 0),
            desirability=es_data.get("desirability"),
            time_to_reach=es_data.get("time_to_reach"),
            key_indicators=json.dumps(es_data.get("key_indicators", []), ensure_ascii=False),
        )
        db.add(end_state)

    # Create initial node
    initial_node = models.Node(
        project_id=project_id,
        label="Current status",
        description="Starting point",
        node_type="initial",
        probability=1.0,
        position_x=0,
        position_y=300,
    )
    db.add(initial_node)
    db.flush()  # Get ID

    # Save Nodes and Edges
    node_id_map = {}  # LLM ID -> DB ID
    end_state_node_map = {}  # end_state_id -> end_state_node_id

    # Check if there is data after node reconstruction (merged nodes and edges)
    use_merged_graph = result.nodes and len(result.nodes) > 0

    if use_merged_graph:
        logger.info(f"Using merged graph: {len(result.nodes)} nodes, {len(result.edges)} edges")
    else:
        logger.info(f"Building graph from paths: {len(result.paths)} paths")

    # Create endpoint nodes for each endpoint
    for end_state in result.end_states:
        llm_id = end_state.get("id") if isinstance(end_state, dict) else getattr(end_state, "id", "")
        db_end_state_id = llm_end_state_id_map.get(llm_id)

        if db_end_state_id:
            end_state_node = models.Node(
                project_id=project_id,
                label=end_state.get("label") if isinstance(end_state, dict) else end_state.label,
                description=end_state.get("description") if isinstance(end_state, dict) else end_state.description,
                node_type="end_state",
                probability=end_state.get("probability") if isinstance(end_state, dict) else end_state.probability,
                end_state_id=db_end_state_id,
            )
            db.add(end_state_node)
            db.flush()
            # Record simultaneously LLM ID and DB ID to end_state_node_map.
            end_state_node_map[db_end_state_id] = end_state_node.id
            end_state_node_map[llm_id] = end_state_node.id  # Also use LLM ID as the key for convenient later search.

    # Add initial nodes to the mapping
    node_id_map["initial"] = initial_node.id

    if use_merged_graph:
        # Merged diagram after node reconstruction
        for node_data in result.nodes:
            node_type = node_data.get("node_type", "step")

            # Skip the end node and the initial node because they have already been created.
            if node_type == "end_state":
                continue
            if node_type == "initial":
                continue

            # Map the model's end_state_id to the database ID.
            llm_es_id = node_data.get("end_state_id")
            db_es_id = llm_end_state_id_map.get(llm_es_id, llm_es_id)

            step_node = models.Node(
                project_id=project_id,
                label=node_data.get("label", ""),
                description=node_data.get("description", ""),
                node_type=node_type,
                probability=node_data.get("probability"),
                path_id=node_data.get("path_id"),
                step_number=node_data.get("step_number"),
                end_state_id=db_es_id,
                extra_data=node_data.get("extra_data") if isinstance(node_data.get("extra_data"), str) else json.dumps(node_data.get("extra_data", {}), ensure_ascii=False),
            )
            db.add(step_node)
            db.flush()

            # Record ID mapping
            if node_data.get("id"):
                node_id_map[node_data["id"]] = step_node.id

        # The canonical graph includes initial -> first-step edges; `initial`
        # is already mapped to the database node above.
        for edge_data in result.edges:
            source_id = edge_data.get("source")
            target_id = edge_data.get("target")

            # Converted to database ID.
            db_source_id = node_id_map.get(source_id)
            db_target_id = node_id_map.get(target_id)

            # If the target is the terminal node, search from the mapping.
            if not db_target_id:
                for es_id, es_node_id in end_state_node_map.items():
                    if target_id == es_id:
                        db_target_id = es_node_id
                        break

            if db_source_id and db_target_id:
                edge = models.Edge(
                    project_id=project_id,
                    source_id=db_source_id,
                    target_id=db_target_id,
                    probability=edge_data.get("probability"),
                )
                db.add(edge)
    else:
        # The original logic built from paths
        for path_data in result.paths:
            path_id = path_data.get("id", "")
            llm_end_state_id = path_data.get("end_state_id", "")
            # Map the model's end_state_id to the database ID.
            db_end_state_id = llm_end_state_id_map.get(llm_end_state_id, llm_end_state_id)
            steps = path_data.get("steps", [])

            prev_node_id = initial_node.id

            for i, step in enumerate(steps):
                step_node = models.Node(
                    project_id=project_id,
                    label=step.get("label", ""),
                    description=step.get("description", ""),
                    node_type="step",
                    probability=step.get("probability"),
                    path_id=path_id,
                    step_number=step.get("step_number", i + 1),
                    end_state_id=db_end_state_id,
                    extra_data=json.dumps({
                        "is_key_decision": step.get("is_key_decision", False),
                        "estimated_duration": step.get("estimated_duration"),
                        "stakeholder_impacts": step.get("stakeholder_impacts", {}),
                        "dependencies": step.get("dependencies", []),
                    }, ensure_ascii=False),
                )
                db.add(step_node)
                db.flush()

                # Record ID mapping
                if step.get("id"):
                    node_id_map[step["id"]] = step_node.id

                # Create a border
                edge = models.Edge(
                    project_id=project_id,
                    source_id=prev_node_id,
                    target_id=step_node.id,
                    probability=step.get("probability"),
                )
                db.add(edge)

                prev_node_id = step_node.id

            # Connect the last step to the terminal node (use LLM ID to search, because end_state_node_map also has LLM ID and DB ID)
            if llm_end_state_id and llm_end_state_id in end_state_node_map:
                final_edge = models.Edge(
                    project_id=project_id,
                    source_id=prev_node_id,
                    target_id=end_state_node_map[llm_end_state_id],
                    probability=None,  # The probability of reaching the final step and the end has already been reflected in the steps.
                )
                db.add(final_edge)

    db.commit()


# ============================================================================
# API Endpoints
# ============================================================================

@router.post("/projects/{project_id}/simulate", response_model=SimulationResponse)
async def run_simulation(
    project_id: str,
    request: SimulationRequest = None,
    db: Session = Depends(get_db),
):
    """
    Run simulation to generate the final result and path

    Args:
        project_id: Project ID
        request: Optional simulation parameters

    Returns:
        Summary of simulation results
    """
    # Get the project
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    # Check if there is context
    if not project.context:
        raise AivenirException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.VALIDATION_ERROR,
            message="Add project context before running a simulation.",
            details={"project_id": project_id}
        )

    # Prepare stakeholders
    stakeholders = [
        {
            "name": s.name,
            "leverage": s.leverage,
            "resistance": s.resistance,
            "relationship": s.relationship,
            "hidden_agenda": s.hidden_agenda,
        }
        for s in project.stakeholders
    ]

    # Run simulation
    service = get_simulation_service()

    request = request or SimulationRequest()

    try:
        result = await service.run_simulation(
            project_id=project_id,
            context=project.context,
            stakeholders=stakeholders,
            max_end_states=request.max_end_states,
            num_paths_per_end_state=request.num_paths_per_end_state,
            max_path_depth=request.max_path_depth,
            mode=request.mode,
        )
    except Exception as e:
        logger.error(f"Simulation failed: {e}", exc_info=True)
        raise EndStateGenerationFailedException(str(e))

    if not result.success:
        return SimulationResponse(
            success=False,
            project_id=project_id,
            version_id=None,
            end_states_count=0,
            paths_count=0,
            total_tokens=result.total_tokens,
            total_cost_usd=result.total_cost_usd,
            errors=result.errors,
            message="Simulation failed. See errors for details.",
        )

    # Save the results to the database and create a version
    try:
        version_id = _save_simulation_result_with_version(db, project_id, result, request.mode)
    except Exception as e:
        logger.error(f"Failed to save simulation result: {e}", exc_info=True)
        from app.exceptions import DatabaseException
        raise DatabaseException("save_simulation_result", str(e))

    return SimulationResponse(
        success=True,
        project_id=project_id,
        version_id=version_id,
        end_states_count=len(result.end_states),
        paths_count=len(result.paths),
        total_tokens=result.total_tokens,
        total_cost_usd=result.total_cost_usd,
        errors=result.errors,
        message=f"Generated {len(result.end_states)} end states and {len(result.paths)} paths. Version created: {version_id[:8]}...",
    )


@router.get("/projects/{project_id}/simulation/status", response_model=SimulationStatusResponse)
async def get_simulation_status(
    project_id: str,
    db: Session = Depends(get_db),
):
    """
    Get the simulation status of the project

    Args:
        project_id: Project ID

    Returns:
        Simulation state
    """
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    # Determine whether there is simulated data
    has_simulation = False
    nodes_count = 0
    edges_count = 0
    end_states_count = len(project.end_states)

    if project.reasoning_mode == "linear":
        # Linear reasoning mode: Check if LinearSimulationConfig is initialized.
        linear_config = db.query(models.LinearSimulationConfig).filter(
            models.LinearSimulationConfig.project_id == project_id
        ).first()

        if linear_config and linear_config.current_step >= 0:
            has_simulation = True
            # The number of nodes in linear mode is obtained from the snapshot (via linear/status API).
            # Return the placeholder value here
            nodes_count = 0
            edges_count = 0
    else:
        # End state priority mode: Check end_states and nodes table
        nodes = crud.get_nodes_by_project(db, project_id)
        edges = crud.get_edges_by_project(db, project_id)
        has_simulation = len(project.end_states) > 0 or len(nodes) > 0
        nodes_count = len(nodes)
        edges_count = len(edges)

    return SimulationStatusResponse(
        project_id=project_id,
        has_simulation=has_simulation,
        end_states_count=end_states_count,
        nodes_count=nodes_count,
        edges_count=edges_count,
    )


@router.get("/projects/{project_id}/simulation/estimate", response_model=CostEstimateResponse)
async def estimate_simulation_cost(
    project_id: str,
    max_end_states: Optional[int] = None,
    num_paths_per_end_state: Optional[int] = None,
    db: Session = Depends(get_db),
):
    """
    Estimated simulated cost (not actual execution)

    Args:
        project_id: Project ID
        max_end_states: Final number of items
        num_paths_per_end_state: The number of paths at each end of the game

    Returns:
        Cost estimation
    """
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    n_end_states = max_end_states or GenerationConfig.MAX_END_STATES
    n_paths = num_paths_per_end_state or GenerationConfig.MAX_PATHS_PER_END_STATE

    # Estimated number of calls for LLM
    # Generate the final result 1 time + n_end_states generate path
    llm_calls = 1 + n_end_states

    # Estimate tokens (roughly)
    # Input: prompt ~2000 tokens, Output: ~1500 tokens per call.
    estimated_input_tokens = llm_calls * 2000
    estimated_output_tokens = llm_calls * 1500
    total_tokens = estimated_input_tokens + estimated_output_tokens

    # Estimated cost (using Gemini Flash price)
    # Input: $0.15/1M, Output: $0.60/1M
    input_cost = (estimated_input_tokens / 1_000_000) * 0.15
    output_cost = (estimated_output_tokens / 1_000_000) * 0.60
    total_cost = input_cost + output_cost

    return CostEstimateResponse(
        estimated_llm_calls=llm_calls,
        estimated_tokens=total_tokens,
        estimated_cost_usd=round(total_cost, 4),
        breakdown={
            "generate_end_states": {
                "calls": 1,
                "tokens": 3500,
            },
            "generate_paths": {
                "calls": n_end_states,
                "tokens_per_call": 3500,
            },
            "pricing": {
                "model": settings.GOOGLE_MODEL,
                "input_per_million": 0.15,
                "output_per_million": 0.60,
            },
        },
    )


@router.get("/projects/{project_id}/end-states")
async def get_end_states(
    project_id: str,
    db: Session = Depends(get_db),
):
    """
    Get all the endings of the project

    Args:
        project_id: Project ID

    Returns:
        End state list
    """
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    end_states = []
    for es in project.end_states:
        end_states.append({
            "id": es.id,
            "label": es.label,
            "description": es.description,
            "probability": es.probability,
            "desirability": es.desirability,
            "time_to_reach": es.time_to_reach,
            "key_indicators": json.loads(es.key_indicators) if es.key_indicators else [],
        })

    return {"project_id": project_id, "end_states": end_states}


@router.get("/projects/{project_id}/paths")
async def get_paths(
    project_id: str,
    end_state_id: Optional[str] = None,
    version_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """
    Get the project path

    Args:
        project_id: Project ID
        end_state_id: Optional final result ID filtering
        version_id: Optional version ID, if specified, will be read from the version snapshot.

    Returns:
        Node and edge list
    """
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    # If the version ID is specified, read from the version snapshot.
    if version_id:
        version = crud.get_graph_version(db, version_id)
        if not version or version.project_id != project_id:
            raise AivenirException(
                status_code=http_status.HTTP_404_NOT_FOUND,
                error_code=ErrorCode.NOT_FOUND,
                message=f"Version {version_id} was not found.",
                details={"version_id": version_id}
            )

        try:
            snapshot_data = json.loads(version.snapshot_data)
        except json.JSONDecodeError:
            raise AivenirException(
                status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
                error_code=ErrorCode.INTERNAL_ERROR,
                message="Could not read the version data.",
                details={"version_id": version_id}
            )

        nodes_data = []
        for n in snapshot_data.get("nodes", []):
            # Filter
            if end_state_id and n.get("end_state_id") != end_state_id and n.get("node_type") != "initial":
                continue
            extra_data = n.get("extra_data") or {}
            if isinstance(extra_data, str):
                try:
                    extra_data = json.loads(extra_data)
                except json.JSONDecodeError:
                    extra_data = {}
            if not isinstance(extra_data, dict):
                extra_data = {}
            # The special fields of linear reasoning are also included in the metadata.
            metadata = {
                **extra_data,
                "reasoning_step": n.get("reasoning_step"),
                "is_frontier": n.get("is_frontier", False),
                "is_auto_detected_end": n.get("is_auto_detected_end", False),
            }
            nodes_data.append({
                "id": n.get("id"),
                "label": n.get("label"),
                "description": n.get("description"),
                "node_type": n.get("node_type"),
                "probability": n.get("probability"),
                "path_id": n.get("path_id"),
                "step_number": n.get("step_number"),
                "end_state_id": n.get("end_state_id"),
                "reality_status": n.get("reality_status", "pending"),
                "position": {"x": n.get("position_x"), "y": n.get("position_y")},
                "metadata": metadata,
            })

        edges_data = []
        cycle_edges_count = 0
        for e in snapshot_data.get("edges", []):
            is_cycle = e.get("is_cycle_edge", False)
            if is_cycle:
                cycle_edges_count += 1
            cycle_info = e.get("cycle_info")
            if isinstance(cycle_info, str):
                try:
                    cycle_info = json.loads(cycle_info)
                except json.JSONDecodeError:
                    cycle_info = None
            edges_data.append({
                "id": e.get("id"),
                "source": e.get("source_id") or e.get("source"),
                "target": e.get("target_id") or e.get("target"),
                "action_label": e.get("action_label"),
                "probability": e.get("probability"),
                "is_cycle_edge": is_cycle,
                "cycle_info": cycle_info,
            })

        # Get end_states from the version snapshot.
        end_states_data = []
        for es in snapshot_data.get("end_states", []):
            end_states_data.append({
                "id": es.get("id"),
                "project_id": project_id,
                "label": es.get("label"),
                "description": es.get("description"),
                "probability": es.get("probability"),
                "desirability": es.get("desirability"),
                "time_to_reach": es.get("time_to_reach"),
                "key_indicators": es.get("key_indicators", []),
            })

        # Get frontier_node_ids: read from the snapshot first, otherwise extract from the is_frontier field of the node.
        frontier_node_ids = snapshot_data.get("frontier_node_ids")
        if frontier_node_ids is None:
            # Fallback: Extract nodes ID from node data where is_frontier=True and not terminal ZXQQABQXZ.
            frontier_node_ids = [
                n["id"] for n in nodes_data
                if n.get("metadata", {}).get("is_frontier") == True
                and n.get("metadata", {}).get("is_auto_detected_end") != True
            ]

        from app.services.linear_kg_service import metadata as kg_metadata
        return {
            "project_id": project_id,
            "version_id": version_id,
            **({"knowledge_graph": snapshot_data.get('knowledge_graph') or project.linear_input.get('knowledge_graph'),
                "uncertainties": kg_metadata(snapshot_data).get('uncertainties', [])}
               if project.reasoning_mode == 'linear' and project.linear_input else {}),
            "nodes": nodes_data,
            "edges": edges_data,
            "end_states": end_states_data,
            "context": snapshot_data.get("context"),
            "stakeholders": snapshot_data.get("stakeholders"),
            "reasoning_mode": snapshot_data.get("reasoning_mode", "end_state_first"),
            "frontier_node_ids": frontier_node_ids,
            "graph_stats": {
                "has_cycles": cycle_edges_count > 0,
                "cycle_edges_count": cycle_edges_count,
            }
        }

    # Read from the original table (default behavior, compatible with existing code)
    nodes = crud.get_nodes_by_project(db, project_id)
    edges = crud.get_edges_by_project(db, project_id)

    # Filtering (if a final goal is specified)
    if end_state_id:
        nodes = [n for n in nodes if n.end_state_id == end_state_id or n.node_type == "initial"]

    # Convert to response format
    nodes_data = []
    for n in nodes:
        nodes_data.append({
            "id": n.id,
            "label": n.label,
            "description": n.description,
            "node_type": n.node_type,
            "probability": n.probability,
            "path_id": n.path_id,
            "step_number": n.step_number,
            "end_state_id": n.end_state_id,
            "reality_status": n.reality_status,
            "position": {"x": n.position_x, "y": n.position_y},
            "metadata": json.loads(n.extra_data) if n.extra_data else {},
        })

    edges_data = []
    cycle_edges_count = 0
    for e in edges:
        is_cycle = getattr(e, 'is_cycle_edge', False) or False
        if is_cycle:
            cycle_edges_count += 1
        cycle_info = getattr(e, 'cycle_info', None)
        if isinstance(cycle_info, str) and cycle_info:
            try:
                cycle_info = json.loads(cycle_info)
            except json.JSONDecodeError:
                cycle_info = None
        edges_data.append({
            "id": e.id,
            "source": e.source_id,
            "target": e.target_id,
            "action_label": e.action_label,
            "probability": e.probability,
            "is_cycle_edge": is_cycle,
            "cycle_info": cycle_info,
        })

    return {
        "project_id": project_id,
        "current_version_id": project.current_version_id,
        "nodes": nodes_data,
        "edges": edges_data,
        "reasoning_mode": project.reasoning_mode,
        "graph_stats": {
            "has_cycles": cycle_edges_count > 0,
            "cycle_edges_count": cycle_edges_count,
        }
    }


@router.delete("/projects/{project_id}/simulation", status_code=204)
async def clear_simulation(
    project_id: str,
    db: Session = Depends(get_db),
):
    """
    Simulated data for the deletion project

    Args:
        project_id: Project ID
    """
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    crud.clear_project_simulation(db, project_id)


def _sync_snapshot_to_tables(db: Session, project_id: str, snapshot_data: dict) -> None:
    """
    Synchronize snapshot data from the version back to the database table (nodes, edges, end_states).

    Used for multiple universe version branch: Ensure that the database tables are consistent with the snapshot of the current version before marking reality.

    Args:
        db: Database session
        project_id: Project ID
        snapshot_data: Version snapshot data
    """
    # Delete old data
    crud.clear_project_simulation(db, project_id)
    db.flush()

    # ID mapping table: Old ID in the snapshot -> New ID in the database.
    # Used to handle ID conflicts (simple ID in the snapshot may conflict with other projects)
    end_state_id_map = {}

    # Save EndStates
    for es_data in snapshot_data.get("end_states", []):
        original_id = es_data.get("id", "")

        # Check if ID conflicts with other projects.
        existing = db.query(models.EndState).filter(
            models.EndState.id == original_id
        ).first()

        if existing and existing.project_id != project_id:
            # ID conflict, generate new ID.
            new_id = str(uuid.uuid4())
            end_state_id_map[original_id] = new_id
            logger.info(f"[SyncSnapshot] EndState ID conflict: {original_id} -> {new_id}")
        else:
            new_id = original_id or str(uuid.uuid4())
            end_state_id_map[original_id] = new_id

        end_state = models.EndState(
            id=new_id,
            project_id=project_id,
            label=es_data.get("label", ""),
            description=es_data.get("description", ""),
            probability=es_data.get("probability", 0),
            desirability=es_data.get("desirability"),
            time_to_reach=es_data.get("time_to_reach"),
            key_indicators=json.dumps(es_data.get("key_indicators", []), ensure_ascii=False),
        )
        db.add(end_state)

    # Save Nodes
    from app.services.linear_kg_service import kg_node
    for node_data in snapshot_data.get("nodes", []):
        extra_data = node_data.get("extra_data")
        if isinstance(extra_data, dict):
            extra_data = json.dumps(extra_data, ensure_ascii=False)

        # Map end_state_id (if there is a conflict, it will be regenerated)
        original_es_id = node_data.get("end_state_id")
        mapped_es_id = end_state_id_map.get(original_es_id, original_es_id) if original_es_id else None

        node = models.Node(
            id=node_data.get("id", str(uuid.uuid4())),
            project_id=project_id,
            label=node_data.get("label", ""),
            description=node_data.get("description", ""),
            node_type=node_data.get("node_type", "step"),
            probability=node_data.get("probability"),
            path_id=node_data.get("path_id"),
            step_number=node_data.get("step_number"),
            end_state_id=mapped_es_id,
            reality_status=node_data.get("reality_status", "pending"),
            position_x=node_data.get("position_x"),
            position_y=node_data.get("position_y"),
            extra_data=extra_data,
            # Linear reasoning special fields
            reasoning_step=node_data.get("reasoning_step"),
            is_frontier=node_data.get("is_frontier", False),
            merged_from_ids=json.dumps(node_data.get("merged_from_ids")) if node_data.get("merged_from_ids") else None,
            **({"actual_outcome": node_data.get("actual_outcome"),
                "actual_time": datetime.fromisoformat(node_data["actual_time"]) if node_data.get("actual_time") else None}
               if kg_node(node_data) else {}),
        )
        db.add(node)

    # Save Edges
    for edge_data in snapshot_data.get("edges", []):
        source_id = edge_data.get("source_id") or edge_data.get("source", "")
        target_id = edge_data.get("target_id") or edge_data.get("target", "")

        edge = models.Edge(
            id=edge_data.get("id", str(uuid.uuid4())),
            project_id=project_id,
            source_id=source_id,
            target_id=target_id,
            action_label=edge_data.get("action_label"),
            probability=edge_data.get("probability"),
            is_cycle_edge=edge_data.get("is_cycle_edge", False),
            cycle_info=json.dumps(edge_data.get("cycle_info")) if edge_data.get("cycle_info") else None,
        )
        db.add(edge)

    db.flush()

    # Frontier with synchronized linear reasoning (if included in the snapshot)
    frontier_node_ids = snapshot_data.get("frontier_node_ids")
    reasoning_mode = snapshot_data.get("reasoning_mode")

    if reasoning_mode == "linear":
        linear_config = db.query(models.LinearSimulationConfig).filter(
            models.LinearSimulationConfig.project_id == project_id
        ).first()

        if linear_config:
            # Update frontier to the value in the snapshot
            if frontier_node_ids is not None:
                linear_config.current_frontier = json.dumps(frontier_node_ids)
                logger.info(f"[SyncSnapshot] Updated linear frontier to snapshot value: {frontier_node_ids}")
            else:
                # There is no frontier_node_ids (old version) in the snapshot, so it's inferred that it's frontier.
                # Frontier = all pending nodes with the maximum reasoning_step value.
                nodes_data = snapshot_data.get("nodes", [])
                max_step = max([n.get("reasoning_step", 0) or 0 for n in nodes_data], default=0)
                inferred_frontier = [
                    n["id"] for n in nodes_data
                    if (n.get("reasoning_step", 0) or 0) == max_step
                    and n.get("node_type") != "initial"
                    and n.get("reality_status", "pending") == "pending"
                ]
                linear_config.current_frontier = json.dumps(inferred_frontier)
                logger.info(f"[SyncSnapshot] Inferred linear frontier from snapshot (step {max_step}): {inferred_frontier}")
            db.flush()

    logger.info(f"[SyncSnapshot] Synced snapshot to tables for project {project_id}")


# ============================================================================
# Reality Marking Endpoints
# ============================================================================

class MarkRealityRequest(BaseModel):
    """Mark real requests"""
    outcome_type: str = Field(..., description="Result type: End state mode (better/expected/worse/different), linear mode (confirmed/modified/rejected)")
    actual_outcome: Optional[str] = Field(None, description="Description of the actual results")
    user_notes: Optional[str] = Field(None, description="User notes")
    new_facts: Optional[List[str]] = Field(None, description="New discoveries")
    actual_date: Optional[str] = Field(None, description="Actual occurrence date (ISO 8601)")


# Effective outcome_type in different modes
LINEAR_OUTCOME_TYPES = {"confirmed", "modified", "rejected"}
ENDSTATE_OUTCOME_TYPES = {"better", "expected", "worse", "different"}


class MarkRealityResponse(BaseModel):
    """Mark real response"""
    success: bool
    node_id: str
    reality_checkpoint_id: str
    excluded_nodes_count: int
    excluded_paths: List[str]
    message: str
    new_version_id: Optional[str] = None  # New created version ID
    # Automatic progress results (reality-driven mode)
    auto_advanced: bool = False  # Has it been automatically advanced?
    # When the marker itself has already been saved, automatic progression may not be completed because the model service or step limit has not been reached. This field
    # Only provide reasons that can be displayed and operated on, without exposing the full response of upstream services to the client.
    auto_advance_status: str = "not_attempted"  # advanced | rate_limited | max_steps_reached | failed | not_attempted
    new_nodes: Optional[List[dict]] = None  # Newly generated nodes
    new_frontier: Optional[List[str]] = None  # New frontier node ID


@router.post("/projects/{project_id}/nodes/{node_id}/mark-reality", response_model=MarkRealityResponse)
async def mark_node_as_reality(
    project_id: str,
    node_id: str,
    request: MarkRealityRequest,
    db: Session = Depends(get_db),
):
    """
    Mark the node as real (has occurred)

    This will:
    1. Update the reality_status of the node to 'happened'
    2. Create RealityCheckpoint records
    3. Automatic pruning of mutually exclusive paths (other branches on the same level)
    4. Create a new version snapshot record

    Args:
        project_id: Project ID
        node_id: Node ID
        request: Mark request

    Returns:
        Mark the results, including the number of nodes excluded and the new version ID.
    """
    # The verification project exists
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    if project.reasoning_mode == 'linear' and project.linear_input:
        from fastapi import HTTPException
        raise HTTPException(403, 'Use the Watcher check or retry action to verify KG-backed linear events.')

    # ========== Verify if outcome_type matches the pattern ==========
    if project.reasoning_mode == "linear":
        if request.outcome_type not in LINEAR_OUTCOME_TYPES:
            from fastapi import HTTPException
            raise HTTPException(
                status_code=400,
                detail=f"Linear mode accepts only {', '.join(LINEAR_OUTCOME_TYPES)}. Received: {request.outcome_type}"
            )
    else:
        if request.outcome_type not in ENDSTATE_OUTCOME_TYPES:
            from fastapi import HTTPException
            raise HTTPException(
                status_code=400,
                detail=f"End-state mode accepts only {', '.join(ENDSTATE_OUTCOME_TYPES)}. Received: {request.outcome_type}"
            )

    # ========== Multiple universe branches: Synchronize the current version snapshot to the database table ==========
    # This ensures that we are operating with the data from the current version, rather than the residual data from other versions.
    if project.current_version_id:
        version = crud.get_graph_version(db, project.current_version_id)
        if version and version.snapshot_data:
            try:
                snapshot = json.loads(version.snapshot_data)

                # The current version of the snapshot is the interface showing the final priority, and the image source is returned upon request.
                # First verify ID to avoid clearing and rebuilding the compatibility table before the invalid request is returned with 404.
                snapshot_node_ids = {
                    node_data.get("id")
                    for node_data in snapshot.get("nodes", [])
                    if node_data.get("id")
                }
                if node_id not in snapshot_node_ids:
                    raise NodeNotFoundException(node_id)

                # 🔧 Bug fix: In linear mode, check if the snapshot version is the latest.
                # Avoid old snapshots overwriting the updated frontier status
                should_sync = True
                if project.reasoning_mode == "linear":
                    # In linear mode, synchronization only occurs when the snapshot version ID is equal to the current version ID.
                    # This prevents old snapshots from overwriting the new state
                    if version.id != project.current_version_id:
                        should_sync = False
                        logger.info(f"[MarkReality] Skipping snapshot sync for linear mode - version mismatch (version={version.id}, current={project.current_version_id})")

                if should_sync:
                    _sync_snapshot_to_tables(db, project_id, snapshot)
                    logger.info(f"[MarkReality] Synced version {version.id} snapshot to tables before marking")
            except json.JSONDecodeError:
                logger.warning(f"[MarkReality] Failed to parse snapshot data for version {version.id}")

    # The verification node exists (it has already synchronized from the correct version snapshot at this time)
    node = db.query(models.Node).filter(
        models.Node.id == node_id,
        models.Node.project_id == project_id
    ).first()

    if not node:
        raise NodeNotFoundException(node_id)

    # ========== Linear reasoning mode verification: Only allow marking frontier nodes ==========
    if project.reasoning_mode == "linear":
        linear_config = db.query(models.LinearSimulationConfig).filter(
            models.LinearSimulationConfig.project_id == project_id
        ).first()

        if not linear_config:
            from fastapi import HTTPException
            raise HTTPException(
                status_code=400,
                detail="Linear simulation not initialized. Please start linear reasoning first."
            )

        # Analyze the current frontier
        try:
            current_frontier = json.loads(linear_config.current_frontier or "[]")
        except json.JSONDecodeError:
            current_frontier = []

        # Verify if the verification node is in frontier
        if node_id not in current_frontier:
            from fastapi import HTTPException
            raise HTTPException(
                status_code=400,
                detail=f"In linear mode, only frontier nodes can be marked as reality. "
                       f"This node (step {node.reasoning_step}) is not in the current frontier. "
                       f"Current frontier nodes: {', '.join(current_frontier[:3])}"
            )

    # Update node status
    # Linear mode + rejected: nodes are marked as "excluded" (predicted not to occur), not marked as "happened"
    is_linear_rejected = (project.reasoning_mode == "linear" and request.outcome_type == "rejected")
    if is_linear_rejected:
        node.reality_status = "excluded"
    else:
        node.reality_status = "happened"
    node.marked_at = datetime.utcnow()
    node.actual_outcome = request.actual_outcome

    # Detect the endpoint node markers
    if node.node_type == "end_state":
        logger.info(
            f"End state node {node.id} marked as happened. "
            f"Project {project_id} reached conclusion (End state: {node.label})"
        )

    # Create RealityCheckpoint
    checkpoint = models.RealityCheckpoint(
        project_id=project_id,
        node_id=node_id,
        outcome_type=request.outcome_type,
        user_notes=request.user_notes,
        new_facts=json.dumps(request.new_facts or [], ensure_ascii=False),
    )

    if request.actual_date:
        from datetime import datetime as dt
        checkpoint.actual_date = dt.fromisoformat(request.actual_date)

    db.add(checkpoint)
    db.flush()

    # Branching with mutual exclusion pruning
    # Linear mode + rejected: No pruning of sibling nodes (the rejected prediction does not affect other branches)
    excluded_nodes = []
    excluded_paths = []
    if not is_linear_rejected:
        excluded_nodes, excluded_paths = _prune_alternative_branches(db, node)

    # ========== Linear reasoning mode: Update frontier ==========
    if project.reasoning_mode == "linear":
        linear_config = db.query(models.LinearSimulationConfig).filter(
            models.LinearSimulationConfig.project_id == project_id
        ).first()

        if linear_config:
            if is_linear_rejected:
                # rejected: Remove rejected nodes from frontier, keep sibling nodes
                try:
                    old_frontier = json.loads(linear_config.current_frontier or "[]")
                except json.JSONDecodeError:
                    old_frontier = []
                new_frontier_ids = [fid for fid in old_frontier if fid != node_id]
                linear_config.current_frontier = json.dumps(new_frontier_ids)
                logger.info(f"[MarkReality] Rejected node {node_id}, removed from frontier. Remaining: {new_frontier_ids}")
            else:
                # confirmed/modified: This node has become the only frontier, waiting for automatic advancement.
                linear_config.current_frontier = json.dumps([node_id])
                logger.info(f"[MarkReality] Updated frontier to marked node: {node_id}")
            db.flush()

    # ========== Create a new version snapshot ==========
    # Get frontier for linear reasoning (if applicable)
    frontier_node_ids = None
    if project.reasoning_mode == "linear":
        linear_config = db.query(models.LinearSimulationConfig).filter(
            models.LinearSimulationConfig.project_id == project_id
        ).first()
        if linear_config:
            try:
                frontier_node_ids = json.loads(linear_config.current_frontier or "[]")
            except json.JSONDecodeError:
                frontier_node_ids = []

    new_version_id = _create_version_after_mark_reality(
        db=db,
        project=project,
        marked_node=node,
        excluded_node_ids=excluded_nodes,
        reasoning_mode=project.reasoning_mode,
        frontier_node_ids=frontier_node_ids,
    )

    db.commit()

    # ========== Reality-driven: Automatically advances to the next level after marking ==========
    auto_advanced = False
    auto_advance_status = "not_attempted"
    new_nodes = None
    new_frontier = None

    if project.reasoning_mode == "linear" and request.outcome_type in ("confirmed", "modified"):
        # This manual interface only attempts to advance the linear plot after confirmation or correction.
        try:
            advance_result = await _auto_advance_after_mark(
                db=db,
                project=project,
                marked_node_id=node_id,
            )
            if advance_result.get("success"):
                auto_advanced = True
                auto_advance_status = "advanced"
                new_nodes = advance_result.get("new_nodes", [])
                new_frontier = advance_result.get("new_frontier", [])
                new_version_id = advance_result.get("new_version_id", new_version_id)
                logger.info(f"[MarkReality] Auto-advanced after marking node {node_id}, generated {len(new_nodes)} new nodes")
            else:
                auto_advance_status = advance_result["status"]
                log_status = logger.info if auto_advance_status == "awaiting_confirmation" else logger.warning
                log_status(
                    "[MarkReality] Reality was marked but auto-advance did not complete: %s",
                    auto_advance_status,
                )
        except Exception as e:
            logger.warning(f"[MarkReality] Auto-advance failed: {e}")
            # No exceptions were thrown, the marking was successful, but the automatic progress failed.
            auto_advance_status = _classify_auto_advance_failure(str(e))

    return MarkRealityResponse(
        success=True,
        node_id=node_id,
        reality_checkpoint_id=checkpoint.id,
        excluded_nodes_count=len(excluded_nodes),
        excluded_paths=excluded_paths,
        message=f"Node marked as reality. {len(excluded_nodes)} alternative nodes excluded." +
                (f" Auto-advanced with {len(new_nodes)} new nodes." if auto_advanced else ""),
        new_version_id=new_version_id,
        auto_advanced=auto_advanced,
        auto_advance_status=auto_advance_status,
        new_nodes=new_nodes,
        new_frontier=new_frontier,
    )


def _create_version_after_mark_reality(
    db: Session,
    project: models.Project,
    marked_node: models.Node,
    excluded_node_ids: List[str],
    reasoning_mode: str = "end_state_first",
    frontier_node_ids: Optional[List[str]] = None,
) -> str:
    """
    Create a new version snapshot after marking as real

    Args:
        db: Database session
        project: Project object
        marked_node: Marked as a real node
        excluded_node_ids: List of excluded nodes ID.
        reasoning_mode: Inference mode ("end_state_first" | "linear")
        frontier_node_ids: Frontier node list under linear reasoning mode

    Returns:
        New version ID
    """
    project_id = project.id

    # ========== Linear mode: Read data from the current version's snapshot ==========
    # The data in the linear mode are completely stored in snapshot_data, without using the Node/Edge table.
    # This way, you can retain the fields unique to linear modes such as reasoning_step, is_frontier, etc.
    if reasoning_mode == "linear" and project.current_version_id:
        parent_version = crud.get_graph_version(db, project.current_version_id)
        if parent_version and parent_version.snapshot_data:
            try:
                parent_snapshot = json.loads(parent_version.snapshot_data)

                # Read nodes, edges, and endpoints from the snapshot
                nodes_snapshot = parent_snapshot.get("nodes", [])
                edges_snapshot = parent_snapshot.get("edges", [])
                end_states_snapshot = parent_snapshot.get("end_states", [])
                stakeholders_snapshot = parent_snapshot.get("stakeholders", [])

                # Update marked nodes and excluded nodes reality_status.
                excluded_set = set(excluded_node_ids)
                for node in nodes_snapshot:
                    if node.get("id") == marked_node.id:
                        # Use the actual reality_status (confirmed/modified="happened", rejected="excluded")
                        node["reality_status"] = marked_node.reality_status
                        node["is_frontier"] = node.get("id") in (frontier_node_ids or [])
                    elif node.get("id") in excluded_set:
                        node["reality_status"] = "excluded"
                        node["is_frontier"] = False

                snapshot_data = {
                    "context": project.context,
                    "stakeholders": stakeholders_snapshot,
                    "end_states": end_states_snapshot,
                    "nodes": nodes_snapshot,
                    "edges": edges_snapshot,
                    "reasoning_mode": reasoning_mode,
                }

                # Includes frontier nodes
                if frontier_node_ids is not None:
                    snapshot_data["frontier_node_ids"] = frontier_node_ids

                logger.info(f"[MarkReality] Linear mode: read {len(nodes_snapshot)} nodes, {len(edges_snapshot)} edges from parent snapshot")

                # Skip the logic of the priority end state mode below and directly create a version.
                return _finalize_mark_reality_version(
                    db, project, marked_node, excluded_node_ids,
                    reasoning_mode, frontier_node_ids, snapshot_data
                )

            except json.JSONDecodeError:
                logger.warning(f"[MarkReality] Failed to parse parent snapshot, falling back to table read")

    # ========== End state priority mode: Read data from Node/Edge ==========
    # Get all current nodes and edges
    all_nodes = db.query(models.Node).filter(
        models.Node.project_id == project_id
    ).all()
    all_edges = db.query(models.Edge).filter(
        models.Edge.project_id == project_id
    ).all()

    # Get the final result
    end_states = db.query(models.EndState).filter(
        models.EndState.project_id == project_id
    ).all()

    # Obtain stakeholders
    stakeholders_snapshot = [
        {
            "id": s.id,
            "name": s.name,
            "leverage": s.leverage,
            "resistance": s.resistance,
            "relationship": s.relationship,
            "hidden_agenda": s.hidden_agenda,
        }
        for s in project.stakeholders
    ]

    # Build snapshot data
    end_states_snapshot = []
    for es in end_states:
        end_states_snapshot.append({
            "id": es.id,
            "label": es.label,
            "description": es.description,
            "probability": es.probability,
            "desirability": es.desirability,
            "time_to_reach": es.time_to_reach,
            "key_indicators": json.loads(es.key_indicators) if es.key_indicators else [],
        })

    nodes_snapshot = []
    for n in all_nodes:
        extra_data = n.extra_data
        if isinstance(extra_data, str):
            try:
                extra_data = json.loads(extra_data)
            except json.JSONDecodeError:
                extra_data = {}
        nodes_snapshot.append({
            "id": n.id,
            "label": n.label,
            "description": n.description,
            "node_type": n.node_type,
            "probability": n.probability,
            "position_x": n.position_x,
            "position_y": n.position_y,
            "path_id": n.path_id,
            "step_number": n.step_number,
            "end_state_id": n.end_state_id,
            "reality_status": n.reality_status,  # Includes updated status
            "extra_data": extra_data,
        })

    edges_snapshot = []
    for e in all_edges:
        edges_snapshot.append({
            "id": e.id,
            "source_id": e.source_id,
            "target_id": e.target_id,
            "action_label": e.action_label,
            "probability": e.probability,
            "is_cycle_edge": getattr(e, 'is_cycle_edge', False),
            "cycle_info": getattr(e, 'cycle_info', None),
        })

    snapshot_data = {
        "context": project.context,
        "stakeholders": stakeholders_snapshot,
        "end_states": end_states_snapshot,
        "nodes": nodes_snapshot,
        "edges": edges_snapshot,
        "reasoning_mode": reasoning_mode,  # Includes reasoning mode
    }

    # Linear reasoning mode: includes frontier nodes
    if reasoning_mode == "linear" and frontier_node_ids is not None:
        snapshot_data["frontier_node_ids"] = frontier_node_ids

    return _finalize_mark_reality_version(
        db, project, marked_node, excluded_node_ids,
        reasoning_mode, frontier_node_ids, snapshot_data
    )


def _finalize_mark_reality_version(
    db: Session,
    project: models.Project,
    marked_node: models.Node,
    excluded_node_ids: List[str],
    reasoning_mode: str,
    frontier_node_ids: Optional[List[str]],
    snapshot_data: dict,
) -> str:
    """
    The general logic for completing version creation (for _create_version_after_mark_reality to call)
    """
    project_id = project.id

    # Get information about the current version
    parent_version_id = project.current_version_id
    parent_version = None
    if parent_version_id:
        parent_version = crud.get_graph_version(db, parent_version_id)

    # Confirm tree_id and version number.
    if parent_version:
        tree_id = parent_version.tree_id
        # Create a new version under the same tree, using the maximum version number +1 within the tree to avoid duplicates.
        version_number = crud.get_next_version_number(db, project_id, tree_id)
        tree_number = parent_version.tree_number
    else:
        # No parent version, create a new tree
        tree_id = str(uuid.uuid4())
        tree_number = crud.get_next_tree_number(db, project_id)
        version_number = 1

    # Version metadata
    version_meta = {
        "source": "mark_reality",
        "marked_node_id": marked_node.id,
        "marked_node_label": marked_node.label,
        "excluded_count": len(excluded_node_ids),
        "reasoning_mode": reasoning_mode,
    }

    # Linear reasoning mode: Record frontier and retain state
    if reasoning_mode == "linear":
        version_meta["frontier_preserved"] = True
        version_meta["frontier_count"] = len(frontier_node_ids) if frontier_node_ids else 0

    # Create version records
    version = crud.create_graph_version(
        db=db,
        project_id=project_id,
        tree_id=tree_id,
        tree_number=tree_number,
        version_number=version_number,
        source="mark_reality",
        snapshot_data=json.dumps(snapshot_data, ensure_ascii=False),
        parent_version_id=parent_version_id,
        label=f"Reality marked: {marked_node.label[:20]}",
        version_metadata=json.dumps(version_meta, ensure_ascii=False),
    )

    # Update the current version of the project
    project.current_version_id = version.id

    logger.info(f"[MarkReality] Created new version {version.id} after marking node {marked_node.id}")

    return version.id


def _classify_auto_advance_failure(error: str) -> str:
    """Map provider failures to a small, user-actionable status vocabulary."""
    if "OpenRouter HTTP 429" in error:
        return "rate_limited"
    return "failed"


async def _auto_advance_after_mark(
    db: Session,
    project: models.Project,
    marked_node_id: str,
) -> dict:
    """
    Automatically advance to the next level after marking reality (core logic of the reality-driven mode)

    Args:
        db: Database session
        project: Project object
        marked_node_id: Marked node ID.

    Returns:
        Return to the new node and version when successful; return to ``success=False`` with the security status code when not progressing.
    """
    project_id = project.id

    # Get linear reasoning configuration
    config = db.query(models.LinearSimulationConfig).filter(
        models.LinearSimulationConfig.project_id == project_id
    ).first()

    if not config:
        logger.warning(f"[AutoAdvance] No linear config found for project {project_id}")
        return {"success": False, "status": "failed"}

    # Check if you have reached the maximum number of steps
    if config.current_step >= config.max_total_steps:
        logger.info(f"[AutoAdvance] Max steps ({config.max_total_steps}) reached, skip auto-advance")
        return {"success": False, "status": "max_steps_reached"}

    # Read nodes and edges from the current version of snapshot_data.
    if not project.current_version_id:
        logger.warning(f"[AutoAdvance] No current version found for project {project_id}")
        return {"success": False, "status": "failed"}

    version = db.query(models.GraphVersion).filter(
        models.GraphVersion.id == project.current_version_id
    ).first()

    if not version or not version.snapshot_data:
        logger.warning(f"[AutoAdvance] Version snapshot not found for project {project_id}")
        return {"success": False, "status": "failed"}

    snapshot = json.loads(version.snapshot_data)
    nodes_data = snapshot.get("nodes", [])
    edges_data = snapshot.get("edges", [])

    from app.services.linear_kg_service import kg_node
    kg_flow = any(kg_node(n) for n in nodes_data)
    current_frontier = json.loads(config.current_frontier or '[]') if kg_flow else [marked_node_id]
    if kg_flow and not project.linear_input:
        return {"success": False, "status": "failed"}
    if kg_flow:
        by_id = {n['id']: n for n in nodes_data}
        if not current_frontier or any(by_id.get(i, {}).get('reality_status') != 'happened' for i in current_frontier):
            return {"success": False, "status": "awaiting_confirmation"}

    # Get review information
    reality_checkpoints = []
    checkpoints = db.query(models.RealityCheckpoint).filter(
        models.RealityCheckpoint.project_id == project_id
    ).order_by(models.RealityCheckpoint.marked_at.desc()).limit(5).all()

    for cp in checkpoints:
        reality_checkpoints.append({
            "node_id": cp.node_id,
            "outcome_type": cp.outcome_type,
            "user_notes": cp.user_notes,
            "new_facts": cp.new_facts,
        })

    # Call LinearReasoningService to proceed further.
    service = get_linear_reasoning_service()
    result = await service.advance_one_step(
        project_id=project_id,
        context=project.context,
        **({"initialization": project.linear_input} if kg_flow and project.linear_input else {}),
        nodes=nodes_data,
        edges=edges_data,
        current_frontier=current_frontier,
        current_step=config.current_step,
        config={
            "max_branches_per_step": config.max_branches_per_step,
            "merge_frequency": config.merge_frequency,
        },
        reality_checkpoints=reality_checkpoints,
    )

    if not result.success:
        logger.warning(f"[AutoAdvance] Advance failed: {result.errors}")
        return {
            "success": False,
            "status": _classify_auto_advance_failure(" ".join(result.errors)),
            "llm_calls": getattr(result, "llm_calls", []),
        }

    if kg_flow:
        db.refresh(project)
        if project.current_version_id != version.id:
            return {"success": False, "status": "failed"}

    # Update configuration
    config.current_step = result.step_number
    config.current_frontier = json.dumps(result.new_frontier)

    # Update the status of the node is_frontier in the snapshot.
    for node in nodes_data:
        if node.get("id") in current_frontier:
            node["is_frontier"] = False

    # Add new nodes and edges
    nodes_data.extend(result.new_nodes)
    edges_data.extend(result.new_edges)

    # Go to duplicate nodes
    seen_node_ids = set()
    unique_nodes = []
    for node in nodes_data:
        node_id = node.get("id")
        if node_id and node_id not in seen_node_ids:
            unique_nodes.append(node)
            seen_node_ids.add(node_id)

    # Go to the heavy side
    seen_edge_ids = set()
    unique_edges = []
    for edge in edges_data:
        edge_id = edge.get("id")
        if edge_id and edge_id not in seen_edge_ids:
            # Standardized key names for edges
            normalized_edge = {
                "id": edge_id,
                "source_id": edge.get("source_id") or edge.get("source"),
                "target_id": edge.get("target_id") or edge.get("target"),
                "probability": edge.get("probability"),
            }
            unique_edges.append(normalized_edge)
            seen_edge_ids.add(edge_id)

    # Update snapshot
    snapshot["nodes"] = unique_nodes
    snapshot["edges"] = unique_edges
    snapshot["frontier_node_ids"] = result.new_frontier

    # Create a new version
    parent_version_id = project.current_version_id
    parent_version = crud.get_graph_version(db, parent_version_id)

    tree_id = parent_version.tree_id if parent_version else str(uuid.uuid4())
    tree_number = parent_version.tree_number if parent_version else crud.get_next_tree_number(db, project_id)
    version_number = crud.get_next_version_number(db, project_id, tree_id)

    new_version = crud.create_graph_version(
        db=db,
        project_id=project_id,
        tree_id=tree_id,
        tree_number=tree_number,
        version_number=version_number,
        source="auto_advance",
        snapshot_data=json.dumps(snapshot, ensure_ascii=False),
        parent_version_id=parent_version_id,
        label=f"Automatic propulsion: Steps {result.step_number}",
        version_metadata=json.dumps({
            "source": "auto_advance",
            "step_number": result.step_number,
            "new_nodes_count": len(result.new_nodes),
            "triggered_by": marked_node_id,
        }, ensure_ascii=False),
    )

    # Update the current version of the project
    project.current_version_id = new_version.id

    # Record LLM call log
    for call in result.llm_calls:
        crud.log_llm_call(
            db,
            project_id=project_id,
            prompt_type=call.get("node", "auto_advance"),
            model_name=call.get("model", "unknown"),
            input_tokens=call.get("input_tokens", 0),
            output_tokens=call.get("output_tokens", 0),
            latency_ms=call.get("latency_ms", 0),
            success=call.get("success", True),
            auto_commit=False,  # Not automatic commit, unified commit from below.
        )

    db.commit()

    logger.info(f"[AutoAdvance] Successfully advanced to step {result.step_number} with {len(result.new_nodes)} new nodes")

    return {
        "success": True,
        "status": "advanced",
        "new_nodes": result.new_nodes,
        "new_frontier": result.new_frontier,
        "new_version_id": new_version.id,
        "step_number": result.step_number,
        "llm_calls": getattr(result, "llm_calls", []),
    }


@router.get("/projects/{project_id}/reality-checkpoints")
async def get_reality_checkpoints(
    project_id: str,
    db: Session = Depends(get_db),
):
    """
    Get all the real markers for the project

    Args:
        project_id: Project ID

    Returns:
        List of real marker points (sorted by time)
    """
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    checkpoints = db.query(models.RealityCheckpoint).filter(
        models.RealityCheckpoint.project_id == project_id
    ).order_by(models.RealityCheckpoint.marked_at).all()

    result = []
    for cp in checkpoints:
        node = db.query(models.Node).filter(models.Node.id == cp.node_id).first()
        result.append({
            "id": cp.id,
            "node_id": cp.node_id,
            "node_label": node.label if node else "Unknown",
            "marked_at": cp.marked_at.isoformat() if cp.marked_at else None,
            "actual_date": cp.actual_date.isoformat() if cp.actual_date else None,
            "outcome_type": cp.outcome_type,
            "user_notes": cp.user_notes,
            "new_facts": json.loads(cp.new_facts) if cp.new_facts else [],
        })

    return {"project_id": project_id, "checkpoints": result}


# ============================================================================
# Helper Functions for Reality Marking
# ============================================================================

def _prune_alternative_branches(
    db: Session,
    marked_node: models.Node,
) -> tuple[List[str], List[str]]:
    """
    Branching with mutual exclusion pruning

    Correct logic (two-step method):
    1. Step 1: Find all the parent nodes of marked_node and mark all other child nodes (sibling branches) of the parent nodes as excluded.
    2. Step 2: Traverse all reachable nodes from marked_node downwards, ensuring they are not excluded (returned to pending status).

    This can be handled correctly:
    - Brother branches are excluded
    - But if the descendants of the sibling branch can also reach the (convergence point) from marked_node, then retain.

    Args:
        db: Database session
        marked_node: Marked as a real node

    Returns:
        (excluded_node_ids, excluded_path_ids) - Excluded nodes and paths ID.
    """
    project_id = marked_node.project_id
    logger.info(f"[Prune] Starting prune for marked node: {marked_node.id} ({marked_node.label})")

    # Get all nodes and edges
    all_nodes = db.query(models.Node).filter(
        models.Node.project_id == project_id
    ).all()
    all_edges = db.query(models.Edge).filter(
        models.Edge.project_id == project_id
    ).all()

    # Build the mapping from node ID to node objects
    node_map = {n.id: n for n in all_nodes}

    logger.info(f"[Prune] Total nodes: {len(all_nodes)}, Total edges: {len(all_edges)}")

    # Build the adjacency table
    forward_adj = {}  # source -> [targets]
    backward_adj = {}  # target -> [sources]
    for edge in all_edges:
        if edge.source_id not in forward_adj:
            forward_adj[edge.source_id] = []
        forward_adj[edge.source_id].append(edge.target_id)

        if edge.target_id not in backward_adj:
            backward_adj[edge.target_id] = []
        backward_adj[edge.target_id].append(edge.source_id)

    # Collect all happened nodes
    happened_nodes = {n.id for n in all_nodes if n.reality_status == "happened"}
    happened_nodes.add(marked_node.id)

    logger.info(f"[Prune] Happened nodes: {len(happened_nodes)}")

    # ========== Step 1: Mark all sibling branches and their descendants as excluded ==========
    excluded_set = set()

    def mark_subtree_excluded(node_id: str, visited: set):
        """The recursively marked subtree is excluded."""
        if node_id in visited:
            return
        visited.add(node_id)

        node = node_map.get(node_id)
        if node and node.reality_status != "happened":
            excluded_set.add(node_id)

        for child_id in forward_adj.get(node_id, []):
            mark_subtree_excluded(child_id, visited)

    # For each happened node, find its parent node and exclude sibling branches.
    for happened_id in happened_nodes:
        parent_ids = backward_adj.get(happened_id, [])
        for parent_id in parent_ids:
            # Find all child nodes of the parent node.
            sibling_ids = forward_adj.get(parent_id, [])
            for sibling_id in sibling_ids:
                if sibling_id not in happened_nodes:
                    # This is a sibling branch, and mark it and all its descendants as excluded.
                    logger.info(f"[Prune] Marking sibling branch from {sibling_id}")
                    mark_subtree_excluded(sibling_id, set())

    logger.info(f"[Prune] After step 1, candidates for exclusion: {len(excluded_set)}")

    # ========== Step 2: Traverse only downward from the current marked node; nodes that can be reached should not be excluded ==========
    # Important: Traverse only from the most recently marked node downwards, not all nodes that have occurred.
    # This ensures that nodes that were previously excluded will not be incorrectly restored because they can be reached from earlier existing nodes.
    reachable_from_marked = set()

    def collect_reachable(start_id: str):
        """Collect all reachable nodes from the starting point downwards."""
        queue = [start_id]
        while queue:
            current_id = queue.pop(0)
            if current_id in reachable_from_marked:
                continue
            reachable_from_marked.add(current_id)
            for child_id in forward_adj.get(current_id, []):
                if child_id not in reachable_from_marked:
                    queue.append(child_id)

    # Traverse downward from only the currently marked nodes.
    collect_reachable(marked_node.id)

    logger.info(f"[Prune] Reachable from marked node: {len(reachable_from_marked)}")

    # Remove those nodes that are reachable from the current marked node from the exclusion set.
    final_excluded = excluded_set - reachable_from_marked

    logger.info(f"[Prune] Final excluded after removing reachable: {len(final_excluded)}")

    # ========== Application troubleshooting ==========
    excluded_nodes = []
    excluded_paths = set()

    for node_id in final_excluded:
        node = node_map.get(node_id)
        if node and node.reality_status != "excluded":
            node.reality_status = "excluded"
            excluded_nodes.append(node_id)
            logger.info(f"[Prune] Excluding: {node.label}")
            if node.path_id:
                excluded_paths.add(node.path_id)

            # If it's the final node, synchronize update EndState.
            if node.node_type == "end_state" and node.end_state_id:
                end_state = db.query(models.EndState).filter(
                    models.EndState.id == node.end_state_id
                ).first()
                if end_state:
                    end_state.is_excluded = True
                    end_state.probability = 0
                    logger.info(f"[Prune] EndState {end_state.label} marked as excluded")

    logger.info(f"[Prune] Total excluded: {len(excluded_nodes)} nodes")
    return (excluded_nodes, list(excluded_paths))


@router.post("/projects/{project_id}/regenerate-from-reality", response_model=RegenerateResponse)
async def regenerate_from_reality(
    project_id: str,
    request: RegenerateRequest = RegenerateRequest(),
    db: Session = Depends(get_db),
):
    """
    Based on real-time labeling update prediction (four options)

    Refer to the FUTURE_VISION.md "Core Operation Reference" chapter.

    Conditions for prerequisite:
    - The project must already have simulation data.
    - At least one real marker point (except mode=none)

    Mode description:
    - none: No update needed, return directly
    - probability: only updates the terminal probability, the graph structure remains unchanged.
    - paths: Maintain the final outcome unchanged, regenerate paths from the real nodes (delete pending nodes)
    - full: Comprehensive re-prediction, re-generation of the final outcome and path

    Args:
        project_id: Project ID
        request: Request parameters, including mode

    Returns:
        RegenerateResponse
    """
    mode = request.mode

    # Option 0: Not necessary
    if mode == RegenerateMode.NONE:
        return RegenerateResponse(
            success=True,
            project_id=project_id,
            mode=mode,
            message="Recorded the observed event without regenerating the graph."
        )

    # Verification project
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    # Get real marker points
    checkpoints = db.query(models.RealityCheckpoint).filter(
        models.RealityCheckpoint.project_id == project_id
    ).order_by(models.RealityCheckpoint.marked_at).all()

    if not checkpoints:
        raise AivenirException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.VALIDATION_ERROR,
            message="Mark at least one event as observed before requesting an update.",
            details={"project_id": project_id}
        )

    # Prepare real marker data
    # Traverse the graph to find the nodes with the shallowest and deepest topology happened (not sorted by step_number).
    first_happened_node_id, latest_happened_node_id = _find_topologically_deepest_happened_node(db, project_id)

    # Construct real marker data (still traverse in chronological order to preserve checkpoint information)
    reality_checkpoints_data = []
    for cp in checkpoints:
        node = db.query(models.Node).filter(models.Node.id == cp.node_id).first()
        reality_checkpoints_data.append({
            "node": {
                "id": node.id if node else "",
                "label": node.label if node else "Unknown",
                "description": node.description if node else "",
            },
            "marked_at": cp.marked_at.isoformat() if cp.marked_at else "",
            "actual_outcome": node.actual_outcome if node else "",
            "user_notes": cp.user_notes or "",
            "new_facts": json.loads(cp.new_facts) if cp.new_facts else [],
        })

    # Get the existing endpoint
    end_states_data = []
    for es in project.end_states:
        end_states_data.append({
            "id": es.id,
            "label": es.label,
            "description": es.description,
            "probability": es.probability,
            "desirability": es.desirability,
            "time_to_reach": es.time_to_reach,
            "key_indicators": json.loads(es.key_indicators) if es.key_indicators else [],
        })

    # Get information about all nodes (for reference as LLM)
    all_nodes = db.query(models.Node).filter(
        models.Node.project_id == project_id
    ).all()

    # Classification node
    happened_nodes = [n for n in all_nodes if n.reality_status == "happened"]
    excluded_nodes = [n for n in all_nodes if n.reality_status == "excluded"]
    pending_nodes = [n for n in all_nodes if n.reality_status == "pending"]

    excluded_node_ids = [n.id for n in excluded_nodes]

    # Identify the end state that has been excluded (the end state where all paths have been excluded)
    excluded_end_state_ids = []
    for es in project.end_states:
        active_nodes = db.query(models.Node).filter(
            models.Node.project_id == project_id,
            models.Node.end_state_id == es.id,
            models.Node.reality_status != "excluded"
        ).count()
        if active_nodes == 0:
            excluded_end_state_ids.append(es.id)

    # Prepare stakeholders
    stakeholders = [
        {
            "name": s.name,
            "leverage": s.leverage,
            "resistance": s.resistance,
            "relationship": s.relationship,
            "hidden_agenda": s.hidden_agenda,
        }
        for s in project.stakeholders
    ]

    # Preparing old pending node data (as a reference for LLM)
    pending_nodes_data = [
        {
            "id": n.id,
            "label": n.label,
            "description": n.description,
            "step_number": n.step_number,
            "end_state_id": n.end_state_id,
        }
        for n in pending_nodes
    ]

    deleted_nodes_count = 0
    new_nodes_count = 0
    new_version_id = None

    # ========================================================================
    # Option 1: Update probability only
    # ========================================================================
    if mode == RegenerateMode.PROBABILITY_ONLY:
        try:
            result = await regenerate_simulation_from_reality(
                project_id=project_id,
                context=project.context,
                stakeholders=stakeholders,
                reality_checkpoints=reality_checkpoints_data,
                existing_end_states=end_states_data,
                excluded_node_ids=excluded_node_ids,
                excluded_end_state_ids=excluded_end_state_ids,
                mode="probability_only",  # New parameters
            )
        except Exception as e:
            logger.error(f"Probability update failed: {e}", exc_info=True)
            raise PathGenerationFailedException(str(e))

        if not result.success:
            return RegenerateResponse(
                success=False,
                project_id=project_id,
                mode=mode,
                errors=result.errors,
                message="Could not update probabilities."
            )

        # Update the final probability in the database.
        for es_data in result.end_states:
            es = db.query(models.EndState).filter(
                models.EndState.id == es_data["id"],
                models.EndState.project_id == project_id
            ).first()
            if es:
                es.probability = es_data["probability"]

            # Update the corresponding probability of the terminal node at the same time.
            end_state_node = db.query(models.Node).filter(
                models.Node.project_id == project_id,
                models.Node.node_type == "end_state",
                models.Node.end_state_id == es_data["id"]
            ).first()
            if end_state_node:
                end_state_node.probability = es_data["probability"]

        # Processing the eliminated end state (probability is 0 or in excluded_end_state_ids)
        # Set their probabilities to 0 and mark the relevant nodes as excluded.
        for excluded_es_id in excluded_end_state_ids:
            # Updating EndState with a probability of 0.
            excluded_es = db.query(models.EndState).filter(
                models.EndState.id == excluded_es_id,
                models.EndState.project_id == project_id
            ).first()
            if excluded_es:
                excluded_es.probability = 0

            # Mark the endpoint node as excluded.
            excluded_es_node = db.query(models.Node).filter(
                models.Node.project_id == project_id,
                models.Node.node_type == "end_state",
                models.Node.end_state_id == excluded_es_id
            ).first()
            if excluded_es_node:
                excluded_es_node.probability = 0
                excluded_es_node.reality_status = "excluded"

        # Create version snapshot
        new_version_id = _create_regenerate_version(
            db, project, mode,
            deleted_count=0,
            new_count=0,
            updated_end_states=len(result.end_states)
        )

        # Record LLM call log
        _log_llm_calls(db, project_id, result.llm_calls)

        db.commit()

        return RegenerateResponse(
            success=True,
            project_id=project_id,
            mode=mode,
            new_version_id=new_version_id,
            updated_end_states_count=len(result.end_states),
            total_tokens=result.total_tokens,
            total_cost_usd=result.total_cost_usd,
            message="End-state probabilities updated."
        )

    # ========================================================================
    # Option 2: Replan the path (the outcome remains the same)
    # ========================================================================
    elif mode == RegenerateMode.REGEN_PATHS:
        # Delete all pending and excluded nodes and their edges.
        # Reserved: happened nodes, initial nodes (starting point)
        # Note: Nodes of the end_state type should also be deleted, because the new path will create a new endpoint node.
        #       (The data in the EndState table are retained for probability tracking)
        nodes_to_delete = [
            n for n in (pending_nodes + excluded_nodes)
            if n.node_type != 'initial'  # Only retain the initial node.
        ]
        deleted_nodes_count = len(nodes_to_delete)
        logger.info(f"regen_paths: Will delete {deleted_nodes_count} nodes (including old end_state nodes)")

        # Find the starting node (used for subsequent connections); if it does not exist, create it.
        initial_node = db.query(models.Node).filter(
            models.Node.project_id == project_id,
            models.Node.node_type == "initial"
        ).first()

        if not initial_node:
            # Create starting node
            import uuid
            initial_node = models.Node(
                id=str(uuid.uuid4()),
                project_id=project_id,
                label="Current status",
                description="Starting point",
                node_type="initial",
                probability=1.0,
                reality_status="pending",
            )
            db.add(initial_node)
            logger.info(f"Created initial node: {initial_node.id}")

        initial_node_id = initial_node.id

        for node in nodes_to_delete:
            # Delete related edges
            db.query(models.Edge).filter(
                (models.Edge.source_id == node.id) | (models.Edge.target_id == node.id)
            ).delete(synchronize_session=False)
            # Delete node
            db.delete(node)

        # Delete the edges from the start node to the old path (but keep the start node itself)
        if initial_node_id:
            db.query(models.Edge).filter(
                models.Edge.source_id == initial_node_id
            ).delete(synchronize_session=False)

        # Filters out the final outcomes that have been excluded, only generating paths for effective final outcomes.
        active_end_states_data = [
            es for es in end_states_data
            if es["id"] not in excluded_end_state_ids
        ]
        logger.info(f"regen_paths: {len(end_states_data)} total end states, {len(active_end_states_data)} active (excluding {len(excluded_end_state_ids)} excluded)")

        try:
            result = await regenerate_simulation_from_reality(
                project_id=project_id,
                context=project.context,
                stakeholders=stakeholders,
                reality_checkpoints=reality_checkpoints_data,
                existing_end_states=active_end_states_data,  # Only transmits valid endings
                excluded_node_ids=excluded_node_ids,
                excluded_end_state_ids=excluded_end_state_ids,
                mode="regen_paths",
                pending_nodes_reference=pending_nodes_data,
                latest_happened_node_id=latest_happened_node_id,
                initial_node_id=initial_node_id,
                first_happened_node_id=first_happened_node_id,  # Target connected from the start point
            )
        except Exception as e:
            logger.error(f"Path regeneration failed: {e}", exc_info=True)
            db.rollback()
            raise PathGenerationFailedException(str(e))

        if not result.success:
            db.rollback()
            return RegenerateResponse(
                success=False,
                project_id=project_id,
                mode=mode,
                errors=result.errors,
                message="Could not regenerate the paths."
            )

        # Update final probability (reuse the logic of probability_only)
        for es_data in result.end_states:
            es = db.query(models.EndState).filter(
                models.EndState.id == es_data["id"],
                models.EndState.project_id == project_id
            ).first()
            if es:
                es.probability = es_data["probability"]

            # Update the corresponding probability of the terminal node at the same time.
            end_state_node = db.query(models.Node).filter(
                models.Node.project_id == project_id,
                models.Node.node_type == "end_state",
                models.Node.end_state_id == es_data["id"]
            ).first()
            if end_state_node:
                end_state_node.probability = es_data["probability"]

        # Processing the eliminated end state
        for excluded_es_id in excluded_end_state_ids:
            # Updated EndState: Probability is 0, marked as excluded.
            excluded_es = db.query(models.EndState).filter(
                models.EndState.id == excluded_es_id,
                models.EndState.project_id == project_id
            ).first()
            if excluded_es:
                excluded_es.probability = 0
                excluded_es.is_excluded = True
                logger.info(f"regen_paths: EndState {excluded_es.label} marked as excluded")

            # Mark the endpoint node as excluded (if it exists)
            excluded_es_node = db.query(models.Node).filter(
                models.Node.project_id == project_id,
                models.Node.node_type == "end_state",
                models.Node.end_state_id == excluded_es_id
            ).first()
            if excluded_es_node:
                excluded_es_node.probability = 0
                excluded_es_node.reality_status = "excluded"

        # Save the newly generated nodes and edges
        new_nodes_count = _save_new_paths(db, project_id, result.paths, result.nodes, result.edges)

        # Refresh the database to ensure that the new nodes and edges have been written, and then create a version snapshot.
        db.flush()

        # Create version snapshot
        new_version_id = _create_regenerate_version(
            db, project, mode,
            deleted_count=deleted_nodes_count,
            new_count=new_nodes_count,
            updated_end_states=len(result.end_states)
        )

        # Record LLM call log
        _log_llm_calls(db, project_id, result.llm_calls)

        db.commit()

        return RegenerateResponse(
            success=True,
            project_id=project_id,
            mode=mode,
            new_version_id=new_version_id,
            updated_end_states_count=len(result.end_states),
            new_paths_count=len(result.paths),
            new_nodes_count=new_nodes_count,
            deleted_nodes_count=deleted_nodes_count,
            total_tokens=result.total_tokens,
            total_cost_usd=result.total_cost_usd,
            message=f"Path has been regenerated: deleted the old node {deleted_nodes_count} and created the new node {new_nodes_count}."
        )

    # ========================================================================
    # Option 3: Comprehensive re-prediction
    # ========================================================================
    elif mode == RegenerateMode.FULL_REGEN:
        # Delete all pending nodes and their edges (excluding the initial node)
        nodes_to_delete = [n for n in pending_nodes if n.node_type != 'initial']
        deleted_nodes_count = len(nodes_to_delete)
        for node in nodes_to_delete:
            db.query(models.Edge).filter(
                (models.Edge.source_id == node.id) | (models.Edge.target_id == node.id)
            ).delete(synchronize_session=False)
            db.delete(node)

        # Delete all excluded nodes and their edges (excluding the initial node)
        excluded_to_delete = [n for n in excluded_nodes if n.node_type != 'initial']
        deleted_nodes_count += len(excluded_to_delete)
        for node in excluded_to_delete:
            db.query(models.Edge).filter(
                (models.Edge.source_id == node.id) | (models.Edge.target_id == node.id)
            ).delete(synchronize_session=False)
            db.delete(node)

        # Record the previous final result (for reference)
        old_end_states_data = end_states_data.copy()

        # Delete the old ending
        deleted_end_states_count = len(project.end_states)
        for es in project.end_states:
            # Delete the end_state node corresponding to the end point.
            db.query(models.Node).filter(
                models.Node.project_id == project_id,
                models.Node.node_type == "end_state",
                models.Node.end_state_id == es.id
            ).delete(synchronize_session=False)
            db.delete(es)

        # Find or create a starting node (for subsequent connections)
        initial_node = db.query(models.Node).filter(
            models.Node.project_id == project_id,
            models.Node.node_type == "initial"
        ).first()

        if not initial_node:
            # Create starting node
            initial_node = models.Node(
                id=str(uuid.uuid4()),
                project_id=project_id,
                label="Current status",
                description="Starting point",
                node_type="initial",
                probability=1.0,
                reality_status="pending",
            )
            db.add(initial_node)
            logger.info(f"full_regen: Created initial node: {initial_node.id}")

        initial_node_id = initial_node.id

        # Delete the edges from the start node to the old path (but keep the start node itself)
        db.query(models.Edge).filter(
            models.Edge.source_id == initial_node_id
        ).delete(synchronize_session=False)

        # Must flush to ensure that the deletion operation takes effect immediately; otherwise, the new generated endpoint may use the same ID, causing a constraint conflict between UNIQUE.
        db.flush()

        try:
            result = await regenerate_simulation_from_reality(
                project_id=project_id,
                context=project.context,
                stakeholders=stakeholders,
                reality_checkpoints=reality_checkpoints_data,
                existing_end_states=[],  # Empty, needs to be regenerated.
                excluded_node_ids=excluded_node_ids,
                excluded_end_state_ids=[],
                mode="full_regen",  # New parameters
                old_end_states_reference=old_end_states_data,  # For reference
                pending_nodes_reference=pending_nodes_data,  # For reference
                latest_happened_node_id=latest_happened_node_id,
                initial_node_id=initial_node_id,  # Starting node ID
                first_happened_node_id=first_happened_node_id,  # First happened node
            )
        except Exception as e:
            logger.error(f"Full regeneration failed: {e}", exc_info=True)
            db.rollback()
            raise PathGenerationFailedException(str(e))

        if not result.success:
            db.rollback()
            return RegenerateResponse(
                success=False,
                project_id=project_id,
                mode=mode,
                errors=result.errors,
                message="Could not rerun forecasting."
            )

        # Save new ending
        for es_data in result.end_states:
            new_end_state = models.EndState(
                id=es_data.get("id") or str(uuid.uuid4()),
                project_id=project_id,
                label=es_data["label"],
                description=es_data.get("description", ""),
                probability=es_data.get("probability", 0),
                desirability=es_data.get("desirability", 0),
                time_to_reach=es_data.get("time_to_reach", ""),
                key_indicators=json.dumps(es_data.get("key_indicators", [])),
            )
            db.add(new_end_state)

        # Save the newly generated nodes and edges
        new_nodes_count = _save_new_paths(db, project_id, result.paths, result.nodes, result.edges)

        # It is necessary to flush to ensure that all new data (final state, nodes, edges) are written to the database before creating a version snapshot.
        # Otherwise, queries in _create_regenerate_version will not find the newly added data.
        db.flush()

        # Create version snapshot
        new_version_id = _create_regenerate_version(
            db, project, mode,
            deleted_count=deleted_nodes_count + deleted_end_states_count,
            new_count=new_nodes_count + len(result.end_states),
            updated_end_states=len(result.end_states)
        )

        # Record LLM call log
        _log_llm_calls(db, project_id, result.llm_calls)

        db.commit()

        return RegenerateResponse(
            success=True,
            project_id=project_id,
            mode=mode,
            new_version_id=new_version_id,
            updated_end_states_count=len(result.end_states),
            new_paths_count=len(result.paths),
            new_nodes_count=new_nodes_count,
            deleted_nodes_count=deleted_nodes_count,
            total_tokens=result.total_tokens,
            total_cost_usd=result.total_cost_usd,
            message=f"has been fully re-predicted: generated 9 new final states and 9 new nodes for {len(result.end_states)} and {new_nodes_count}."
        )

    else:
        raise AivenirException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.VALIDATION_ERROR,
            message=f"Unknown update mode: {mode}",
            details={"valid_modes": ["none", "probability", "paths", "full"]}
        )


def _log_llm_calls(db: Session, project_id: str, llm_calls: List[Dict[str, Any]]):
    """Record LLM call log"""
    for call in llm_calls:
        crud.log_llm_call(
            db,
            project_id=project_id,
            prompt_type=call.get("node", "regenerate_from_reality"),
            model_name=call.get("model", "unknown"),
            input_tokens=call.get("input_tokens", 0),
            output_tokens=call.get("output_tokens", 0),
            latency_ms=call.get("latency_ms", 0),
            success=call.get("success", True),
        )


def _save_new_paths(
    db: Session,
    project_id: str,
    paths: List[Dict[str, Any]],
    nodes: List[Dict[str, Any]],
    edges: List[Dict[str, Any]]
) -> int:
    """
    Save the newly generated path (nodes and edges) to the database.

    Important: If the new node generated by LLM has the same label as the existing happened node label,
    will then skip creating this node and redirect the edges of the node to existing nodes.

    Returns:
        Number of newly created nodes
    """
    logger.info(f"_save_new_paths: Received {len(paths)} paths, {len(nodes)} nodes, {len(edges)} edges")
    if nodes:
        logger.info(f"_save_new_paths: First few node IDs: {[n.get('id') for n in nodes[:3]]}")
    new_nodes_count = 0

    # Get the label -> id mapping for all nodes that have occurred -> id mapping
    # Used to detect whether LLM has generated a new node with the same name as existing nodes.
    happened_nodes = db.query(models.Node).filter(
        models.Node.project_id == project_id,
        models.Node.reality_status == "happened"
    ).all()
    happened_label_to_id = {n.label: n.id for n in happened_nodes}
    logger.info(f"_save_new_paths: Found {len(happened_label_to_id)} happened nodes: {list(happened_label_to_id.keys())}")

    # Mapping from new node ID to existing node ID (used for redirecting edges)
    id_remap = {}

    # Save node
    for node_data in nodes:
        node_id = node_data.get("id")
        node_label = node_data.get("label", "")

        # Check if it is the same name as the existing node.
        if node_label in happened_label_to_id:
            existing_id = happened_label_to_id[node_label]
            logger.info(f"_save_new_paths: Node '{node_label}' matches happened node, remapping {node_id} -> {existing_id}")
            id_remap[node_id] = existing_id
            continue  # Skip creation, use existing nodes

        # Check if the check node exists (press ID)
        existing = db.query(models.Node).filter(
            models.Node.id == node_id
        ).first()
        if existing:
            logger.debug(f"_save_new_paths: Node {node_id} already exists, skipping")
            continue

        new_node = models.Node(
            id=node_data.get("id") or str(uuid.uuid4()),
            project_id=project_id,
            label=node_label,
            description=node_data.get("description", ""),
            node_type=node_data.get("node_type", "step"),
            step_number=node_data.get("step_number"),
            probability=node_data.get("probability"),
            end_state_id=node_data.get("end_state_id"),
            path_id=node_data.get("path_id"),
            reality_status="pending",
            extra_data=node_data.get("extra_data"),
        )
        db.add(new_node)
        new_nodes_count += 1

    # Save edge (apply ID to re-map)
    for edge_data in edges:
        source_id = edge_data.get("source")
        target_id = edge_data.get("target")

        # Application re-mapping
        actual_source = id_remap.get(source_id, source_id)
        actual_target = id_remap.get(target_id, target_id)

        # Check if the edge exists
        existing = db.query(models.Edge).filter(
            models.Edge.source_id == actual_source,
            models.Edge.target_id == actual_target
        ).first()
        if not existing:
            new_edge = models.Edge(
                id=edge_data.get("id") or str(uuid.uuid4()),
                project_id=project_id,
                source_id=actual_source,
                target_id=actual_target,
                probability=edge_data.get("probability", 1.0),
                is_cycle_edge=edge_data.get("is_cycle_edge", False),
            )
            db.add(new_edge)

    if id_remap:
        logger.info(f"_save_new_paths: Remapped {len(id_remap)} node references to existing happened nodes")

    return new_nodes_count


def _create_regenerate_version(
    db: Session,
    project: models.Project,
    mode: str,
    deleted_count: int,
    new_count: int,
    updated_end_states: int,
) -> str:
    """
    Create a snapshot of the updated version prediction.

    Returns:
        New version of ID
    """
    # Get the current version as the parent version
    parent_version_id = project.current_version_id

    # Get version tree information
    if parent_version_id:
        parent_version = db.query(models.GraphVersion).filter(
            models.GraphVersion.id == parent_version_id
        ).first()
        tree_id = parent_version.tree_id if parent_version else str(uuid.uuid4())
        tree_number = parent_version.tree_number if parent_version else 1
        # Get the maximum version number under the same tree
        max_version = db.query(models.GraphVersion).filter(
            models.GraphVersion.tree_id == tree_id
        ).count()
        version_number = max_version + 1
    else:
        tree_id = str(uuid.uuid4())
        tree_number = 1
        version_number = 1

    # Collect snapshot data of the current picture
    nodes = db.query(models.Node).filter(models.Node.project_id == project.id).all()
    edges = db.query(models.Edge).filter(models.Edge.project_id == project.id).all()
    end_states = db.query(models.EndState).filter(models.EndState.project_id == project.id).all()

    snapshot_data = {
        "context": project.context,
        "stakeholders": [
            {
                "id": s.id,
                "name": s.name,
                "leverage": s.leverage,
                "resistance": s.resistance,
                "relationship": s.relationship,
                "hidden_agenda": s.hidden_agenda,
            }
            for s in project.stakeholders
        ],
        # Filter out the final results that have been excluded (directly use EndState.is_excluded)
        "end_states": [
            {
                "id": es.id,
                "label": es.label,
                "description": es.description,
                "probability": es.probability,
                "desirability": es.desirability,
                "time_to_reach": es.time_to_reach,
                "key_indicators": json.loads(es.key_indicators) if es.key_indicators else [],
            }
            for es in end_states
            if not es.is_excluded
        ],
        "nodes": [
            {
                "id": n.id,
                "label": n.label,
                "description": n.description,
                "node_type": n.node_type,
                "step_number": n.step_number,
                "probability": n.probability,
                "end_state_id": n.end_state_id,
                "path_id": n.path_id,
                "reality_status": n.reality_status,
                "position_x": n.position_x,
                "position_y": n.position_y,
                "extra_data": n.extra_data,  # Save metadata (including is_key_decision, etc.)
            }
            for n in nodes
        ],
        "edges": [
            {
                "id": e.id,
                "source": e.source_id,
                "target": e.target_id,
                "probability": e.probability,
                "is_cycle_edge": e.is_cycle_edge,
            }
            for e in edges
        ],
    }

    # Mode Name Mapping
    mode_labels = {
        "probability": "Probability update",
        "paths": "Path re-planning",
        "full": "Comprehensive re-prediction",
    }

    # Create version records
    new_version = models.GraphVersion(
        id=str(uuid.uuid4()),
        project_id=project.id,
        tree_id=tree_id,
        tree_number=tree_number,
        version_number=version_number,
        label=f"v{version_number} ({mode_labels.get(mode, mode)})",
        source="regenerate",
        snapshot_data=json.dumps(snapshot_data),
        parent_version_id=parent_version_id,
        version_metadata=json.dumps({
            "source": "regenerate_from_reality",
            "mode": mode,
            "deleted_nodes": deleted_count,
            "new_nodes": new_count,
            "updated_end_states": updated_end_states,
        }),
    )
    db.add(new_version)

    # Update the current version of the project
    project.current_version_id = new_version.id

    return new_version.id


# ============================================================================
# Node location update API
# ============================================================================


class NodePositionUpdate(BaseModel):
    """Update of single node position"""
    node_id: str
    x: float
    y: float


class UpdateNodePositionsRequest(BaseModel):
    """Batch update node location request"""
    positions: List[NodePositionUpdate]


class UpdateNodePositionsResponse(BaseModel):
    """Update node location response"""
    success: bool
    updated_count: int
    message: str


@router.patch("/projects/{project_id}/nodes/positions", response_model=UpdateNodePositionsResponse)
async def update_node_positions(
    project_id: str,
    request: UpdateNodePositionsRequest,
    db: Session = Depends(get_db),
):
    """
    Batch update node location

    Used to save the layout positions of nodes manually dragged and adjusted by users on the front end.

    Args:
        project_id: Project ID
        request: Includes a list of node location updates

    Returns:
        Update results
    """
    # The verification project exists
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    updated_count = 0
    for pos in request.positions:
        node = db.query(models.Node).filter(
            models.Node.id == pos.node_id,
            models.Node.project_id == project_id
        ).first()

        if node:
            node.position_x = pos.x
            node.position_y = pos.y
            updated_count += 1

    db.commit()

    return UpdateNodePositionsResponse(
        success=True,
        updated_count=updated_count,
        message=f"Updated positions for {updated_count} nodes."
    )


@router.post("/projects/{project_id}/nodes/positions/reset", response_model=UpdateNodePositionsResponse)
async def reset_node_positions(
    project_id: str,
    db: Session = Depends(get_db),
):
    """
    Reset the position of all nodes (clear the persistence position, let the frontend recalculate using dagre)
    """
    # The verification project exists
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    # Set the position of all nodes to None.
    updated_count = db.query(models.Node).filter(
        models.Node.project_id == project_id
    ).update({
        models.Node.position_x: None,
        models.Node.position_y: None
    })

    db.commit()

    return UpdateNodePositionsResponse(
        success=True,
        updated_count=updated_count,
        message=f"Reset positions for {updated_count} nodes."
    )
