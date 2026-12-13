"""
Reality Watcher API Router

An automated real-time monitoring function specifically designed for linear simulation modes.
Does not affect the priority mode for the final outcome.
"""

import json
import logging
from typing import Optional, List
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Query
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from app.db.base import get_db
from app.db import models
from app.services.reality_watcher_service import (
    get_reality_watcher_service,
    execute_reality_watch,
    WatchRunResult,
)
from app.exceptions import ProjectNotFoundException, AivenirException, ErrorCode

logger = logging.getLogger(__name__)

router = APIRouter()


# ============================================================================
# Request/Response Models
# ============================================================================

class WatcherConfigCreate(BaseModel):
    """Create/Update Watcher configuration"""
    schedule_type: str = Field(default="interval", pattern="^(interval|cron)$")
    interval_hours: int = Field(default=6, ge=1, le=168)
    cron_expression: Optional[str] = None
    confidence_threshold: float = Field(default=0.7, ge=0.3, le=1.0)
    search_keywords: Optional[List[str]] = None
    search_language: str = Field(default="zh")
    monthly_budget_usd: float = Field(default=10.0, ge=0.1, le=100.0)


class WatcherConfigResponse(BaseModel):
    """Watcher configuration response"""
    id: str
    project_id: str
    is_enabled: bool
    schedule_type: str
    interval_hours: int
    cron_expression: Optional[str]
    confidence_threshold: float
    search_keywords: Optional[List[str]]
    search_language: str
    monthly_budget_usd: float
    current_month_cost: float
    last_run_at: Optional[datetime]
    next_run_at: Optional[datetime]
    total_runs: int
    total_marks: int
    total_branches_added: int
    automatic_available: bool = False

    class Config:
        from_attributes = True


class WatcherRunResponse(BaseModel):
    """Execution record response"""
    id: str
    project_id: str
    status: str
    started_at: datetime
    completed_at: Optional[datetime]
    frontier_count: int
    tokens_used: int
    cost_usd: float
    action: Optional[str]
    marked_node_id: Optional[str]
    added_node_id: Optional[str]
    reason: Optional[str]
    error_message: Optional[str]
    auto_advance_status: Optional[str] = None
    run_data: Optional[dict] = None

    class Config:
        from_attributes = True


class TriggerResponse(BaseModel):
    """Manual trigger response"""
    success: bool
    run_id: str
    message: str


def _read_run_data(run):
    try: return json.loads(run.run_data) if run.run_data else None
    except (ValueError, TypeError): return None


def _get_auto_advance_status(run: models.RealityWatcherRun) -> Optional[str]:
    """Read optional recovery state from append-only Watcher run metadata."""
    if not run.run_data:
        return None
    try:
        return json.loads(run.run_data).get("auto_advance_status")
    except json.JSONDecodeError:
        logger.warning("Watcher run %s has invalid run_data", run.id)
        return None


def _watcher_run_response(run: models.RealityWatcherRun) -> WatcherRunResponse:
    return WatcherRunResponse(
        id=run.id,
        project_id=run.project_id,
        status=run.status or "pending",
        started_at=run.started_at,
        completed_at=run.completed_at,
        frontier_count=run.frontier_count or 0,
        tokens_used=run.tokens_used or 0,
        cost_usd=run.cost_usd or 0.0,
        action=run.action,
        marked_node_id=run.marked_node_id,
        added_node_id=run.added_node_id,
        reason=run.reason,
        error_message=run.error_message,
        auto_advance_status=_get_auto_advance_status(run),
        run_data=_read_run_data(run),
    )


class EnableDisableResponse(BaseModel):
    """Enable/disable response"""
    success: bool
    is_enabled: bool
    message: str


# ============================================================================
# Helper Functions
# ============================================================================

def _get_project_or_404(db: Session, project_id: str) -> models.Project:
    """Get project or return 404."""
    project = db.query(models.Project).filter(
        models.Project.id == project_id
    ).first()
    if not project:
        raise ProjectNotFoundException(project_id)
    return project


