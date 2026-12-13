"""
Linear reasoning API routing
Provides functions such as step-by-step simulation and endpoint detection.
"""

import json
import logging
import uuid
from typing import List, Dict, Any
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db import crud, models as db_models
from app.models.linear_reasoning import (
    LinearConfigBase,
    LinearConfigCreate,
    LinearConfigUpdate,
    LinearConfigResponse,
    LinearStartRequest,
    LinearAdvanceRequest,
    LinearAddBranchRequest,
    LinearAddBranchResponse,
    LinearFrontierResponse,
    LinearStepResultResponse,
    LinearGraphResponse,
    LinearStatusResponse,
    LinearNode,
    LinearEdge,
    LinearSource,
)
from app.config_llm import LinearReasoningDefaults
from app.services.linear_parameters import MAX_KG_CANDIDATES
from app.services.linear_reasoning_service import get_linear_reasoning_service
from app.exceptions import (
    ProjectNotFoundException,
    AivenirException,
    ErrorCode,
)

logger = logging.getLogger(__name__)

router = APIRouter()


# ============================================================================
# Helper Functions
# ============================================================================

def _get_project_or_404(db: Session, project_id: str) -> db_models.Project:
    """Get project or return 404."""
    project = db.query(db_models.Project).filter(
        db_models.Project.id == project_id
    ).first()
    if not project:
        raise ProjectNotFoundException(project_id)
    return project


def _get_or_create_linear_config(
    db: Session,
    project_id: str,
    config: LinearConfigCreate = None,
    is_public_info_mode: bool = False,
    topic: str = None,
    auto_commit: bool = True,
) -> db_models.LinearSimulationConfig:
    """Get or create linear reasoning configuration

    Args:
        auto_commit: Whether to auto-commit. Set to False to let the caller control the transaction.
    """
    existing = db.query(db_models.LinearSimulationConfig).filter(
        db_models.LinearSimulationConfig.project_id == project_id
    ).first()

    if existing:
        return existing

    # Create new configurations (no end concept)
    cfg = config or LinearConfigCreate()
    project = db.get(db_models.Project, project_id)
    if project and project.linear_input and cfg.max_branches_per_step > MAX_KG_CANDIDATES:
        raise HTTPException(422, "KG-backed linear reasoning supports at most three candidates per round.")
    new_config = db_models.LinearSimulationConfig(
        project_id=project_id,
        max_total_steps=cfg.max_total_steps,
        search_budget=cfg.search_budget,
        max_branches_per_step=cfg.max_branches_per_step,
        merge_frequency=cfg.merge_frequency,
        current_step=0,
        current_frontier="[]",
        # Public information mode
        is_public_info_mode=is_public_info_mode or cfg.is_public_info_mode,
        topic=topic or cfg.topic,
    )
    db.add(new_config)
    if auto_commit:
        db.commit()
        db.refresh(new_config)
    return new_config


def _node_to_response(node: db_models.Node) -> LinearNode:
    """Convert database nodes to response models"""
    extra_data = None
    if node.extra_data:
        try:
            extra_data = json.loads(node.extra_data)
        except (json.JSONDecodeError, TypeError):
            pass

    return LinearNode(
        id=node.id,
        label=node.label,
        description=node.description,
        node_type=node.node_type,
        probability=node.probability or 0,
        reasoning_step=node.reasoning_step or 0,
        is_frontier=node.is_frontier or False,
        reality_status=node.reality_status or "pending",
        actual_outcome=node.actual_outcome,
        extra_data=extra_data,
    )


def _edge_to_response(edge: db_models.Edge) -> LinearEdge:
    """Convert database to response model"""
    return LinearEdge(
        id=edge.id,
        source_id=edge.source_id,
        target_id=edge.target_id,
        probability=edge.probability,
    )


def _node_to_dict(node: db_models.Node) -> Dict[str, Any]:
    """Convert database nodes to dictionary (for backward compatibility)"""
    extra_data = None
    if node.extra_data:
        try:
            extra_data = json.loads(node.extra_data)
        except (json.JSONDecodeError, TypeError):
            pass

    # Convert sources (if there are related Source records)
    sources_data = None
    if hasattr(node, 'sources') and node.sources:
        sources_data = [
            {
                "id": s.id,
                "source_type": s.source_type,
                "provider": s.provider,
                "url": s.url,
                "title": s.title,
                "source_name": s.source_name,
                "published_at": s.published_at.isoformat() if s.published_at else None,
                "snippet": s.snippet,
                "relevance_score": s.relevance_score or 0.0,
            }
            for s in node.sources
        ]

    return {
        "id": node.id,
        "label": node.label,
        "description": node.description,
        "node_type": node.node_type,
        "probability": node.probability or 0,
        "reasoning_step": node.reasoning_step or 0,
        "is_frontier": node.is_frontier or False,
        "reality_status": node.reality_status or "pending",
        "actual_outcome": node.actual_outcome,
        "extra_data": extra_data,
        "sources": sources_data,
    }


def _edge_to_dict(edge: db_models.Edge) -> Dict[str, Any]:
    """Convert database to dictionary (for backward compatibility)"""
    return {
        "id": edge.id,
        "source_id": edge.source_id,
        "target_id": edge.target_id,
        "probability": edge.probability,
    }


