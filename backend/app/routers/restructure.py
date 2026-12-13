"""
Node restructuring API routing
Provides the functionality to reconfigure nodes that run on the current version.
"""

import json
import logging
import uuid
from typing import Optional
from pydantic import BaseModel, Field

from fastapi import APIRouter, Depends, status as http_status
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db import crud, models
from app.services.node_merger_service import get_node_merger_service
from app.prompts.utils import infer_output_language
from app.exceptions import (
    ProjectNotFoundException,
    AivenirException,
    ErrorCode,
)

logger = logging.getLogger(__name__)

router = APIRouter()


# ============================================================================
# Request/Response Models
# ============================================================================

class RestructureRequest(BaseModel):
    """Node restructuring request"""
    source_version_id: Optional[str] = Field(
        None,
        description="Which version is being refactored on? Default to the current version."
    )
    confidence_threshold: Optional[float] = Field(
        0.7,
        ge=0.0,
        le=1.0,
        description="Combined confidence threshold"
    )


class RestructureResponse(BaseModel):
    """Node reconstruction response"""
    success: bool
    project_id: str
    source_version_id: str
    new_version_id: Optional[str] = None
    nodes_before: int
    nodes_after: int
    merge_groups_count: int
    edges_remapped: int
    total_cost_usd: float
    message: str


# ============================================================================
# API Endpoints
# ============================================================================

@router.post("/projects/{project_id}/restructure", response_model=RestructureResponse)
async def run_restructure(
    project_id: str,
    request: RestructureRequest = None,
    db: Session = Depends(get_db),
):
    """
    Run node restructuring on the current version

    This will:
    1. Read the snapshot data of the original version
    2. Merge algorithm for running nodes
    3. Create a new version to save the results
    4. Automatically switch to the new version

    Args:
        project_id: Project ID
        request: Refactor request parameters

    Returns:
        Reconstructed results, including the new version ID.
    """
    request = request or RestructureRequest()

    # Get the project
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    # Determine the source version
    source_version_id = request.source_version_id or project.current_version_id
    if not source_version_id:
        raise AivenirException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.VALIDATION_ERROR,
            message="No saved graph version is available. Run a simulation first.",
            details={"project_id": project_id}
        )

    # Get the source version
    source_version = crud.get_graph_version(db, source_version_id)
    if not source_version or source_version.project_id != project_id:
        raise AivenirException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.NOT_FOUND,
            message=f"Version {source_version_id} was not found.",
            details={"version_id": source_version_id}
        )

    # Analyze snapshot data of the source version
    try:
        snapshot_data = json.loads(source_version.snapshot_data)
    except json.JSONDecodeError as e:
        raise AivenirException(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code=ErrorCode.INTERNAL_ERROR,
            message=f"Could not read the version data: {e}",
            details={"version_id": source_version_id}
        )

    nodes = snapshot_data.get("nodes", [])
    edges = snapshot_data.get("edges", [])
    end_states = snapshot_data.get("end_states", [])

    # Get a project snapshot (inherits from the source version, or get from the project if none exists)
    context_snapshot = snapshot_data.get("context")
    stakeholders_snapshot = snapshot_data.get("stakeholders")

    # If the source version does not have a project snapshot, get it from the current project.
    if context_snapshot is None or stakeholders_snapshot is None:
        context_snapshot = project.context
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

    logger.info(f"Running restructure on version {source_version_id[:8]}... with {len(nodes)} nodes")

    # Merge running nodes
    merger_service = get_node_merger_service()
    try:
        merge_result = await merger_service.merge_similar_nodes(
            nodes=nodes,
            edges=edges,
            end_states=end_states,
            confidence_threshold=request.confidence_threshold or 0.7,
            output_language=infer_output_language(context_snapshot),
        )
    except Exception as e:
        logger.error(f"Node merge failed: {e}", exc_info=True)
        raise AivenirException(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code=ErrorCode.INTERNAL_ERROR,
            message=f"Node reconstruction failed: {e}",
            details={"version_id": source_version_id}
        )

    if not merge_result.success:
        return RestructureResponse(
            success=False,
            project_id=project_id,
            source_version_id=source_version_id,
            new_version_id=None,
            nodes_before=merge_result.nodes_before,
            nodes_after=merge_result.nodes_after,
            merge_groups_count=0,
            edges_remapped=0,
            total_cost_usd=merge_result.llm_call_cost,
            message=f"Node reconstruction failed: {', '.join(merge_result.errors)}",
        )

    # If there is no actual merge, the version record will still be created.
    if merge_result.nodes_before == merge_result.nodes_after:
        logger.info("No nodes were merged, but creating version for tracking")

    # Create new snapshot data (inherit project snapshot)
    new_snapshot_data = {
        "context": context_snapshot,
        "stakeholders": stakeholders_snapshot,
        "end_states": end_states,  # The ending remains unchanged
        "nodes": merge_result.merged_nodes if merge_result.merged_nodes else nodes,
        "edges": _convert_edges_format(merge_result.merged_edges if merge_result.merged_edges else edges),
    }

    # Create a new version
    new_version_number = crud.get_next_version_number(db, project_id, source_version.tree_id)

    # Build version metadata
    version_meta = {
        "source_version_id": source_version_id,
        "merge_groups_count": len(merge_result.merge_groups),
        "nodes_before": merge_result.nodes_before,
        "nodes_after": merge_result.nodes_after,
        "edges_remapped": merge_result.edges_remapped,
        "confidence_threshold": request.confidence_threshold or 0.7,
        "llm_cost_usd": merge_result.llm_call_cost,
        "reasoning": merge_result.reasoning,
        "merge_groups": [
            {
                "group_id": g.group_id,
                "similar_node_ids": g.similar_node_ids,
                "merged_label": g.merged_node_label,
                "confidence": g.confidence,
            }
            for g in merge_result.merge_groups
        ],
    }

    new_version = crud.create_graph_version(
        db=db,
        project_id=project_id,
        tree_id=source_version.tree_id,
        tree_number=source_version.tree_number,
        version_number=new_version_number,
        source="restructure",
        snapshot_data=json.dumps(new_snapshot_data, ensure_ascii=False),
        parent_version_id=source_version_id,
        label=f"v{new_version_number}",
        version_metadata=json.dumps(version_meta, ensure_ascii=False),
    )

    # Update the current version of the project
    project.current_version_id = new_version.id
    db.commit()

    # Synchronize updating the existing table data (compatible with existing code)
    _sync_to_legacy_tables(db, project_id, new_snapshot_data)

    # Record LLM call log
    if merge_result.llm_call_cost > 0:
        crud.log_llm_call(
            db,
            project_id=project_id,
            prompt_type="node_merge",
            # NodeMergerService currently only returns the estimated cost, and does not retain this for subsequent calls.
            # Input/output the number of tokens. The schema for LLMCallLog is based on tokens,
            # Therefore, it is first to clearly record as unknown values, rather than calling the deprecated parameter name.
            model_name=merger_service.llm_service.model,
            input_tokens=0,
            output_tokens=0,
            success=True,
        )

    return RestructureResponse(
        success=True,
        project_id=project_id,
        source_version_id=source_version_id,
        new_version_id=new_version.id,
        nodes_before=merge_result.nodes_before,
        nodes_after=merge_result.nodes_after,
        merge_groups_count=len(merge_result.merge_groups),
        edges_remapped=merge_result.edges_remapped,
        total_cost_usd=merge_result.llm_call_cost,
        message=f"Node restructuring is complete. The {merge_result.nodes_before} node has been merged into {merge_result.nodes_after}. New version: v{new_version_number}.",
    )


