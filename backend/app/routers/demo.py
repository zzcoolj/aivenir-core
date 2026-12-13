"""
Demo API Routing - Memory Mode
Provides a demo endpoint that does not store a database, used for website demonstrations.
"""

import json
import logging
import uuid
from datetime import datetime
from typing import Optional, List, Dict, Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.llm_service import get_demo_llm_service, use_llm_service
from app.services.langgraph_service import get_simulation_service
from app.services.node_merger_service import NodeMergerService
from app.prompts.templates import (
    PROMPT_PROJECT_EXTRACTION,
    render_prompt,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/demo", tags=["Demo"])


# ============================================================================
# Request/Response Models
# ============================================================================

class DemoStakeholder(BaseModel):
    """Stakeholders in the demo mode"""
    name: str
    leverage: int = Field(..., ge=0, le=10)
    leverage_explanation: str = ""
    resistance: int = Field(..., ge=0, le=10)
    resistance_explanation: str = ""
    relationship: int = Field(..., ge=0, le=10)
    relationship_explanation: str = ""
    hidden_agenda: str = ""


class DemoExtractRequest(BaseModel):
    """Demo mode project extraction request"""
    user_context: str = Field(..., min_length=10, max_length=50000)
    force_extract: bool = False


class DemoExtractResponse(BaseModel):
    """Demo mode project extraction response - Returns complete project data, not stored in the database."""
    success: bool
    project_name: str = ""
    project_name_english: Optional[str] = None
    project_background: str = ""
    stakeholders: List[DemoStakeholder] = Field(default_factory=list)
    extraction_confidence: float = Field(default=0, ge=0, le=1)
    warnings: List[str] = Field(default_factory=list)


class DemoStakeholderInput(BaseModel):
    """Stakeholder input in demo mode"""
    name: str
    leverage: int = Field(default=5, ge=0, le=10)
    resistance: int = Field(default=5, ge=0, le=10)
    relationship: int = Field(default=5, ge=0, le=10)
    hidden_agenda: Optional[str] = None


class DemoSimulateRequest(BaseModel):
    """Demo mode simulation request - No project_id is required, just pass in project data directly."""
    context: str = Field(..., min_length=10, description="Project background")
    stakeholders: List[DemoStakeholderInput] = Field(..., description="Stakeholder list")
    max_end_states: int = Field(default=4, ge=3, le=5)
    num_paths_per_end_state: int = Field(default=2, ge=1, le=3)
    max_path_depth: int = Field(default=4, ge=3, le=5)
    style_prefix: Optional[str] = Field(
        default=None,
        description="Optional style prefix to control the style of image text generation (available only in Demo mode)"
    )


class DemoEndState(BaseModel):
    """Demo ending"""
    id: str
    label: str
    description: str
    probability: float
    key_indicators: List[str] = Field(default_factory=list)
    time_to_reach: Optional[str] = None
    desirability: Optional[float] = None  # LLM may return float.


class DemoNode(BaseModel):
    """Demo node"""
    id: str
    label: str
    description: str
    node_type: str  # "initial", "step", "end_state"
    probability: Optional[float] = None
    reality_status: str = "pending"
    end_state_id: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class DemoEdge(BaseModel):
    """Demo side"""
    id: str
    source: str
    target: str
    action_label: Optional[str] = None
    probability: Optional[float] = None


class DemoSimulateResponse(BaseModel):
    """Demo mode simulation response - Directly return complete image data"""
    success: bool
    end_states: List[DemoEndState] = Field(default_factory=list)
    nodes: List[DemoNode] = Field(default_factory=list)
    edges: List[DemoEdge] = Field(default_factory=list)
    end_states_count: int = 0
    paths_count: int = 0
    errors: List[str] = Field(default_factory=list)
    message: str = ""


# ============================================================================
# Helper Functions
# ============================================================================

def _safe_int(value: Any, min_val: int, max_val: int) -> int:
    """Convert security to integers, limit the range"""
    try:
        result = int(float(value))
        return max(min_val, min(max_val, result))
    except (TypeError, ValueError):
        return (min_val + max_val) // 2


def _format_background(bg: Dict[str, Any]) -> str:
    """Format background information as text"""
    parts = []

    if bg.get("current_status"):
        parts.append(f"**Current status**: {bg['current_status']}")

    if bg.get("core_conflict"):
        parts.append(f"**Core conflict**: {bg['core_conflict']}")

    if bg.get("technical_analysis"):
        parts.append(f"**Analysis**: {bg['technical_analysis']}")

    if bg.get("objectives"):
        objectives = bg["objectives"]
        if isinstance(objectives, list):
            objectives = ", ".join(objectives)
        parts.append(f"**Objectives**: {objectives}")

    return "\n\n".join(parts) if parts else ""


def _build_demo_graph_from_result(result) -> tuple[List[DemoEndState], List[DemoNode], List[DemoEdge]]:
    """
    Build diagram data in Demo format from SimulationResult.

    This is the core of the memory mode: directly construct the diagram from the LLM results, without going through the database.
    """
    end_states = []
    nodes = []
    edges = []

    # Build end_states
    for es_data in result.end_states:
        end_states.append(DemoEndState(
            id=es_data.get("id", str(uuid.uuid4())),
            label=es_data.get("label", ""),
            description=es_data.get("description", ""),
            probability=es_data.get("probability", 0),
            key_indicators=es_data.get("key_indicators", []),
            time_to_reach=es_data.get("time_to_reach"),
            desirability=es_data.get("desirability"),
        ))

    # Create initial node
    initial_node_id = str(uuid.uuid4())
    nodes.append(DemoNode(
        id=initial_node_id,
        label="Current status",
        description="Starting point",
        node_type="initial",
        probability=1.0,
        reality_status="happened",
    ))

    # Create endpoint mapping
    end_state_node_map = {}  # end_state_id -> node_id
    for es in end_states:
        node_id = str(uuid.uuid4())
        end_state_node_map[es.id] = node_id
        nodes.append(DemoNode(
            id=node_id,
            label=es.label,
            description=es.description,
            node_type="end_state",
            probability=es.probability,
            end_state_id=es.id,
        ))

    # Check if there is data after node reconstruction
    use_merged_graph = result.nodes and len(result.nodes) > 0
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

            metadata = node_data.get("extra_data", {})
            # Handle case where extra_data might be a JSON string
            if isinstance(metadata, str):
                try:
                    metadata = json.loads(metadata)
                except json.JSONDecodeError:
                    metadata = {}
            if node_data.get("is_key_decision"):
                metadata["is_key_decision"] = True
            if node_data.get("is_branch_point"):
                metadata["is_branch_point"] = True

            nodes.append(DemoNode(
                id=node_id,
                label=node_data.get("label", ""),
                description=node_data.get("description", ""),
                node_type=node_type,
                probability=node_data.get("probability"),
                end_state_id=node_data.get("end_state_id"),
                metadata=metadata if metadata else None,
            ))

        # The canonical graph already contains the virtual initial edge.
        for edge_data in result.edges:
            source_id = node_id_map.get(edge_data.get("source"))
            target_id = node_id_map.get(edge_data.get("target"))
            if not target_id:
                # It could be the final node.
                target_id = end_state_node_map.get(edge_data.get("target"))
            if source_id and target_id:
                edges.append(DemoEdge(
                    id=str(uuid.uuid4()),
                    source=source_id,
                    target=target_id,
                    probability=edge_data.get("probability"),
                ))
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

                metadata = {}
                if step.get("is_key_decision"):
                    metadata["is_key_decision"] = True

                nodes.append(DemoNode(
                    id=node_id,
                    label=step.get("label", ""),
                    description=step.get("description", ""),
                    node_type="step",
                    probability=step.get("probability"),
                    end_state_id=end_state_id,
                    metadata=metadata if metadata else None,
                ))

                edges.append(DemoEdge(
                    id=str(uuid.uuid4()),
                    source=prev_node_id,
                    target=node_id,
                    probability=step.get("probability"),
                ))

                prev_node_id = node_id

            # Connect to the endpoint node
            if end_state_id and end_state_id in end_state_node_map:
                edges.append(DemoEdge(
                    id=str(uuid.uuid4()),
                    source=prev_node_id,
                    target=end_state_node_map[end_state_id],
                ))

    return end_states, nodes, edges


# ============================================================================
# API Endpoints
# ============================================================================

@router.post("/extract", response_model=DemoExtractResponse)
async def demo_extract(request: DemoExtractRequest):
    """
    Demo mode project extraction - Not stored in the database

    Extract structured project data from user descriptions and return the results directly,
    Does not create any database records.
    """
    # Rendering extraction of Prompt
    current_date = datetime.now().strftime("%Y-%m-%d")
    try:
        prompt = render_prompt(
            PROMPT_PROJECT_EXTRACTION,
            user_context=request.user_context,
            current_date=current_date,
        )
    except Exception as e:
        logger.error(f"Failed to render extraction prompt: {e}")
        raise HTTPException(status_code=500, detail="The prompt could not be rendered.")

    # Call LLM
    llm_service = get_demo_llm_service()
    try:
        response = await llm_service.generate(
            prompt,
            expect_json=True,
            temperature=0.3,
            max_tokens=8192,
            timeout=90.0,
        )
    except Exception as e:
        logger.error(f"LLM extraction call failed: {e}")
        raise HTTPException(status_code=500, detail="AI service is temporarily unavailable.")

    if not response.success or not response.parsed_json:
        error_msg = response.error or "JSON parsing failed"
        logger.error(f"Demo extraction failed: {error_msg}")
        return DemoExtractResponse(
            success=False,
            warnings=[f"Extraction failed: {error_msg}. Please try again after providing more information."],
        )

    data = response.parsed_json

    # Convert stakeholder data
    stakeholders = []
    for s in data.get("stakeholders", []):
        try:
            leverage_data = s.get("leverage", {})
            resistance_data = s.get("resistance", {})
            relationship_data = s.get("relationship", {})

            stakeholders.append(DemoStakeholder(
                name=s.get("name", "Unknown"),
                leverage=_safe_int(leverage_data.get("value", 5), 0, 10),
                leverage_explanation=leverage_data.get("explanation", ""),
                resistance=_safe_int(resistance_data.get("value", 5), 0, 10),
                resistance_explanation=resistance_data.get("explanation", ""),
                relationship=_safe_int(relationship_data.get("value", 5), 0, 10),
                relationship_explanation=relationship_data.get("explanation", ""),
                hidden_agenda=s.get("hidden_agenda", ""),
            ))
        except Exception as e:
            logger.warning(f"Failed to parse stakeholder: {s}, error: {e}")
            continue

    # Format background text
    bg = data.get("project_background", {})
    background_text = _format_background(bg)

    # Get project name
    project_name_data = data.get("project_name", {})
    project_name = project_name_data.get("value", "") if isinstance(project_name_data, dict) else str(project_name_data)
    project_name_english = project_name_data.get("english") if isinstance(project_name_data, dict) else None

    logger.info(f"[Demo Extract] Successfully extracted project: {project_name}")

    return DemoExtractResponse(
        success=True,
        project_name=project_name,
        project_name_english=project_name_english,
        project_background=background_text,
        stakeholders=stakeholders,
        extraction_confidence=data.get("extraction_confidence", 0.5),
        warnings=data.get("warnings", []),
    )


@router.post("/simulate", response_model=DemoSimulateResponse)
async def demo_simulate(request: DemoSimulateRequest):
    """
    Demo mode simulation - Not stored in the database

    Run the complete LLM inference process (including node merging),
    Returns the complete image data directly, without creating any database records.
    """
    # Prepare stakeholders' data
    stakeholders = [
        {
            "name": s.name,
            "leverage": s.leverage,
            "resistance": s.resistance,
            "relationship": s.relationship,
            "hidden_agenda": s.hidden_agenda or "",
        }
        for s in request.stakeholders
    ]

    # Generate temporary project_id (used only internally for the LLM service, not stored)
    temp_project_id = f"demo-{uuid.uuid4()}"

    # Run simulation
    service = get_simulation_service()
    demo_llm_service = get_demo_llm_service()

    try:
        logger.info(f"[Demo Simulate] Starting simulation with {len(stakeholders)} stakeholders")
        with use_llm_service(demo_llm_service):
            result = await service.run_simulation(
                project_id=temp_project_id,
                context=request.context,
                stakeholders=stakeholders,
                max_end_states=request.max_end_states,
                num_paths_per_end_state=request.num_paths_per_end_state,
                max_path_depth=request.max_path_depth,
                mode="end_state_first",
                node_merger_service=NodeMergerService(llm_service=demo_llm_service),
                style_prefix=request.style_prefix,  # Transmit style prefix (only used in Demo mode)
            )
        logger.info(f"[Demo Simulate] Simulation completed: success={result.success}, end_states={len(result.end_states)}, paths={len(result.paths)}")
    except Exception as e:
        logger.error(f"Demo simulation failed: {e}", exc_info=True)
        return DemoSimulateResponse(
            success=False,
            errors=[str(e)],
            message="Simulation failed. Try again later.",
        )

    if not result.success:
        return DemoSimulateResponse(
            success=False,
            errors=result.errors,
            message="Simulation failed. Check the error details.",
        )

    # Build diagram data in the Demo format from the results (pure memory operation, not stored in the database)
    end_states, nodes, edges = _build_demo_graph_from_result(result)

    logger.info(f"[Demo Simulate] Final: {len(end_states)} end states, {len(nodes)} nodes, {len(edges)} edges")

    return DemoSimulateResponse(
        success=True,
        end_states=end_states,
        nodes=nodes,
        edges=edges,
        end_states_count=len(end_states),
        paths_count=len(result.paths),
        message=f"Generated {len(end_states)} end states and {len(nodes)} nodes.",
    )