def _dict_to_linear_node(data: Dict[str, Any]) -> LinearNode:
    """Convert dictionary to LinearNode response model"""
    # Processing extra_data, could be a string or dictionary.
    extra_data = data.get("extra_data")
    if isinstance(extra_data, str):
        try:
            extra_data = json.loads(extra_data)
        except (json.JSONDecodeError, TypeError):
            extra_data = None

    # Process sources
    sources_data = data.get("sources")
    sources = None
    if sources_data:
        sources = [
            LinearSource(
                id=s.get("id", ""),
                source_type=s.get("source_type", "search_engine"),
                provider=s.get("provider", "tavily"),
                url=s.get("url", ""),
                title=s.get("title", ""),
                source_name=s.get("source_name"),
                published_at=s.get("published_at"),
                snippet=s.get("snippet"),
                relevance_score=s.get("relevance_score", 0.0),
            )
            for s in sources_data
        ]

    return LinearNode(
        id=data.get("id", ""),
        label=data.get("label", ""),
        description=data.get("description"),
        node_type=data.get("node_type", "step"),
        probability=data.get("probability", 0.0),
        reasoning_step=data.get("reasoning_step"),  # Can be None
        is_frontier=data.get("is_frontier", False),
        reality_status=data.get("reality_status", "pending"),
        predicted_time=data.get("predicted_time"),  # Use the timeline
        actual_time=data.get("actual_time"),        # Use the timeline
        actual_outcome=data.get("actual_outcome"),
        extra_data=extra_data,
        sources=sources,
    )


def _dict_to_linear_edge(data: Dict[str, Any]) -> LinearEdge:
    """Convert dictionary to LinearEdge response model"""
    # Compatible with two key name formats (source/source_id, target/target_id)
    source_id = data.get("source_id") or data.get("source")
    target_id = data.get("target_id") or data.get("target")
    return LinearEdge(
        id=data.get("id", ""),
        source_id=source_id,
        target_id=target_id,
        probability=data.get("probability"),
    )


# ============================================================================
# API Endpoints
# ============================================================================

