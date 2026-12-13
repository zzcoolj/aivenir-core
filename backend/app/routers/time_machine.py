"""
Time Machine API routing

Time machine function: Back tracing from historical dates to the present day for reasoning and reasoning.
Automatically create projects and run linear reasoning + AI Watcher loop.
"""

import asyncio
import logging
from datetime import date, datetime, timedelta
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from app.db.base import get_db, SessionLocal
from app.db import models
from app.services.time_machine_service import (
    TimeMachineService,
    TimeMachineConfig,
    get_time_machine_service,
)
from app.config_llm import TimeMachineDefaults

logger = logging.getLogger(__name__)

router = APIRouter()


# ============================================================================
# Request/Response Models
# ============================================================================

class TimeMachineStartRequest(BaseModel):
    """Start Time Machine request"""
    topic: str = Field(..., min_length=2, max_length=500, description="Search topic")
    context: str = Field(
        default="",
        max_length=4000,
        description="Optional background for the simulation. Search queries use the topic.",
    )
    start_date: date = Field(..., description="Start date")
    end_date: Optional[date] = Field(None, description="End date (default today)")
    step_interval_days: int = Field(
        default=TimeMachineDefaults.STEP_INTERVAL_DAYS,
        ge=1, le=30,
        description="Days per step",
    )
    max_branches_per_step: int = Field(
        default=TimeMachineDefaults.MAX_BRANCHES_PER_STEP,
        ge=1, le=5,
        description="Maximum number of branches per step",
    )
    confidence_threshold: float = Field(
        default=TimeMachineDefaults.CONFIDENCE_THRESHOLD,
        ge=0.1, le=1.0,
        description="Minimum confidence for a match",
    )
    search_language: str = Field(default="zh", pattern="^(zh|en)$")


class TimeMachineStartResponse(BaseModel):
    """Startup response"""
    success: bool
    run_id: str
    project_id: str
    total_steps: int
    message: str


class TimeMachineProgressResponse(BaseModel):
    """Progress query response"""
    run_id: str
    project_id: str
    status: str
    total_steps: int
    completed_steps: int
    current_time_cursor: Optional[datetime] = None
    total_tokens: int
    total_cost_usd: float
    total_marks: int
    total_no_match: int
    total_nodes: int
    total_edges: int
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    result_version_id: Optional[str] = None


class TimeMachineStepLogResponse(BaseModel):
    """Step log response"""
    step_number: int
    time_window_start: datetime
    time_window_end: datetime
    action: Optional[str] = None
    matched_node_id: Optional[str] = None
    match_confidence: float = 0.0
    search_summary: Optional[str] = None
    reasoning: Optional[str] = None
    new_nodes_count: int = 0
    frontier_count: int = 0
    tokens_used: int = 0
    cost_usd: float = 0.0


# ============================================================================
# API Endpoints
# ============================================================================

