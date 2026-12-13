"""
Forecast API Router - Independent final prediction API

Predict possible long-term end state scenarios based on complete information from the current tree.
It is not bound to specific nodes, but an analysis of the overall situation.
"""

import json
import logging
from datetime import datetime
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db import models as db_models
from app.models.forecast import (
    ForecastRequest,
    ForecastResponse,
    ForecastScenario,
)
from app.services.forecast_service import get_forecast_service
from app.exceptions import AivenirException, ErrorCode

logger = logging.getLogger(__name__)

router = APIRouter()


def _get_project_or_404(db: Session, project_id: str) -> db_models.Project:
    """Get project or throw 404."""
    project = db.query(db_models.Project).filter(
        db_models.Project.id == project_id
    ).first()
    if not project:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    return project


@router.post(
    "/projects/{project_id}/linear/forecast",
    response_model=ForecastResponse,
    summary="Generate final prediction",
    description="Predict possible long-term end state scenarios based on complete information from the current tree."
)
async def generate_forecast(
    project_id: str,
    request: ForecastRequest = None,
    db: Session = Depends(get_db),
):
    """
    Generate independent final outcome prediction analysis

    - Not bound to a specific node
    - Information analysis based on the information of the whole tree
    - Output multiple possible ending scenarios and their probabilities
    """
    logger.info(f"Generating forecast for project {project_id}")

    # Get the project
    project = _get_project_or_404(db, project_id)

    # Verification is a linear reasoning mode.
    if project.reasoning_mode != "linear":
        raise AivenirException(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=ErrorCode.VALIDATION_ERROR,
            message="Forecast is only available for linear reasoning mode",
        )

    # Get linear reasoning configuration
    config = db.query(db_models.LinearSimulationConfig).filter(
        db_models.LinearSimulationConfig.project_id == project_id
    ).first()

    if not config:
        raise AivenirException(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.SIMULATION_NOT_FOUND,
            message="Linear reasoning not initialized. Call /linear/start first.",
        )

    # Read nodes and edges from version snapshots
    nodes_data = []
    edges_data = []

    if project.current_version_id:
        version = db.query(db_models.GraphVersion).filter(
            db_models.GraphVersion.id == project.current_version_id
        ).first()

        if version and version.snapshot_data:
            snapshot = json.loads(version.snapshot_data)
            nodes_data = snapshot.get("nodes", [])
            edges_data = snapshot.get("edges", [])

    if not nodes_data:
        raise AivenirException(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.SIMULATION_NOT_FOUND,
            message="No nodes in the tree. Run advance first.",
        )

    # Linear Forecast receives names only; no interpersonal scores or hidden agendas.
    if project.linear_input:
        stakeholders = [{"name": e["label"]} for e in
            project.linear_input.get("knowledge_graph", {}).get("nodes", []) if e["type"] == "Actor"]
    else:
        stakeholders = [{"name": s.name} for s in project.stakeholders]

    # Get real checkpoints
    checkpoints = db.query(db_models.RealityCheckpoint).filter(
        db_models.RealityCheckpoint.project_id == project_id
    ).order_by(db_models.RealityCheckpoint.marked_at.desc()).limit(10).all()

    reality_checkpoints = [
        {
            "node_id": cp.node_id,
            "outcome_type": cp.outcome_type,
            "user_notes": cp.user_notes,
            "new_facts": cp.new_facts,
        }
        for cp in checkpoints
    ]

    # Analyze frontier
    frontier = json.loads(config.current_frontier or "[]")

    # Call the service to generate predictions
    service = get_forecast_service()
    req = request or ForecastRequest()

    result = await service.generate_forecast(
        project_id=project_id,
        context=project.context,
        stakeholders=stakeholders,
        nodes=nodes_data,
        edges=edges_data,
        frontier=frontier,
        reality_checkpoints=reality_checkpoints,
        current_step=config.current_step,
        num_scenarios=req.num_scenarios,
    )

    if not result.success:
        raise AivenirException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code=ErrorCode.LLM_API_ERROR,
            message=f"Forecast generation failed: {result.error}",
        )

    # Build response
    scenarios = [
        ForecastScenario(
            id=s.get("id", f"scenario_{i}"),
            title=s.get("title", ""),
            description=s.get("description", ""),
            probability=s.get("probability", 0.0),
            time_horizon=s.get("time_horizon", ""),
            key_drivers=s.get("key_drivers", []),
            early_signals=s.get("early_signals", []),
            impact_assessment=s.get("impact_assessment", ""),
        )
        for i, s in enumerate(result.scenarios)
    ]

    return ForecastResponse(
        success=True,
        forecast_id=result.forecast_id,
        project_id=project_id,
        generated_at=datetime.utcnow(),
        scenarios=scenarios,
        analysis_summary=result.analysis_summary,
        methodology_note=result.methodology_note,
        tokens_used=result.tokens_used,
        cost_usd=result.cost_usd,
    )