@router.post(
    "/projects/{project_id}/linear/start",
    response_model=LinearGraphResponse,
    summary="Start linear reasoning",
    description="Initialize the linear reasoning mode, create the starting node"
)
async def start_linear_reasoning(
    project_id: str,
    request: LinearStartRequest = None,
    db: Session = Depends(get_db),
):
    """Start linear reasoning

    Important: Complete all operations using a single transaction to avoid session state issues caused by intermediate commits.
    """
    logger.info(f"Starting linear reasoning for project {project_id}")

    # Get the project
    project = _get_project_or_404(db, project_id)

    # Update project reasoning mode
    project.reasoning_mode = "linear"

    # Get or create configuration (does not automatically commit, transaction is uniformly controlled by this function)
    config = _get_or_create_linear_config(
        db, project_id,
        request.config if request else None,
        auto_commit=False,  # Important: Do not automatically commit
    )

    if project.linear_input:
        from app.services.linear_kg_contract import prepare_brief
        try:
            brief = prepare_brief(project.linear_input.get('brief'))
            from datetime import date
            days = (date.fromisoformat(brief['horizon']) - date.fromisoformat(brief['as_of'])).days
            from app.services.linear_time import interval_days
            interval = interval_days(brief['step_scale'])
            config.max_total_steps = min(config.max_total_steps, (days + interval - 1) // interval)
            config.merge_frequency = 0  # event coexistence cannot use legacy node merging
        except (ValueError, TypeError) as exc:
            raise AivenirException(status_code=400, error_code=ErrorCode.VALIDATION_ERROR,
                message='KG reasoning requires a daily or weekly interval and a supported end date or explicit duration.', details={"reason": str(exc)})

    # Call service initialization
    service = get_linear_reasoning_service()
    result = await service.initialize(
        project_id=project_id,
        context=project.context,
        **({"initialization": project.linear_input} if project.linear_input else {}),
        config={
            "max_branches_per_step": config.max_branches_per_step,
        },
    )

    logger.info(f"Service initialize result: success={result.success}, "
                f"nodes_count={len(result.nodes)}, frontier={result.current_frontier}")

    if not result.success:
        raise AivenirException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code=ErrorCode.END_STATE_GENERATION_FAILED,
            message="Failed to initialize linear reasoning",
            details={"errors": result.errors},
        )

    # Create a new version tree
    tree_id = str(uuid.uuid4())
    tree_number = crud.get_next_tree_number(db, project_id)

    # The initial node is the already occurring reality; at startup, the first layer of candidates are immediately generated as a frontier based on it.
    # The subsequent generation can only be triggered by confirming reality, to avoid UI entering the waiting state without any marked candidates.
    first_step = await service.advance_one_step(
        project_id=project_id,
        context=project.context,
        **({"initialization": project.linear_input} if project.linear_input else {}),
        nodes=result.nodes,
        edges=result.edges,
        current_frontier=result.current_frontier,
        current_step=0,
        config={
            "max_branches_per_step": config.max_branches_per_step,
            "merge_frequency": config.merge_frequency,
        },
        reality_checkpoints=[],
    )

    if not first_step.success or not first_step.new_nodes:
        raise AivenirException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code=ErrorCode.END_STATE_GENERATION_FAILED,
            message="Failed to generate the first linear step",
            details={"errors": first_step.errors},
        )

    # advance_one_step will set the old frontier as non-frontier; here explicit processing is done to
    # When ensuring that the service achieves changes, the snapshot will still maintain the same invariant.
    for node in result.nodes:
        if node.get("id") in result.current_frontier:
            node["is_frontier"] = False
    result.nodes.extend(first_step.new_nodes)
    result.edges.extend(first_step.new_edges)
    current_frontier = first_step.new_frontier
    current_step = first_step.step_number
    llm_calls = [*result.llm_calls, *first_step.llm_calls]

    # Create version metadata
    version_meta = {
        "reasoning_mode": "linear",
        "max_branches_per_step": config.max_branches_per_step,
        "merge_frequency": config.merge_frequency,
        "step_number": current_step,
        "new_nodes_count": len(first_step.new_nodes),
    }

    # Create version snapshot data (including initial nodes)
    snapshot_data = {
        "nodes": result.nodes,
        "edges": result.edges,
        "end_states": [],
        "context": project.context,
        "reasoning_mode": "linear",
        "frontier_node_ids": current_frontier,
    }

    if project.linear_input:
        snapshot_data['knowledge_graph'] = project.linear_input['knowledge_graph']
        from app.models.linear_initialization import normalize_uncertainties
        snapshot_data['uncertainties'] = normalize_uncertainties(project.linear_input['uncertainties'])

    # Create version records (no automatic commit, transactions are uniformly controlled by this function)
    logger.info(f"Creating new linear version for project {project_id}, tree_number={tree_number}")
    version = crud.create_graph_version_no_commit(
        db=db,
        project_id=project_id,
        tree_id=tree_id,
        tree_number=tree_number,
        version_number=1,
        source="simulation",
        snapshot_data=json.dumps(snapshot_data, ensure_ascii=False),
        label=f"Linear reasoning v1",
        version_metadata=json.dumps(version_meta, ensure_ascii=False),
    )

    # Update the current version of the project
    project.current_version_id = version.id

    # Note: The linear reasoning mode does not write to the Node/Edge table, completely relying on snapshot_data.
    # This can achieve complete version isolation and avoid UNIQUE constraint conflicts.

    # Update frontier in the configuration
    config.current_frontier = json.dumps(current_frontier)
    config.current_step = current_step

    # Record LLM call logs (may be empty at initialization, but keep consistency)
    for call in llm_calls:
        crud.log_llm_call(
            db,
            project_id=project_id,
            prompt_type=call.get("node", "linear_initialize"),
            model_name=call.get("model", "unknown"),
            input_tokens=call.get("input_tokens", 0),
            output_tokens=call.get("output_tokens", 0),
            latency_ms=call.get("latency_ms", 0),
            success=call.get("success", True),
            auto_commit=False,  # Not automatic commit, controlled uniformly by this function.
        )

    # Single commit: All changes are submitted at once here.
    db.commit()

    # Refresh the object to get the latest status (including automatically generated ID, etc.)
    db.refresh(project)
    db.refresh(config)
    db.refresh(version)

    # Data persistence verification
    logger.info(f"Linear reasoning initialized: version_id={version.id}, "
                f"current_version_id={project.current_version_id}, "
                f"config.current_frontier={config.current_frontier}, "
                f"nodes_count={len(result.nodes)}, frontier={current_frontier}")

    # Build response (read from snapshot_data, not from the Node/Edge table)
    return LinearGraphResponse(
        project_id=project_id,
        reasoning_mode="linear",
        current_step=current_step,
        nodes=[_dict_to_linear_node(n) for n in result.nodes],
        edges=[_dict_to_linear_edge(e) for e in result.edges],
        frontier_node_ids=current_frontier,
        knowledge_graph=snapshot_data.get('knowledge_graph'),
        uncertainties=snapshot_data.get('uncertainties', []),
        config=LinearConfigResponse(
            id=config.id,
            project_id=config.project_id,
            max_total_steps=config.max_total_steps,
            search_budget=config.search_budget,
            max_branches_per_step=config.max_branches_per_step,
            merge_frequency=config.merge_frequency,
            is_public_info_mode=bool(config.is_public_info_mode),
            topic=config.topic,
            current_step=current_step,
            created_at=config.created_at,
            updated_at=config.updated_at,
        ),
    )