def _get_or_create_config(
    db: Session,
    project_id: str,
    create_data: Optional[WatcherConfigCreate] = None,
) -> models.RealityWatcherConfig:
    """Get or create Watcher configuration"""
    config = db.query(models.RealityWatcherConfig).filter(
        models.RealityWatcherConfig.project_id == project_id
    ).first()

    if config:
        return config

    # Create a new configuration
    data = create_data or WatcherConfigCreate()
    config = models.RealityWatcherConfig(
        project_id=project_id,
        is_enabled=False,
        schedule_type=data.schedule_type,
        interval_hours=data.interval_hours,
        cron_expression=data.cron_expression,
        confidence_threshold=data.confidence_threshold,
        search_keywords=json.dumps(data.search_keywords) if data.search_keywords else None,
        search_language=data.search_language,
        monthly_budget_usd=data.monthly_budget_usd,
        current_month_cost=0.0,
    )
    db.add(config)
    db.commit()
    db.refresh(config)
    return config


def _config_to_response(config: models.RealityWatcherConfig) -> WatcherConfigResponse:
    """Convert configuration model to response"""
    search_keywords = None
    if config.search_keywords:
        try:
            search_keywords = json.loads(config.search_keywords)
        except json.JSONDecodeError:
            pass

    return WatcherConfigResponse(
        id=config.id,
        project_id=config.project_id,
        is_enabled=config.is_enabled,
        schedule_type=config.schedule_type or "interval",
        interval_hours=config.interval_hours or 6,
        cron_expression=config.cron_expression,
        confidence_threshold=config.confidence_threshold or 0.7,
        search_keywords=search_keywords,
        search_language=config.search_language or "zh",
        monthly_budget_usd=config.monthly_budget_usd or 10.0,
        current_month_cost=config.current_month_cost or 0.0,
        last_run_at=config.last_run_at,
        next_run_at=config.next_run_at,
        total_runs=config.total_runs or 0,
        total_marks=config.total_marks or 0,
        total_branches_added=config.total_branches_added or 0,
        automatic_available=bool(config.project and config.project.linear_input),
    )


# ============================================================================
# API Endpoints
# ============================================================================

@router.post(
    "/projects/{project_id}/watcher/config",
    response_model=WatcherConfigResponse,
    summary="Create or update Watcher configuration",
)
async def create_or_update_watcher_config(
    project_id: str,
    config_data: WatcherConfigCreate,
    db: Session = Depends(get_db),
):
    """
    Create or update the Reality Watcher configuration for a project

    Note:
    - Can only be used for projects in linear extrapolation mode.
    - You can also modify the configuration while the Agent is running, and it will take effect when executed next time.
    """
    # The verification project exists and is in linear mode.
    project = _get_project_or_404(db, project_id)

    if project.reasoning_mode != "linear":
        raise AivenirException(
            code=ErrorCode.VALIDATION_ERROR,
            message="Reality Watcher only works with linear reasoning mode",
        )

    # Get or create configuration
    config = _get_or_create_config(db, project_id)

    # Update configuration
    config.schedule_type = config_data.schedule_type
    config.interval_hours = config_data.interval_hours
    config.cron_expression = config_data.cron_expression
    config.confidence_threshold = config_data.confidence_threshold
    config.search_keywords = json.dumps(config_data.search_keywords) if config_data.search_keywords else None
    config.search_language = config_data.search_language
    config.monthly_budget_usd = config_data.monthly_budget_usd
    config.updated_at = datetime.utcnow()

    db.commit()
    db.refresh(config)

    return _config_to_response(config)


@router.get(
    "/projects/{project_id}/watcher/config",
    response_model=WatcherConfigResponse,
    summary="Get Watcher configuration",
)
async def get_watcher_config(
    project_id: str,
    db: Session = Depends(get_db),
):
    """Get the project's Reality Watcher configuration"""
    project = _get_project_or_404(db, project_id)

    config = db.query(models.RealityWatcherConfig).filter(
        models.RealityWatcherConfig.project_id == project_id
    ).first()

    if not config:
        # Return to default configuration (but not saved to the database)
        config = _get_or_create_config(db, project_id)

    return _config_to_response(config)