# ============================================================================
# Helper Functions
# ============================================================================

def _convert_edges_format(edges: list) -> list:
    """
    Ensure that the edges format is uniformly using source_id/target_id.
    """
    converted = []
    for edge in edges:
        new_edge = {**edge}
        # Use the source_id/target_id format uniformly.
        if "source" in new_edge and "source_id" not in new_edge:
            new_edge["source_id"] = new_edge.pop("source")
        if "target" in new_edge and "target_id" not in new_edge:
            new_edge["target_id"] = new_edge.pop("target")
        converted.append(new_edge)
    return converted


def _sync_to_legacy_tables(db: Session, project_id: str, snapshot_data: dict) -> None:
    """
    Synchronize snapshot data to the original end_states, nodes, edges table (compatible with existing frontend code)

    Args:
        db: Database session
        project_id: Project ID
        snapshot_data: Snapshot data
    """
    # Delete old data
    crud.clear_project_simulation(db, project_id)
    db.flush()  # Ensure that the deletion operation is completed before insertion.

    # Create end_state ID mapping to ensure global uniqueness.
    # If the original ID is a simple format (such as "end-state-1"), add a project prefix.
    es_id_mapping = {}
    project_prefix = project_id[:8]

    # Save EndStates
    for es_data in snapshot_data.get("end_states", []):
        old_id = es_data.get("id", str(uuid.uuid4()))
        # If ID is not in the UUID format, add a project prefix to ensure uniqueness.
        if old_id.startswith("end-state-"):
            new_id = f"{project_prefix}-{old_id}"
        else:
            new_id = old_id
        es_id_mapping[old_id] = new_id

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
    for node_data in snapshot_data.get("nodes", []):
        extra_data = node_data.get("extra_data")
        if isinstance(extra_data, dict):
            extra_data = json.dumps(extra_data, ensure_ascii=False)

        # Mapping end_state_id
        old_end_state_id = node_data.get("end_state_id")
        new_end_state_id = es_id_mapping.get(old_end_state_id, old_end_state_id)

        node = models.Node(
            id=node_data.get("id", str(uuid.uuid4())),
            project_id=project_id,
            label=node_data.get("label", ""),
            description=node_data.get("description", ""),
            node_type=node_data.get("node_type", "step"),
            probability=node_data.get("probability"),
            path_id=node_data.get("path_id"),
            step_number=node_data.get("step_number"),
            end_state_id=new_end_state_id,
            reality_status=node_data.get("reality_status", "pending"),
            position_x=node_data.get("position_x"),
            position_y=node_data.get("position_y"),
            extra_data=extra_data,
        )
        db.add(node)

    # Save Edges
    for edge_data in snapshot_data.get("edges", []):
        # Compatible with both source/target and source_id/target_id formats.
        source_id = edge_data.get("source_id") or edge_data.get("source", "")
        target_id = edge_data.get("target_id") or edge_data.get("target", "")

        edge = models.Edge(
            id=edge_data.get("id", str(uuid.uuid4())),
            project_id=project_id,
            source_id=source_id,
            target_id=target_id,
            action_label=edge_data.get("action_label"),
            probability=edge_data.get("probability"),
        )
        db.add(edge)

    db.commit()