@router.post(
    "/projects/{project_id}/linear/advance",
    response_model=LinearStepResultResponse,
    summary="Retry and advance confirmed real-world nodes",
    description="Only when the current frontier is fully marked as happened can you retry and advance further."
)
async def advance_linear_reasoning(
    project_id: str,
    request: LinearAdvanceRequest = None,
    db: Session = Depends(get_db),
):
    """Retry and advance on confirmed real-world nodes.

    The normal path is automatically advanced by mark-reality; retaining this endpoint is only used after automatic advancement fails.
    Explicit retry; you cannot use pending to predict and bypass reality confirmation.
    """
    logger.info(f"Advancing linear reasoning for project {project_id}")

    # Get projects and configurations
    project = _get_project_or_404(db, project_id)
    config = db.query(db_models.LinearSimulationConfig).filter(
        db_models.LinearSimulationConfig.project_id == project_id
    ).first()

    if not config:
        raise AivenirException(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.SIMULATION_NOT_FOUND,
            message="Linear reasoning not initialized. Call /linear/start first.",
        )

    if project.linear_input and db.query(db_models.RealityWatcherRun).filter(
        db_models.RealityWatcherRun.project_id == project_id,
        db_models.RealityWatcherRun.status.in_(('pending', 'running'))).first():
        raise HTTPException(409, 'The Watcher is still checking this round. Wait for the check to finish.')

    # Check if you have reached the maximum number of steps
    if config.current_step >= config.max_total_steps:
        raise AivenirException(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.END_STATE_GENERATION_FAILED,
            message=f"Maximum steps ({config.max_total_steps}) reached.",
        )

    # Read nodes and edges from the current version of snapshot_data (not from the Node/Edge table)
    # This can achieve version isolation and avoid UNIQUE constraint conflicts.
    nodes_data = []
    edges_data = []

    if not project.current_version_id:
        raise AivenirException(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.SIMULATION_NOT_FOUND,
            message="No current version found. Call /linear/start first.",
        )

    version = db.query(db_models.GraphVersion).filter(
        db_models.GraphVersion.id == project.current_version_id
    ).first()

    if not version or not version.snapshot_data:
        raise AivenirException(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.SIMULATION_NOT_FOUND,
            message="Version snapshot not found. Call /linear/start first.",
        )

    snapshot = json.loads(version.snapshot_data)
    nodes_data = snapshot.get("nodes", [])
    edges_data = snapshot.get("edges", [])

    # Analyze frontier
    current_frontier = json.loads(config.current_frontier or "[]")
    if not current_frontier:
        raise AivenirException(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.END_STATE_GENERATION_FAILED,
            message="No frontier nodes to advance from.",
        )

    if request and request.steps != 1:
        raise AivenirException(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.VALIDATION_ERROR,
            message="Linear reasoning can retry only one confirmed step at a time.",
        )

    nodes_by_id = {node.get("id"): node for node in nodes_data}
    unconfirmed_frontier = [
        node_id
        for node_id in current_frontier
        if nodes_by_id.get(node_id, {}).get("reality_status") != "happened"
    ]
    if unconfirmed_frontier:
        raise AivenirException(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.VALIDATION_ERROR,
            message="Mark a frontier candidate as happened before generating the next step.",
            details={"unconfirmed_frontier_ids": unconfirmed_frontier},
        )

    # Query reality checkpoints (review information)
    reality_checkpoints = []
    checkpoints = db.query(db_models.RealityCheckpoint).filter(
        db_models.RealityCheckpoint.project_id == project_id
    ).order_by(db_models.RealityCheckpoint.marked_at.desc()).limit(5).all()

    for cp in checkpoints:
        reality_checkpoints.append({
            "node_id": cp.node_id,
            "outcome_type": cp.outcome_type,
            "user_notes": cp.user_notes,
            "new_facts": cp.new_facts,
        })

    # Call for service promotion
    service = get_linear_reasoning_service()
    steps_to_advance = 1
    all_new_nodes = []
    all_new_edges = []
    all_llm_calls = []
    total_errors = []
    total_merged_count = 0
    final_frontier = current_frontier

    from app.services.linear_kg_service import kg_node
    if any(kg_node(n) for n in nodes_data) and not project.linear_input:
        raise AivenirException(status_code=400, error_code=ErrorCode.VALIDATION_ERROR,
            message="The KG initialization is missing; restore it before retrying.")
    for _ in range(steps_to_advance):
        result = await service.advance_one_step(
            project_id=project_id,
            context=project.context,
            **({"initialization": project.linear_input} if project.linear_input and any(kg_node(n) for n in nodes_data) else {}),
            nodes=nodes_data,
            edges=edges_data,
            current_frontier=final_frontier,
            current_step=config.current_step,
            config={
                "max_branches_per_step": config.max_branches_per_step,
                "merge_frequency": config.merge_frequency,
            },
            reality_checkpoints=reality_checkpoints,
        )

        if not result.success:
            total_errors.extend(result.errors)
            break

        all_new_nodes.extend(result.new_nodes)
        all_new_edges.extend(result.new_edges)
        all_llm_calls.extend(result.llm_calls)
        total_merged_count += result.merged_count
        final_frontier = result.new_frontier

        # Update the config steps
        config.current_step = result.step_number

        # Add new nodes to nodes_data for next-round use (duplicate removal)
        existing_node_ids = {n.get("id") for n in nodes_data}
        for new_node in result.new_nodes:
            if new_node.get("id") not in existing_node_ids:
                nodes_data.append(new_node)
                existing_node_ids.add(new_node.get("id"))

        # Add a new edge to edges_data (duplicate removal)
        existing_edge_ids = {e.get("id") for e in edges_data}
        for new_edge in result.new_edges:
            if new_edge.get("id") not in existing_edge_ids:
                edges_data.append(new_edge)
                existing_edge_ids.add(new_edge.get("id"))

        # If there is no new frontier, stop.
        if not final_frontier:
            break

    # Note: The linear reasoning mode does not write to the Node/Edge table, completely relying on snapshot_data.
    # This can achieve complete version isolation and avoid UNIQUE constraint conflicts.

    # Update frontier in the configuration
    config.current_frontier = json.dumps(final_frontier)

    # Record LLM call log
    total_tokens = 0
    for call in all_llm_calls:
        crud.log_llm_call(
            db,
            project_id=project_id,
            prompt_type=call.get("node", "linear_advance"),
            model_name=call.get("model", "unknown"),
            input_tokens=call.get("input_tokens", 0),
            output_tokens=call.get("output_tokens", 0),
            latency_ms=call.get("latency_ms", 0),
            success=call.get("success", True),
            auto_commit=False,  # Not automatic commit, unified commit from below.
        )
        total_tokens += call.get("input_tokens", 0) + call.get("output_tokens", 0)

    # Update snapshot (using nodes_data and edges_data that have been updated in the cycle)
    # nodes_data and edges_data have already accumulated all new nodes and edges in the loop.

    # Update the status of the existing node is_frontier.
    for node in nodes_data:
        if node.get("id") in current_frontier:
            node["is_frontier"] = False

    # Remove duplicate nodes (to prevent duplicates in the old data)
    seen_node_ids = set()
    unique_nodes = []
    for node in nodes_data:
        node_id = node.get("id")
        if node_id and node_id not in seen_node_ids:
            unique_nodes.append(node)
            seen_node_ids.add(node_id)

    # Update snapshot
    snapshot["nodes"] = unique_nodes
    # Standardize the key names on the edges (ensure using source_id/target_id) and deduplicate.
    seen_edge_ids = set()
    normalized_edges = []
    for edge_data in edges_data:
        edge_id = edge_data.get("id")
        if edge_id and edge_id not in seen_edge_ids:
            normalized_edge = {
                "id": edge_id,
                "source_id": edge_data.get("source_id") or edge_data.get("source"),
                "target_id": edge_data.get("target_id") or edge_data.get("target"),
                "probability": edge_data.get("probability"),
            }
            normalized_edges.append(normalized_edge)
            seen_edge_ids.add(edge_id)
    snapshot["edges"] = normalized_edges
    # Save the current frontier node ID to a snapshot (excluding nodes that have been detected as terminal).
    snapshot["frontier_node_ids"] = final_frontier
    # Each actual generation creates a child version; the parent snapshot cannot be overwritten, otherwise the version tree cannot be revisited.
    new_version = None
    if all_new_nodes:
        new_version = crud.create_graph_version_no_commit(
            db=db,
            project_id=project_id,
            tree_id=version.tree_id,
            tree_number=version.tree_number,
            version_number=crud.get_next_version_number(db, project_id, version.tree_id),
            source="auto_advance",
            snapshot_data=json.dumps(snapshot, ensure_ascii=False),
            parent_version_id=version.id,
            label=f"Automatic retry progress: Steps {config.current_step}",
            version_metadata=json.dumps({
                "source": "auto_advance_retry",
                "step_number": config.current_step,
                "new_nodes_count": len(all_new_nodes),
            }, ensure_ascii=False),
        )
        project.current_version_id = new_version.id

    db.commit()

    return LinearStepResultResponse(
        success=len(total_errors) == 0 or len(all_new_nodes) > 0,
        step_number=config.current_step,
        new_nodes=[LinearNode(
            id=n["id"],
            label=n["label"],
            description=n.get("description"),
            node_type=n["node_type"],
            probability=n.get("probability", 0),
            reasoning_step=n.get("reasoning_step", 0),
            is_frontier=n.get("is_frontier", False),
            reality_status=n.get("reality_status", "pending"),
        ) for n in all_new_nodes],
        new_edges=[LinearEdge(
            id=e["id"],
            source_id=e.get("source_id") or e.get("source"),
            target_id=e.get("target_id") or e.get("target"),
            probability=e.get("probability"),
        ) for e in all_new_edges],
        new_frontier=final_frontier,
        merged_count=total_merged_count,
        total_tokens=total_tokens,
        errors=total_errors,
    )