@router.post(
    "/projects/{project_id}/watcher/enable",
    response_model=EnableDisableResponse,
    summary="Enable Watcher",
)
async def enable_watcher(
    project_id: str,
    db: Session = Depends(get_db),
):
    """
    KG linear charts will be automatically checked at the end of this round; the old charts will remain for manual checking.
    """
    project = _get_project_or_404(db, project_id)

    if project.reasoning_mode != "linear":
        raise AivenirException(
            code=ErrorCode.VALIDATION_ERROR,
            message="Reality Watcher only works with linear reasoning mode",
        )

    config = _get_or_create_config(db, project_id)
    if project.linear_input:
        from app.services.linear_watcher_service import current_state, check_due_at
        try:
            _, _, _, _, window = current_state(project, db)
            config.next_run_at = check_due_at(window)
        except ValueError as exc:
            raise HTTPException(409, str(exc))
    config.is_enabled = True
    config.updated_at = datetime.utcnow()

    db.commit()

    return EnableDisableResponse(
        success=True,
        is_enabled=True,
        message="Automatic checks are enabled when the Watcher is due." if project.linear_input else "Watcher configuration saved. Automatic scheduling is not available.",
    )


@router.post(
    "/projects/{project_id}/watcher/disable",
    response_model=EnableDisableResponse,
    summary="Disable Watcher",
)
async def disable_watcher(
    project_id: str,
    db: Session = Depends(get_db),
):
    """
    Preserve compatible endpoints that have old Watcher disabled tags.
    """
    project = _get_project_or_404(db, project_id)

    config = db.query(models.RealityWatcherConfig).filter(
        models.RealityWatcherConfig.project_id == project_id
    ).first()

    if not config:
        raise HTTPException(
            status_code=404,
            detail="Watcher config not found",
        )

    config.is_enabled = False
    config.next_run_at = None
    config.updated_at = datetime.utcnow()

    db.commit()

    return EnableDisableResponse(
        success=True,
        is_enabled=False,
        message="Watcher configuration saved. Manual reality checks remain available.",
    )