@router.post(
    "/time-machine/start",
    response_model=TimeMachineStartResponse,
    summary="Start the time machine",
)
async def start_time_machine(
    request: TimeMachineStartRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """
    Start Time Machine

    Automatically creates a linear reasoning project and then executes a time-back loop in the background.
    Return to project_id and run_id, which can be used to check the progress.
    """
    # 1. Parameter verification
    today = date.today()
    end_date = request.end_date or today

    if request.start_date >= end_date:
        raise HTTPException(400, "start_date must be before end_date")

    days_back = (today - request.start_date).days
    if days_back > TimeMachineDefaults.MAX_LOOKBACK_DAYS:
        raise HTTPException(
            400,
            f"start_date cannot be more than {TimeMachineDefaults.MAX_LOOKBACK_DAYS} days ago",
        )

    if end_date > today:
        raise HTTPException(400, "end_date cannot be in the future")

    # Calculate total steps
    total_days = (end_date - request.start_date).days
    # Same as TimeMachineService._calculate_time_steps: one is insufficient interval. The tail window of
    # is still counted as only one window, and you cannot report an additional step in the startup response.
    total_steps = (total_days + request.step_interval_days - 1) // request.step_interval_days

    if total_steps > TimeMachineDefaults.MAX_TOTAL_STEPS:
        raise HTTPException(
            400,
            f"Too many steps ({total_steps}). Maximum is {TimeMachineDefaults.MAX_TOTAL_STEPS}. "
            f"Increase step_interval_days or reduce date range.",
        )

    # 2. Automatically create linear reasoning projects
    project = models.Project(
        name=f"[Time Machine] {request.topic[:50]}",
        context=(
            f"{request.context.strip() or request.topic}\n\n"
            f"Time range: {request.start_date} to {end_date}"
        ),
        reasoning_mode="linear",
    )
    db.add(project)
    db.flush()

    # Create LinearSimulationConfig
    linear_config = models.LinearSimulationConfig(
        project_id=project.id,
        max_total_steps=100,  # No step limit
        max_branches_per_step=request.max_branches_per_step,
        merge_frequency=0,  # Default disable merge
        is_public_info_mode=True,
        topic=request.topic,
    )
    db.add(linear_config)

    # 3. Create TimeMachineRun record
    run = models.TimeMachineRun(
        project_id=project.id,
        start_date=datetime.combine(request.start_date, datetime.min.time()),
        end_date=datetime.combine(end_date, datetime.min.time()),
        step_interval_days=request.step_interval_days,
        max_branches_per_step=request.max_branches_per_step,
        topic=request.topic,
        confidence_threshold=request.confidence_threshold,
        search_language=request.search_language,
        status="pending",
        total_steps=total_steps,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    db.refresh(project)

    project_id = project.id
    run_id = run.id

    logger.info(
        f"[TimeMachine] Created project {project_id} and run {run_id} "
        f"({total_steps} steps)"
    )

    # 4. Start background tasks
    async def run_time_machine():
        db_session = SessionLocal()
        try:
            service = get_time_machine_service()
            tm_config = TimeMachineConfig(
                start_date=request.start_date,
                end_date=end_date,
                step_interval_days=request.step_interval_days,
                max_branches_per_step=request.max_branches_per_step,
                topic=request.topic,
                context=request.context,
                confidence_threshold=request.confidence_threshold,
                search_language=request.search_language,
            )
            await service.execute(
                project_id=project_id,
                config=tm_config,
                run_id=run_id,
                db=db_session,
            )
        except Exception as e:
            logger.error(f"[TimeMachine] Background task failed: {e}", exc_info=True)
            db_session.rollback()
            # Update run status
            run_record = db_session.query(models.TimeMachineRun).filter(
                models.TimeMachineRun.id == run_id
            ).first()
            if run_record:
                run_record.status = "failed"
                run_record.error_message = str(e)[:2000]
                run_record.completed_at = datetime.utcnow()
                db_session.commit()
        finally:
            db_session.close()

    background_tasks.add_task(run_time_machine)

    return TimeMachineStartResponse(
        success=True,
        run_id=run_id,
        project_id=project_id,
        total_steps=total_steps,
        message=f"Time Machine started for '{request.topic}' ({total_steps} steps)",
    )


@router.get(
    "/time-machine/runs/{run_id}",
    response_model=TimeMachineProgressResponse,
    summary="Check execution progress",
)
async def get_time_machine_progress(
    run_id: str,
    db: Session = Depends(get_db),
):
    """Check Time Machine execution progress"""
    run = db.query(models.TimeMachineRun).filter(
        models.TimeMachineRun.id == run_id
    ).first()

    if not run:
        raise HTTPException(404, "Time Machine run not found")

    return TimeMachineProgressResponse(
        run_id=run.id,
        project_id=run.project_id,
        status=run.status,
        total_steps=run.total_steps or 0,
        completed_steps=run.completed_steps or 0,
        current_time_cursor=run.current_time_cursor,
        total_tokens=run.total_tokens or 0,
        total_cost_usd=run.total_cost_usd or 0.0,
        total_marks=run.total_marks or 0,
        total_no_match=run.total_no_match or 0,
        total_nodes=run.total_nodes or 0,
        total_edges=run.total_edges or 0,
        error_message=run.error_message,
        started_at=run.started_at,
        completed_at=run.completed_at,
        result_version_id=run.result_version_id,
    )


@router.get(
    "/time-machine/runs/{run_id}/steps",
    response_model=List[TimeMachineStepLogResponse],
    summary="Get step log",
)
async def get_time_machine_steps(
    run_id: str,
    db: Session = Depends(get_db),
):
    """Get the step details of the Time Machine execution"""
    run = db.query(models.TimeMachineRun).filter(
        models.TimeMachineRun.id == run_id
    ).first()

    if not run:
        raise HTTPException(404, "Time Machine run not found")

    steps = db.query(models.TimeMachineStepLog).filter(
        models.TimeMachineStepLog.run_id == run_id
    ).order_by(models.TimeMachineStepLog.step_number).all()

    return [
        TimeMachineStepLogResponse(
            step_number=s.step_number,
            time_window_start=s.time_window_start,
            time_window_end=s.time_window_end,
            action=s.action,
            matched_node_id=s.matched_node_id,
            match_confidence=s.match_confidence or 0.0,
            search_summary=s.search_summary,
            reasoning=s.reasoning,
            new_nodes_count=s.new_nodes_count or 0,
            frontier_count=s.frontier_count or 0,
            tokens_used=s.tokens_used or 0,
            cost_usd=s.cost_usd or 0.0,
        )
        for s in steps
    ]


@router.post(
    "/time-machine/runs/{run_id}/cancel",
    summary="Cancel execution",
)
async def cancel_time_machine_run(
    run_id: str,
    db: Session = Depends(get_db),
):
    """Cancel the currently running Time Machine"""
    run = db.query(models.TimeMachineRun).filter(
        models.TimeMachineRun.id == run_id
    ).first()

    if not run:
        raise HTTPException(404, "Time Machine run not found")

    if run.status not in ("pending", "running"):
        raise HTTPException(400, f"Cannot cancel run with status '{run.status}'")

    run.status = "cancelled"
    run.completed_at = datetime.utcnow()
    db.commit()

    return {"success": True, "message": "Time Machine run cancelled"}


@router.get(
    "/time-machine/runs",
    response_model=List[TimeMachineProgressResponse],
    summary="List all time machine operation records",
)
async def list_time_machine_runs(
    limit: int = 10,
    project_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """List all Time Machine logs"""
    query = db.query(models.TimeMachineRun)
    if project_id:
        query = query.filter(models.TimeMachineRun.project_id == project_id)
    runs = query.order_by(
        models.TimeMachineRun.created_at.desc()
    ).limit(limit).all()

    return [
        TimeMachineProgressResponse(
            run_id=r.id,
            project_id=r.project_id,
            status=r.status,
            total_steps=r.total_steps or 0,
            completed_steps=r.completed_steps or 0,
            current_time_cursor=r.current_time_cursor,
            total_tokens=r.total_tokens or 0,
            total_cost_usd=r.total_cost_usd or 0.0,
            total_marks=r.total_marks or 0,
            total_no_match=r.total_no_match or 0,
            total_nodes=r.total_nodes or 0,
            total_edges=r.total_edges or 0,
            error_message=r.error_message,
            started_at=r.started_at,
            completed_at=r.completed_at,
            result_version_id=r.result_version_id,
        )
        for r in runs
    ]