@router.get(
    "/projects/{project_id}/linear/frontier",
    response_model=LinearFrontierResponse,
    summary="Get the current frontier",
    description="Get the current list of nodes that can be progressed"
)
async def get_linear_frontier(
    project_id: str,
    db: Session = Depends(get_db),
):
    """Get current frontier nodes"""
    project = _get_project_or_404(db, project_id)

    config = db.query(db_models.LinearSimulationConfig).filter(
        db_models.LinearSimulationConfig.project_id == project_id
    ).first()

    if not config:
        raise AivenirException(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.SIMULATION_NOT_FOUND,
            message="Linear reasoning not initialized.",
        )

    # Read data from snapshot_data (do not use the Node/Edge table in linear mode)
    frontier_ids = json.loads(config.current_frontier or "[]")
    nodes_data = []
    edges_data = []

    if project.current_version_id:
        version = db.query(db_models.GraphVersion).filter(
            db_models.GraphVersion.id == project.current_version_id
        ).first()
        if version and version.snapshot_data:
            from app.services.linear_kg_service import metadata, kg_node
            snapshot = metadata(json.loads(version.snapshot_data))
            nodes_data = snapshot.get("nodes", [])
            for node in nodes_data:
                if kg_node(node): node['extra_data']=metadata(node.get('extra_data'))
            edges_data = snapshot.get("edges", [])

    # Filter frontier nodes from the snapshot
    frontier_nodes_data = [n for n in nodes_data if n.get("id") in frontier_ids]

    # Statistics
    total_nodes = len(nodes_data)
    total_edges = len(edges_data)

    return LinearFrontierResponse(
        project_id=project_id,
        current_step=config.current_step,
        frontier_nodes=[_dict_to_linear_node(n) for n in frontier_nodes_data],
        total_nodes=total_nodes,
        total_edges=total_edges,
    )