@router.post(
    "/projects/{project_id}/watcher/trigger",
    response_model=TriggerResponse,
    summary="Manual trigger once execution",
)
async def trigger_watcher_run(
    project_id: str,
    background_tasks: BackgroundTasks,
    through_date: Optional[date] = Query(None, description='KG only: check through this UTC date, not later than today'),
    db: Session = Depends(get_db),
):
    """
    Manually trigger one Reality Watch execution

    Used for testing or to verify functionality before configuration
    """
    project = _get_project_or_404(db, project_id)

    if project.reasoning_mode != "linear":
        raise AivenirException(
            code=ErrorCode.VALIDATION_ERROR,
            message="Reality Watcher only works with linear reasoning mode",
        )

    if project.linear_input:
        from app.services.linear_watcher_service import current_state, check_due_at, uses_kg_watcher
        try:
            _, snapshot, _, linear_config, window = current_state(project, db)
            if datetime.utcnow() < check_due_at(window):
                raise HTTPException(409, "This check is not due yet. Try again after the check window ends.")
            if through_date and (through_date>datetime.utcnow().date() or through_date<date.fromisoformat(window['end'])):
                raise HTTPException(422, 'The check cutoff must be between the end of this window and today in UTC.')
            if snapshot.get('watcher_check', {}).get('step') == linear_config.current_step:
                raise HTTPException(409, "This window has already been checked. Retry generation for the next round.")
        except ValueError as exc:
            if not project.current_version_id or uses_kg_watcher(project, db):
                raise HTTPException(409, str(exc))

    if through_date and not project.linear_input:
        raise HTTPException(422, 'Only KG linear projects support a check-through date')

    active_run = db.query(models.RealityWatcherRun).filter(
        models.RealityWatcherRun.project_id == project_id,
        models.RealityWatcherRun.status.in_(("pending", "running")),
    ).first()
    if active_run:
        raise HTTPException(
            status_code=409,
            detail="A Watcher run is already pending or running for this project",
        )

    # Ensure the configuration exists
    config = _get_or_create_config(db, project_id)

    # Create execution records
    run = models.RealityWatcherRun(
        config_id=config.id,
        project_id=project_id,
        status="pending",
        started_at=datetime.utcnow(),
        run_data=json.dumps({"base_version_id": project.current_version_id, **({"through_date": through_date.isoformat()} if through_date else {})}),
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    # Extract ID into a regular string to avoid background tasks accessing ORM objects that have been detached from the session.
    run_id = str(run.id)
    config_id = str(config.id)

    background_tasks.add_task(execute_watcher_run, project_id, run_id, config_id)

    return TriggerResponse(
        success=True,
        run_id=run_id,
        message="Watch run triggered in background",
    )


@router.get(
    "/projects/{project_id}/watcher/runs",
    response_model=List[WatcherRunResponse],
    summary="Get execution history",
)
async def get_watcher_runs(
    project_id: str,
    limit: int = 20,
    offset: int = 0,
    db: Session = Depends(get_db),
):
    """Get the execution history of Reality Watcher"""
    _get_project_or_404(db, project_id)

    runs = db.query(models.RealityWatcherRun).filter(
        models.RealityWatcherRun.project_id == project_id
    ).order_by(
        models.RealityWatcherRun.started_at.desc()
    ).offset(offset).limit(limit).all()

    return [_watcher_run_response(r) for r in runs]


@router.get(
    "/projects/{project_id}/watcher/runs/{run_id}",
    response_model=WatcherRunResponse,
    summary="Get details of the one-time execution",
)
async def get_watcher_run_detail(
    project_id: str,
    run_id: str,
    db: Session = Depends(get_db),
):
    """Get detailed information for one-time execution"""
    _get_project_or_404(db, project_id)

    run = db.query(models.RealityWatcherRun).filter(
        models.RealityWatcherRun.id == run_id,
        models.RealityWatcherRun.project_id == project_id,
    ).first()

    if not run:
        raise HTTPException(
            status_code=404,
            detail="Run not found",
        )

    return _watcher_run_response(run)


# ============================================================================
# Suggestion API Endpoints (Reality-driven mode)
# ============================================================================

class WatcherSuggestionResponse(BaseModel):
    """Recommended response"""
    id: str
    project_id: str
    run_id: str
    suggestion_type: str
    suggested_label: str
    suggested_description: Optional[str]
    search_evidence: Optional[List[dict]]
    related_node_ids: Optional[List[str]]
    status: str
    resolved_at: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True


class AcceptSuggestionRequest(BaseModel):
    """Accept suggestion requests"""
    # Users can modify the content of the suggestions.
    label: Optional[str] = None
    description: Optional[str] = None


class AcceptSuggestionResponse(BaseModel):
    """Accept suggestions and respond"""
    success: bool
    suggestion_id: str
    created_node_id: str
    message: str


class IgnoreSuggestionResponse(BaseModel):
    """Ignore suggested response"""
    success: bool
    suggestion_id: str
    message: str


@router.get(
    "/projects/{project_id}/watcher/suggestions",
    response_model=List[WatcherSuggestionResponse],
    summary="Get pending suggestions",
)
async def get_watcher_suggestions(
    project_id: str,
    status: str = "pending",  # 'pending' | 'accepted' | 'ignored' | 'all'
    limit: int = 20,
    db: Session = Depends(get_db),
):
    """
    Get the suggestion list generated by AI Watcher

    When the reality does not match any prediction nodes, AI Watcher will create suggestions instead of directly adding nodes.
    Users need to clearly accept or ignore these suggestions.
    """
    _get_project_or_404(db, project_id)

    query = db.query(models.WatcherSuggestion).filter(
        models.WatcherSuggestion.project_id == project_id
    )

    if status != "all":
        query = query.filter(models.WatcherSuggestion.status == status)

    suggestions = query.order_by(
        models.WatcherSuggestion.created_at.desc()
    ).limit(limit).all()

    result = []
    for s in suggestions:
        # Parse the JSON field
        search_evidence = None
        if s.search_evidence:
            try:
                search_evidence = json.loads(s.search_evidence)
            except json.JSONDecodeError:
                pass

        related_node_ids = None
        if s.related_node_ids:
            try:
                related_node_ids = json.loads(s.related_node_ids)
            except json.JSONDecodeError:
                pass

        result.append(WatcherSuggestionResponse(
            id=s.id,
            project_id=s.project_id,
            run_id=s.run_id,
            suggestion_type=s.suggestion_type,
            suggested_label=s.suggested_label,
            suggested_description=s.suggested_description,
            search_evidence=search_evidence,
            related_node_ids=related_node_ids,
            status=s.status,
            resolved_at=s.resolved_at,
            created_at=s.created_at,
        ))

    return result


@router.post(
    "/projects/{project_id}/watcher/suggestions/{suggestion_id}/accept",
    response_model=AcceptSuggestionResponse,
    summary="Accept suggestions",
)
async def accept_watcher_suggestion(
    project_id: str,
    suggestion_id: str,
    request: AcceptSuggestionRequest = None,
    db: Session = Depends(get_db),
):
    """
    Accept AI Watcher's suggestions

    After acceptance:
    1. Create a new node (status is pending, and the user needs to mark it as happened again)
    2. Update the suggested status to accepted.
    3. Record the log
    """
    from app.routers.linear import _add_branch_internal

    project = _get_project_or_404(db, project_id)

    suggestion = db.query(models.WatcherSuggestion).filter(
        models.WatcherSuggestion.id == suggestion_id,
        models.WatcherSuggestion.project_id == project_id,
    ).first()

    if not suggestion:
        raise HTTPException(status_code=404, detail="Suggestion not found")

    if suggestion.status != "pending":
        raise HTTPException(
            status_code=400,
            detail=f"Suggestion already {suggestion.status}",
        )

    # Content or original suggestions modified by the user
    label = (request.label if request and request.label else suggestion.suggested_label)
    description = (request.description if request and request.description else suggestion.suggested_description)

    # Call the internal function for adding branches
    try:
        result = await _add_branch_internal(
            db=db,
            project=project,
            label=label,
            description=description,
            source="watcher_suggestion",
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to add node: {e}")

    # Update suggestion status
    suggestion.status = "accepted"
    suggestion.resolved_at = datetime.utcnow()
    suggestion.resolved_by = "user"
    suggestion.created_node_id = result["node_id"]

    # Record run_data (if any) of the watcher run.
    run = db.query(models.RealityWatcherRun).filter(
        models.RealityWatcherRun.id == suggestion.run_id
    ).first()

    if run:
        try:
            run_data = json.loads(run.run_data) if run.run_data else {}
        except json.JSONDecodeError:
            logger.warning("Watcher run %s has invalid run_data; replacing it", run.id)
            run_data = {}
        run_data["suggestion_accepted"] = {
            "suggestion_id": suggestion_id,
            "created_node_id": result["node_id"],
            "accepted_at": datetime.utcnow().isoformat(),
        }
        run.run_data = json.dumps(run_data, ensure_ascii=False)

    db.commit()

    logger.info(f"[Suggestion] Accepted suggestion {suggestion_id}, created node {result['node_id']}")

    return AcceptSuggestionResponse(
        success=True,
        suggestion_id=suggestion_id,
        created_node_id=result["node_id"],
        message=f"Suggestion accepted. New node '{label}' created (pending status).",
    )


@router.post(
    "/projects/{project_id}/watcher/suggestions/{suggestion_id}/ignore",
    response_model=IgnoreSuggestionResponse,
    summary="Ignore suggestions",
)
async def ignore_watcher_suggestion(
    project_id: str,
    suggestion_id: str,
    db: Session = Depends(get_db),
):
    """
    Ignore the suggestions from AI Watcher

    After ignoring:
    1. Update the suggested status to ignored.
    2. Record the log
    3. It is recommended to disappear from the front-end interface.
    """
    _get_project_or_404(db, project_id)

    suggestion = db.query(models.WatcherSuggestion).filter(
        models.WatcherSuggestion.id == suggestion_id,
        models.WatcherSuggestion.project_id == project_id,
    ).first()

    if not suggestion:
        raise HTTPException(status_code=404, detail="Suggestion not found")

    if suggestion.status != "pending":
        raise HTTPException(
            status_code=400,
            detail=f"Suggestion already {suggestion.status}",
        )

    # Update suggestion status
    suggestion.status = "ignored"
    suggestion.resolved_at = datetime.utcnow()
    suggestion.resolved_by = "user"

    # Recorded run_data for the watcher run.
    run = db.query(models.RealityWatcherRun).filter(
        models.RealityWatcherRun.id == suggestion.run_id
    ).first()

    if run:
        try:
            run_data = json.loads(run.run_data) if run.run_data else {}
        except json.JSONDecodeError:
            logger.warning("Watcher run %s has invalid run_data; replacing it", run.id)
            run_data = {}
        run_data["suggestion_ignored"] = {
            "suggestion_id": suggestion_id,
            "ignored_at": datetime.utcnow().isoformat(),
        }
        run.run_data = json.dumps(run_data, ensure_ascii=False)

    db.commit()

    logger.info(f"[Suggestion] Ignored suggestion {suggestion_id}")

    return IgnoreSuggestionResponse(
        success=True,
        suggestion_id=suggestion_id,
        message="Suggestion ignored.",
    )


async def execute_watcher_run(project_id: str, run_id: str, config_id: str):
    from app.db.base import SessionLocal
    with SessionLocal() as session:
        try:
            run_record = session.query(models.RealityWatcherRun).filter(
                models.RealityWatcherRun.id == run_id
            ).first()
            if run_record:
                run_record.status = "running"
                session.commit()

            result = await execute_reality_watch(project_id, session, run_id)

            # Update execution record
            run_record = session.query(models.RealityWatcherRun).filter(
                models.RealityWatcherRun.id == run_id
            ).first()

            if run_record:
                run_record.status = "completed" if result.success else "failed"
                run_record.completed_at = datetime.utcnow()
                run_record.action = result.action
                run_record.marked_node_id = result.node_id
                run_record.added_node_id = result.new_node_id
                run_record.reason = result.reason
                run_record.tokens_used = result.tokens_used
                run_record.cost_usd = result.cost_usd
                run_record.error_message = result.error

                run_data = {}
                if run_record.run_data:
                    try:
                        run_data = json.loads(run_record.run_data)
                    except json.JSONDecodeError:
                        logger.warning(
                            "Watcher run %s has invalid run_data; replacing it",
                            run_id,
                        )
                if result.suggestion_id:
                    run_data["suggestion_id"] = result.suggestion_id
                if result.auto_advance_status:
                    run_data["auto_advance_status"] = result.auto_advance_status
                if run_data:
                    run_record.run_data = json.dumps(run_data, ensure_ascii=False)

                # Update configuration statistics
                config_record = session.query(models.RealityWatcherConfig).filter(
                    models.RealityWatcherConfig.id == config_id
                ).first()
                if config_record:
                    if config_record.project.linear_input:
                        from app.services.linear_watcher_service import current_state, check_due_at
                        try:
                            _, snapshot, _, linear, window = current_state(config_record.project, session)
                            config_record.next_run_at = check_due_at(window) if result.success and snapshot.get('watcher_check', {}).get('step') != linear.current_step else None
                        except ValueError:
                            config_record.next_run_at = None
                    config_record.last_run_at = datetime.utcnow()
                    config_record.total_runs = (config_record.total_runs or 0) + 1
                    config_record.current_month_cost = (
                        (config_record.current_month_cost or 0) + result.cost_usd
                    )
                    if result.action in {"marked", "marked_and_advanced", "validated"}:
                        config_record.total_marks = (config_record.total_marks or 0) + (result.marked_count if result.marked_count is not None else 1)
                    elif result.action == "added_branch":
                        config_record.total_branches_added = (
                            (config_record.total_branches_added or 0) + 1
                        )

                session.commit()

        except Exception as e:
            logger.error(f"Watch run failed: {e}", exc_info=True)
            run_record = session.query(models.RealityWatcherRun).filter(
                models.RealityWatcherRun.id == run_id
            ).first()
            if run_record:
                run_record.status = "failed"
                run_record.completed_at = datetime.utcnow()
                run_record.error_message = str(e)
                session.commit()
