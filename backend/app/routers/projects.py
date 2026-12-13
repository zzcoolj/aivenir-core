"""
Project management API routing
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from typing import List
import json

from app.db.base import get_db
from app.db import crud
from app.models import project as schemas
from app.exceptions import ProjectNotFoundException

router = APIRouter()


@router.post("/projects", response_model=schemas.Project, status_code=201)
async def create_project(
    project: schemas.ProjectCreate,
    db: Session = Depends(get_db)
):
    """
    Create a new project

    Args:
        project: Project data (including stakeholders)

    Returns:
        Projects created
    """
    return crud.create_project(db, project)


@router.get("/projects", response_model=List[schemas.Project])
async def list_projects(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db)
):
    """
    List all projects

    Args:
        skip: Skip quantity
        limit: limit quantity

    Returns:
        Project list
    """
    return crud.get_projects(db, skip=skip, limit=limit)


@router.get("/projects/{project_id}", response_model=schemas.ProjectDetail)
async def get_project(
    project_id: str,
    db: Session = Depends(get_db)
):
    """
    Get project details

    Args:
        project_id: Project ID

    Returns:
        Project details (including stakeholders, end_states, number of nodes, etc.)
    """
    db_project = crud.get_project(db, project_id)
    if not db_project:
        raise ProjectNotFoundException(project_id)

    # Build details response
    nodes = crud.get_nodes_by_project(db, project_id)
    edges = crud.get_edges_by_project(db, project_id)

    # Serialize end_states, process key_indicators JSON fields.
    end_states_serialized = []
    for es in db_project.end_states:
        end_states_serialized.append({
            "id": es.id,
            "project_id": es.project_id,
            "label": es.label,
            "description": es.description,
            "probability": es.probability,
            "desirability": es.desirability,
            "time_to_reach": es.time_to_reach,
            "key_indicators": json.loads(es.key_indicators) if es.key_indicators else [],
        })

    project_dict = {
        "id": db_project.id,
        "name": db_project.name,
        "context": db_project.context,
        "linear_input": db_project.linear_input,
        "reasoning_mode": db_project.reasoning_mode,
        "created_at": db_project.created_at,
        "updated_at": db_project.updated_at,
        "stakeholders": db_project.stakeholders,
        "end_states": end_states_serialized,
        "node_count": len(nodes),
        "edge_count": len(edges)
    }

    return schemas.ProjectDetail(**project_dict)


@router.patch("/projects/{project_id}", response_model=schemas.Project)
async def update_project(
    project_id: str,
    project_update: schemas.ProjectUpdate,
    db: Session = Depends(get_db)
):
    """
    Update project

    Args:
        project_id: Project ID
        project_update: Update data

    Returns:
        Updated projects
    """
    db_project = crud.update_project(db, project_id, project_update)
    if not db_project:
        raise ProjectNotFoundException(project_id)

    return db_project


@router.post("/projects/batch/delete")
async def delete_projects_batch(
    request: schemas.BatchDeleteRequest,
    db: Session = Depends(get_db)
):
    """
    Bulk delete projects

    Args:
        request: Includes the project_ids list

    Returns:
        {"deleted_count": int, "failed_ids": list}
    """
    result = crud.delete_projects_batch(db, request.project_ids)
    return result


@router.delete("/projects/{project_id}", status_code=204)
async def delete_project(
    project_id: str,
    db: Session = Depends(get_db)
):
    """
    Delete the project

    Args:
        project_id: Project ID
    """
    success = crud.delete_project(db, project_id)
    if not success:
        raise ProjectNotFoundException(project_id)


@router.get("/projects/{project_id}/llm-usage")
async def get_llm_usage(
    project_id: str,
    db: Session = Depends(get_db)
):
    """
    Get project LLM usage statistics

    Args:
        project_id: Project ID

    Returns:
        LLM Call Statistics (grouped by phase and by model)
    """
    # The verification project exists
    db_project = crud.get_project(db, project_id)
    if not db_project:
        raise ProjectNotFoundException(project_id)

    stats = crud.get_llm_usage_stats(db, project_id)

    return {
        "project_id": project_id,
        **stats
    }