@router.get(
    "/projects/{project_id}/linear/status",
    response_model=LinearStatusResponse,
    summary="Get linear reasoning state",
    description="Get the current state of linear reasoning"
)
async def get_linear_status(
    project_id: str,
    db: Session = Depends(get_db),
):
    """Get linear reasoning state"""
    project = _get_project_or_404(db, project_id)

    config = db.query(db_models.LinearSimulationConfig).filter(
        db_models.LinearSimulationConfig.project_id == project_id
    ).first()

    is_initialized = config is not None
    current_step = config.current_step if config else 0
    max_total_steps = config.max_total_steps if config else LinearReasoningDefaults.MAX_TOTAL_STEPS

    # Read statistics data from snapshot_data (do not use the Node/Edge table in linear mode)
    total_nodes = 0
    total_edges = 0
    detected_count = 0
    nodes_data = []
    edges_data = []

    logger.debug(f"get_linear_status: project_id={project_id}, current_version_id={project.current_version_id}")

    if project.current_version_id:
        version = db.query(db_models.GraphVersion).filter(
            db_models.GraphVersion.id == project.current_version_id
        ).first()
        if version and version.snapshot_data:
            from app.services.linear_kg_service import metadata, kg_node
            snapshot = metadata(json.loads(version.snapshot_data))
            nodes_data = snapshot.get("nodes", [])
            for node in nodes_data:
                if kg_node(node): node['extra_data']=metadata(node.get('extra_data'))
            edges_data = snapshot.get("edges", [])
            total_nodes = len(nodes_data)
            total_edges = len(edges_data)

    if project.linear_input:
        is_initialized = any(n.get("node_type") == "initial" for n in nodes_data)

    frontier_ids = json.loads(config.current_frontier or "[]") if config else []
    frontier_nodes = [
        node for node in nodes_data if node.get("id") in frontier_ids
    ]
    # Linear main lines can only continue from the confirmed reality; pending is a prediction waiting for confirmation and cannot be considered as
    # Can advance the status. The requirement that the number of requests is equal can also prevent incorrect execution when the snapshot is corrupted.
    can_advance = (
        is_initialized
        and bool(frontier_ids)
        and len(frontier_nodes) == len(frontier_ids)
        and all(node.get("reality_status") == "happened" for node in frontier_nodes)
        and current_step < max_total_steps
    )

    # Build config information
    config_data = None
    if config:
        config_data = LinearConfigBase(
            max_total_steps=config.max_total_steps,
            search_budget=config.search_budget,
            max_branches_per_step=config.max_branches_per_step,
            merge_frequency=config.merge_frequency,
            is_public_info_mode=bool(config.is_public_info_mode),
            topic=config.topic,
        )

    return LinearStatusResponse(
        project_id=project_id,
        reasoning_mode=project.reasoning_mode,
        is_initialized=is_initialized,
        current_step=current_step,
        total_nodes=total_nodes,
        total_edges=total_edges,
        frontier_count=len(frontier_ids),
        can_advance=can_advance,
        max_steps_reached=current_step >= max_total_steps,
        config=config_data,
    )


@router.put(
    "/projects/{project_id}/linear/config",
    response_model=LinearConfigResponse,
    summary="Update linear reasoning configuration",
    description="Update the parameter configuration of linear reasoning"
)
async def update_linear_config(
    project_id: str,
    update: LinearConfigUpdate,
    db: Session = Depends(get_db),
):
    """Update linear reasoning configuration"""
    project = _get_project_or_404(db, project_id)

    config = db.query(db_models.LinearSimulationConfig).filter(
        db_models.LinearSimulationConfig.project_id == project_id
    ).first()

    if project.linear_input and db.query(db_models.RealityWatcherRun).filter_by(project_id=project_id, status="running").first():
        raise HTTPException(409, "Wait for the Watcher to finish before changing runtime settings.")
    if project.linear_input and update.max_branches_per_step is not None and update.max_branches_per_step > MAX_KG_CANDIDATES:
        raise HTTPException(422, "KG-backed linear reasoning supports at most three candidates per round.")
    if project.linear_input and update.merge_frequency not in (None, 0):
        raise HTTPException(422, "KG-backed linear reasoning does not support node merging.")
    if not config:
        if not project.linear_input:
            raise HTTPException(404, "Linear reasoning not initialized")
        config = _get_or_create_linear_config(db, project_id, auto_commit=False)
        config.merge_frequency = 0
    if update.search_budget is not None:
        config.search_budget = update.search_budget

    # Update configuration
    if update.max_total_steps is not None:
        config.max_total_steps = update.max_total_steps
    if update.max_branches_per_step is not None:
        config.max_branches_per_step = update.max_branches_per_step
    if update.merge_frequency is not None:
        config.merge_frequency = update.merge_frequency

    db.commit()
    db.refresh(config)

    return LinearConfigResponse(
        id=config.id,
        project_id=config.project_id,
        max_total_steps=config.max_total_steps,
        search_budget=config.search_budget,
        max_branches_per_step=config.max_branches_per_step,
        merge_frequency=config.merge_frequency,
        is_public_info_mode=bool(config.is_public_info_mode),
        topic=config.topic,
        current_step=config.current_step,
        created_at=config.created_at,
        updated_at=config.updated_at,
    )


@router.get(
    "/projects/{project_id}/linear/graph",
    response_model=LinearGraphResponse,
    summary="Get the full picture",
    description="Get the complete nodes and edges of linear reasoning"
)
async def get_linear_graph(
    project_id: str,
    db: Session = Depends(get_db),
):
    """Get a complete linear reasoning diagram"""
    project = _get_project_or_404(db, project_id)

    config = db.query(db_models.LinearSimulationConfig).filter(
        db_models.LinearSimulationConfig.project_id == project_id
    ).first()

    # Read data from the current version of snapshot_data to ensure version isolation
    snapshot = {}
    nodes_data = []
    edges_data = []

    if project.current_version_id:
        version = db.query(db_models.GraphVersion).filter(
            db_models.GraphVersion.id == project.current_version_id
        ).first()

        if version and version.snapshot_data:
            from app.services.linear_kg_service import metadata, kg_node
            snapshot = metadata(json.loads(version.snapshot_data))
            nodes_data = snapshot.get("nodes", [])
            for node in nodes_data:
                if kg_node(node): node['extra_data']=metadata(node.get('extra_data'))
            edges_data = snapshot.get("edges", [])

    # If there is no version data, revert to real-time data (old data compatible)
    if not nodes_data:
        nodes = db.query(db_models.Node).filter(
            db_models.Node.project_id == project_id
        ).all()
        edges = db.query(db_models.Edge).filter(
            db_models.Edge.project_id == project_id
        ).all()
        nodes_data = [_node_to_dict(n) for n in nodes]
        edges_data = [_edge_to_dict(e) for e in edges]

    # Remove duplicate nodes (handle possible duplicate data)
    seen_node_ids = set()
    unique_nodes = []
    for node in nodes_data:
        node_id = node.get("id")
        if node_id and node_id not in seen_node_ids:
            unique_nodes.append(node)
            seen_node_ids.add(node_id)
    nodes_data = unique_nodes

    # Go to the heavy side
    seen_edge_ids = set()
    unique_edges = []
    for edge in edges_data:
        edge_id = edge.get("id")
        if edge_id and edge_id not in seen_edge_ids:
            unique_edges.append(edge)
            seen_edge_ids.add(edge_id)
    edges_data = unique_edges

    frontier_ids = json.loads(config.current_frontier or "[]") if config else []

    config_response = None
    if config:
        config_response = LinearConfigResponse(
            id=config.id,
            project_id=config.project_id,
            max_total_steps=config.max_total_steps,
            search_budget=config.search_budget,
            max_branches_per_step=config.max_branches_per_step,
            merge_frequency=config.merge_frequency,
            is_public_info_mode=bool(config.is_public_info_mode),
            topic=config.topic,
            current_step=config.current_step,
            created_at=config.created_at,
            updated_at=config.updated_at,
        )

    return LinearGraphResponse(
        project_id=project_id,
        reasoning_mode=project.reasoning_mode,
        current_step=config.current_step if config else 0,
        knowledge_graph=snapshot.get('knowledge_graph') or (project.linear_input or {}).get('knowledge_graph'),
        uncertainties=snapshot.get('uncertainties') or next((n.get('extra_data', {}).get('reasoning_basis', {}).get('uncertainties', []) for n in nodes_data
            if isinstance(n.get('extra_data'), dict) and n.get('node_type') == 'initial'), []),
        nodes=[_dict_to_linear_node(n) for n in nodes_data],
        edges=[_dict_to_linear_edge(e) for e in edges_data],
        frontier_node_ids=frontier_ids,
        config=config_response,
    )


async def _add_branch_internal(
    db: Session,
    project: db_models.Project,
    label: str,
    description: str = "",
    source: str = "user",
    evidence: str = None,
) -> dict:
    """
    Internal implementation functions for adding branches

    Available for add_linear_branch endpoints and accept_watcher_suggestion calls.

    Args:
        db: Database session
        project: Project object
        label: node label
        description: Node description
        source: source ('user' | 'watcher' | 'watcher_suggestion')
        evidence: evidence (optional)

    Returns:
        Includes the dictionary containing node_id, new_frontier, and new_version_id.
    """
    project_id = project.id

    # Get configuration
    config = db.query(db_models.LinearSimulationConfig).filter(
        db_models.LinearSimulationConfig.project_id == project_id
    ).first()

    if not config:
        raise AivenirException(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.SIMULATION_NOT_FOUND,
            message="Linear reasoning not initialized.",
        )

    # Get the current version of snapshot_data.
    if not project.current_version_id:
        raise AivenirException(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.SIMULATION_NOT_FOUND,
            message="No current version found.",
        )

    version = db.query(db_models.GraphVersion).filter(
        db_models.GraphVersion.id == project.current_version_id
    ).first()

    if not version or not version.snapshot_data:
        raise AivenirException(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.SIMULATION_NOT_FOUND,
            message="Version snapshot not found.",
        )

    # Analyze current data
    snapshot = json.loads(version.snapshot_data)
    nodes_data = snapshot.get("nodes", [])
    edges_data = snapshot.get("edges", [])
    current_frontier = json.loads(config.current_frontier or "[]")

    if not current_frontier:
        raise AivenirException(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.VALIDATION_ERROR,
            message="No frontier nodes. Cannot add branch.",
        )

    # Find the parent node of the frontier node
    parent_node_id = None
    for edge in edges_data:
        target_id = edge.get("target_id") or edge.get("target")
        if target_id in current_frontier:
            parent_node_id = edge.get("source_id") or edge.get("source")
            break

    # Get the reasoning_step of the current frontier node
    frontier_step = 0
    for node in nodes_data:
        if node.get("id") in current_frontier:
            frontier_step = node.get("reasoning_step", 0)
            break

    # Create a new node
    new_node_id = str(uuid.uuid4())
    new_node = {
        "id": new_node_id,
        "label": label,
        "description": description or "",
        "node_type": "step",
        "probability": 0.0,
        "reasoning_step": frontier_step,
        "is_frontier": True,
        "reality_status": "pending",
        "extra_data": json.dumps({
            "source": source,
            "evidence": evidence,
            "added_at": datetime.utcnow().isoformat(),
        }, ensure_ascii=False) if evidence else json.dumps({
            "source": source,
            "added_at": datetime.utcnow().isoformat(),
        }, ensure_ascii=False),
    }

    # Added user/Watcher candidates inherit KG event semantics; compatibility is unknown.
    from app.services.linear_kg_service import kg_node, metadata, SEMANTICS
    if any(kg_node(n) for n in nodes_data):
        current = next((n for n in nodes_data if n.get('id') in current_frontier and kg_node(n)), None)
        inherited = metadata(current.get('extra_data')) if current else {}
        extra = metadata(new_node['extra_data'])
        extra.update(event_semantics=SEMANTICS, group_id=inherited.get('group_id'),
                     basis_ids=inherited.get('basis_ids') or ([parent_node_id] if parent_node_id else []),
                     coexistence=[], uncertainties=inherited.get('uncertainties', []))
        new_node['extra_data'] = json.dumps(extra, ensure_ascii=False)

    # Added to node list
    nodes_data.append(new_node)

    # If there is a parent node, create a edge
    if parent_node_id:
        new_edge_id = str(uuid.uuid4())
        new_edge = {
            "id": new_edge_id,
            "source_id": parent_node_id,
            "target_id": new_node_id,
            "probability": None,
        }
        edges_data.append(new_edge)

    # Update frontier
    new_frontier = list(set(current_frontier + [new_node_id]))

    # Update configuration
    config.current_frontier = json.dumps(new_frontier)

    # Update snapshot
    snapshot["nodes"] = nodes_data
    snapshot["edges"] = edges_data
    snapshot["frontier_node_ids"] = new_frontier

    # Create a new version
    new_version_number = version.version_number + 1
    new_version = db_models.GraphVersion(
        id=str(uuid.uuid4()),
        project_id=project_id,
        parent_version_id=version.id,
        tree_id=version.tree_id,
        tree_number=version.tree_number,
        version_number=new_version_number,
        source="add_branch",
        label=f"Add branch: {label[:20]}",
        snapshot_data=json.dumps(snapshot, ensure_ascii=False),
        version_metadata=json.dumps({
            "action": "add_branch",
            "source": source,
            "new_node_id": new_node_id,
        }, ensure_ascii=False),
    )
    db.add(new_version)

    # Update the current version of the project
    project.current_version_id = new_version.id

    db.commit()

    logger.info(f"[AddBranch] New branch added: {new_node_id}, source: {source}")

    return {
        "node_id": new_node_id,
        "new_frontier": new_frontier,
        "new_version_id": new_version.id,
    }


@router.post(
    "/projects/{project_id}/linear/add-branch",
    response_model=LinearAddBranchResponse,
    summary="Add new branch",
    description="When the actual situation does not match any of the prediction branches, add a new branch description to reflect the actual development."
)
async def add_linear_branch(
    project_id: str,
    request: LinearAddBranchRequest,
    db: Session = Depends(get_db),
):
    """
    Add a new branch to the current frontier

    Used in the following scenarios:
    1. The user finds that the actual situation does not match any of the predictions.
    2. Reality Watcher Agent detects unexpected developments

    Behavior:
    - New nodes are treated as sibling branches of the current frontier
    - New node reality_status = "pending" (needs to be marked again to happen)
    - Update current_frontier with new nodes
    - Create a new version snapshot
    """
    logger.info(f"Adding new branch for project {project_id}: {request.label}")

    # Get the project
    project = _get_project_or_404(db, project_id)

    # Verification is a linear mode.
    if project.reasoning_mode != "linear":
        raise AivenirException(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.VALIDATION_ERROR,
            message="Add branch only works with linear reasoning mode",
        )

    # Call internal functions
    result = await _add_branch_internal(
        db=db,
        project=project,
        label=request.label,
        description=request.description or "",
        source=request.source,
        evidence=request.evidence,
    )

    return LinearAddBranchResponse(
        success=True,
        new_node_id=result["node_id"],
        new_frontier=result["new_frontier"],
        message=f"Branch '{request.label}' added successfully (pending status)",
    )


@router.get("/projects/{project_id}/linear/parameter-definitions")
async def linear_parameter_definitions(project_id: str, db: Session = Depends(get_db)):
    project = _get_project_or_404(db, project_id)
    if not project.linear_input:
        raise HTTPException(400, "This settings view requires a KG linear project")
    fields = LinearConfigBase.model_json_schema()["properties"]
    selected = {name: fields[name] for name in ("max_total_steps", "max_branches_per_step", "search_budget")}
    selected["max_branches_per_step"] = {**selected["max_branches_per_step"], "maximum": MAX_KG_CANDIDATES}
    return {"fields": selected, "brief": project.linear_input["brief"], "applies": "next_run"}
