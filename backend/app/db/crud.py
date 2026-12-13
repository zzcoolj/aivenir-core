"""
CRUD operation
"""

from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime

from . import models
from app.models import project as project_schemas
from app.models import stakeholder as stakeholder_schemas


# ============================================================================
# Project CRUD
# ============================================================================

def create_project(db: Session, project: project_schemas.ProjectCreate) -> models.Project:
    """
    Create a project

    Args:
        db: Database session
        project: Create project data

    Returns:
        Projects created
    """
    db_project = models.Project(
        name=project.name,
        context=project.context,
        reasoning_mode=project.reasoning_mode,
        linear_input=project.linear_input.model_dump(mode="json") if project.linear_input else None,
    )
    db.add(db_project)
    db.commit()
    db.refresh(db_project)

    # Create stakeholders
    for stakeholder_data in project.stakeholders:
        db_stakeholder = models.Stakeholder(
            project_id=db_project.id,
            **stakeholder_data.model_dump()
        )
        db.add(db_stakeholder)

    # If it is a linear mode and there is a public information mode field, create LinearSimulationConfig.
    if project.reasoning_mode == "linear" and (project.is_public_info_mode or project.topic):
        linear_config = models.LinearSimulationConfig(
            project_id=db_project.id,
            is_public_info_mode=project.is_public_info_mode,
            topic=project.topic,
            current_frontier="[]",
        )
        db.add(linear_config)

    db.commit()
    db.refresh(db_project)
    return db_project


def get_project(db: Session, project_id: str) -> Optional[models.Project]:
    """Get the project"""
    return db.query(models.Project).filter(models.Project.id == project_id).first()


def get_projects(db: Session, skip: int = 0, limit: int = 100) -> List[models.Project]:
    """Get project list"""
    return db.query(models.Project).offset(skip).limit(limit).all()


def update_project(
    db: Session,
    project_id: str,
    project_update: project_schemas.ProjectUpdate
) -> Optional[models.Project]:
    """Update project (including stakeholders)"""
    db_project = get_project(db, project_id)
    if not db_project:
        return None

    update_data = project_update.model_dump(exclude_unset=True)

    # Handle stakeholder updates (complete replacement strategy)
    if "stakeholders" in update_data:
        stakeholders_data = update_data.pop("stakeholders")
        if stakeholders_data is not None:
            # Delete all old stakeholders
            db.query(models.Stakeholder).filter(
                models.Stakeholder.project_id == project_id
            ).delete()

            # Create new stakeholders
            for s_data in stakeholders_data:
                db_stakeholder = models.Stakeholder(
                    project_id=project_id,
                    name=s_data["name"],
                    leverage=s_data["leverage"],
                    resistance=s_data["resistance"],
                    relationship=s_data["relationship"],
                    hidden_agenda=s_data.get("hidden_agenda"),
                )
                db.add(db_stakeholder)

    # Update other fields
    for key, value in update_data.items():
        setattr(db_project, key, value)

    db_project.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(db_project)
    return db_project


def delete_project(db: Session, project_id: str) -> bool:
    """Delete the project"""
    db_project = get_project(db, project_id)
    if not db_project:
        return False

    db.delete(db_project)
    db.commit()
    return True


def delete_projects_batch(db: Session, project_ids: List[str]) -> dict:
    """
    Bulk delete projects

    Args:
        db: Database session
        project_ids: List of items to delete ID

    Returns:
        {"deleted_count": int, "failed_ids": List[str]}
    """
    deleted_count = 0
    failed_ids = []

    for project_id in project_ids:
        db_project = get_project(db, project_id)
        if db_project:
            db.delete(db_project)
            deleted_count += 1
        else:
            failed_ids.append(project_id)

    db.commit()
    return {"deleted_count": deleted_count, "failed_ids": failed_ids}


# ============================================================================
# Stakeholder CRUD
# ============================================================================

def create_stakeholder(
    db: Session,
    project_id: str,
    stakeholder: stakeholder_schemas.StakeholderCreate
) -> models.Stakeholder:
    """Create Stakeholder"""
    db_stakeholder = models.Stakeholder(
        project_id=project_id,
        **stakeholder.model_dump()
    )
    db.add(db_stakeholder)
    db.commit()
    db.refresh(db_stakeholder)
    return db_stakeholder


def get_stakeholders_by_project(db: Session, project_id: str) -> List[models.Stakeholder]:
    """Get all the stakeholders of the project"""
    return db.query(models.Stakeholder).filter(
        models.Stakeholder.project_id == project_id
    ).all()


def update_stakeholder(
    db: Session,
    stakeholder_id: str,
    stakeholder_update: stakeholder_schemas.StakeholderUpdate
) -> Optional[models.Stakeholder]:
    """Update Stakeholder"""
    db_stakeholder = db.query(models.Stakeholder).filter(
        models.Stakeholder.id == stakeholder_id
    ).first()

    if not db_stakeholder:
        return None

    update_data = stakeholder_update.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(db_stakeholder, key, value)

    db.commit()
    db.refresh(db_stakeholder)
    return db_stakeholder


def delete_stakeholder(db: Session, stakeholder_id: str) -> bool:
    """Delete Stakeholder"""
    db_stakeholder = db.query(models.Stakeholder).filter(
        models.Stakeholder.id == stakeholder_id
    ).first()

    if not db_stakeholder:
        return False

    db.delete(db_stakeholder)
    db.commit()
    return True


# ============================================================================
# Node CRUD
# ============================================================================

def get_nodes_by_project(db: Session, project_id: str) -> List[models.Node]:
    """Get all nodes of the project"""
    return db.query(models.Node).filter(models.Node.project_id == project_id).all()


def get_edges_by_project(db: Session, project_id: str) -> List[models.Edge]:
    """Get all the edges of the project"""
    return db.query(models.Edge).filter(models.Edge.project_id == project_id).all()


def update_node_reality_status(
    db: Session,
    node_id: str,
    status: str,
    actual_outcome: Optional[str] = None
) -> Optional[models.Node]:
    """Update the real-time status of the nodes"""
    db_node = db.query(models.Node).filter(models.Node.id == node_id).first()
    if not db_node:
        return None

    db_node.reality_status = status
    db_node.marked_at = datetime.utcnow()
    if actual_outcome:
        db_node.actual_outcome = actual_outcome

    db.commit()
    db.refresh(db_node)
    return db_node


# ============================================================================
# LLM Call Log
# ============================================================================

def log_llm_call(
    db: Session,
    project_id: str,
    prompt_type: str,
    model_name: str,
    input_tokens: int,
    output_tokens: int,
    latency_ms: int = 0,
    success: bool = True,
    error_message: Optional[str] = None,
    auto_commit: bool = True,
) -> models.LLMCallLog:
    """Record LLM calls

    Args:
        auto_commit: Whether to auto-commit. Set to False to let the caller control the transaction.
    """
    log = models.LLMCallLog(
        project_id=project_id,
        prompt_type=prompt_type,
        model_name=model_name,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        latency_ms=latency_ms,
        success=success,
        error_message=error_message
    )
    db.add(log)
    if auto_commit:
        db.commit()
        db.refresh(log)
    return log


def get_llm_usage_stats(db: Session, project_id: str) -> dict:
    """
    Get project LLM usage statistics

    Returns:
        {
            "total_calls": int,
            "total_input_tokens": int,
            "total_output_tokens": int,
            "by_stage": {
                "generate_end_states": {"calls": int, "input_tokens": int, "output_tokens": int},
                ...
            },
            "by_model": {
                "gemini-2.0-flash": {"calls": int, "input_tokens": int, "output_tokens": int},
                ...
            }
        }
    """
    logs = db.query(models.LLMCallLog).filter(
        models.LLMCallLog.project_id == project_id,
        models.LLMCallLog.success == True
    ).all()

    stats = {
        "total_calls": len(logs),
        "total_input_tokens": 0,
        "total_output_tokens": 0,
        "by_stage": {},
        "by_model": {},
    }

    for log in logs:
        input_tokens = log.input_tokens or 0
        output_tokens = log.output_tokens or 0

        stats["total_input_tokens"] += input_tokens
        stats["total_output_tokens"] += output_tokens

        # Statistical analysis by stage
        stage = log.prompt_type or "unknown"
        if stage not in stats["by_stage"]:
            stats["by_stage"][stage] = {"calls": 0, "input_tokens": 0, "output_tokens": 0}
        stats["by_stage"][stage]["calls"] += 1
        stats["by_stage"][stage]["input_tokens"] += input_tokens
        stats["by_stage"][stage]["output_tokens"] += output_tokens

        # Statistical analysis by model
        model = log.model_name or "unknown"
        if model not in stats["by_model"]:
            stats["by_model"][model] = {"calls": 0, "input_tokens": 0, "output_tokens": 0}
        stats["by_model"][model]["calls"] += 1
        stats["by_model"][model]["input_tokens"] += input_tokens
        stats["by_model"][model]["output_tokens"] += output_tokens

    return stats


# ============================================================================
# Simulation Data Management
# ============================================================================

def clear_project_simulation(db: Session, project_id: str) -> None:
    """
    Simulated data for the cleanup project (EndStates, Nodes, Edges)

    Used to clean up old data before restarting the simulation

    Args:
        db: Database session
        project_id: Project ID
    """
    # Delete Edges
    db.query(models.Edge).filter(models.Edge.project_id == project_id).delete()

    # Delete Nodes
    db.query(models.Node).filter(models.Node.project_id == project_id).delete()

    # Delete EndStates
    db.query(models.EndState).filter(models.EndState.project_id == project_id).delete()

    # Delete RealityCheckpoints
    db.query(models.RealityCheckpoint).filter(
        models.RealityCheckpoint.project_id == project_id
    ).delete()

    db.commit()


# ============================================================================
# Graph Version CRUD
# ============================================================================

def create_graph_version(
    db: Session,
    project_id: str,
    tree_id: str,
    tree_number: int,
    version_number: int,
    source: str,
    snapshot_data: str,
    parent_version_id: Optional[str] = None,
    label: Optional[str] = None,
    version_metadata: Optional[str] = None,
    auto_retry: bool = True,
) -> models.GraphVersion:
    """
    Create picture version

    Args:
        db: Database session
        project_id: Project ID
        tree_id: Version tree ID
        tree_number: Performance sequence number (#1, #2...)
        version_number: Version number (v1, v2...)
        source: Source ('simulation' | 'restructure')
        snapshot_data: JSON format snapshot data
        parent_version_id: Parent version ID (optional)
        label: Labels that users can edit (optional)
        version_metadata: JSON format metadata (optional)
        auto_retry: Automatically retry when version number conflicts (default True)

    Returns:
        Create version history
    """
    from sqlalchemy.exc import IntegrityError

    max_retries = 3 if auto_retry else 1
    current_version_number = version_number
    current_label = label

    for attempt in range(max_retries):
        try:
            version = models.GraphVersion(
                project_id=project_id,
                parent_version_id=parent_version_id,
                tree_id=tree_id,
                tree_number=tree_number,
                version_number=current_version_number,
                label=current_label,
                source=source,
                snapshot_data=snapshot_data,
                version_metadata=version_metadata,
            )
            db.add(version)
            db.commit()
            db.refresh(version)
            return version
        except IntegrityError as e:
            db.rollback()
            if attempt < max_retries - 1 and "uq_version_project_tree_number" in str(e):
                # Version number conflict, retrieve again and retry.
                current_version_number = get_next_version_number(db, project_id, tree_id)
                # If the label is an automatically generated format, also update it.
                if current_label and current_label.startswith('v') and current_label[1:].isdigit():
                    current_label = f"v{current_version_number}"
            else:
                raise


def create_graph_version_no_commit(
    db: Session,
    project_id: str,
    tree_id: str,
    tree_number: int,
    version_number: int,
    source: str,
    snapshot_data: str,
    parent_version_id: Optional[str] = None,
    label: Optional[str] = None,
    version_metadata: Optional[str] = None,
) -> models.GraphVersion:
    """
    Create picture version (not automatically commit, transaction controlled by the caller)

    Used for scenarios where multiple operations need to be completed in a single transaction, such as linearStart.
    Note: Explicitly generate ID so that you can use version.id before committing.
    """
    import uuid
    version = models.GraphVersion(
        id=str(uuid.uuid4()),  # Explicitly generate ID, not relying on default.
        project_id=project_id,
        parent_version_id=parent_version_id,
        tree_id=tree_id,
        tree_number=tree_number,
        version_number=version_number,
        label=label,
        source=source,
        snapshot_data=snapshot_data,
        version_metadata=version_metadata,
    )
    db.add(version)
    # Note: Not committed, controlled by the caller.
    return version


def get_graph_version(db: Session, version_id: str) -> Optional[models.GraphVersion]:
    """Get a single version"""
    return db.query(models.GraphVersion).filter(
        models.GraphVersion.id == version_id
    ).first()


def get_project_versions(
    db: Session,
    project_id: str,
    tree_id: Optional[str] = None
) -> List[models.GraphVersion]:
    """
    Get all versions of the project

    Args:
        db: Database session
        project_id: Project ID
        tree_id: Optional, filter specific version tree

    Returns:
        Version list, sorted by creation time
    """
    query = db.query(models.GraphVersion).filter(
        models.GraphVersion.project_id == project_id
    )

    if tree_id:
        query = query.filter(models.GraphVersion.tree_id == tree_id)

    return query.order_by(models.GraphVersion.created_at.asc()).all()


def get_project_version_trees(db: Session, project_id: str) -> List[dict]:
    """
    Get the entire version tree (groups) of the project

    Args:
        db: Database session
        project_id: Project ID

    Returns:
        Version tree list, each tree contains all its versions.
        Format: [{"tree_id": "...", "tree_number": 1, "versions": [...]}, ...]
    """
    versions = get_project_versions(db, project_id)

    # Group by tree_id.
    trees = {}
    for v in versions:
        if v.tree_id not in trees:
            trees[v.tree_id] = {
                "tree_id": v.tree_id,
                "tree_number": v.tree_number,
                "versions": []
            }
        trees[v.tree_id]["versions"].append(v)

    # Sort by tree_number (latest first)
    result = sorted(trees.values(), key=lambda t: t["tree_number"], reverse=True)
    return result


def get_next_tree_number(db: Session, project_id: str) -> int:
    """Get the next version tree number of the project"""
    from sqlalchemy import func
    result = db.query(func.max(models.GraphVersion.tree_number)).filter(
        models.GraphVersion.project_id == project_id
    ).scalar()
    return (result or 0) + 1


def get_next_version_number(db: Session, project_id: str, tree_id: str) -> int:
    """Get the next version number in the version tree"""
    from sqlalchemy import func
    result = db.query(func.max(models.GraphVersion.version_number)).filter(
        models.GraphVersion.project_id == project_id,
        models.GraphVersion.tree_id == tree_id
    ).scalar()
    return (result or 0) + 1


def update_graph_version(
    db: Session,
    version_id: str,
    label: Optional[str] = None,
) -> Optional[models.GraphVersion]:
    """Updated version (currently only supports updating the label)"""
    version = get_graph_version(db, version_id)
    if not version:
        return None

    if label is not None:
        version.label = label

    db.commit()
    db.refresh(version)
    return version


def delete_graph_version(db: Session, version_id: str) -> tuple[bool, int]:
    """
    Delete the version and all its sub-versions

    Args:
        db: Database session
        version_id: Version ID

    Returns:
        (Success or failure, number of deleted versions)
    """
    version = get_graph_version(db, version_id)
    if not version:
        return False, 0

    # Recursively delete all sub-versions
    deleted_count = _delete_version_recursive(db, version_id)

    db.commit()
    return True, deleted_count


def _delete_version_recursive(db: Session, version_id: str) -> int:
    """Recursively delete versions and their sub-versions"""
    # Find all sub-versions
    children = db.query(models.GraphVersion).filter(
        models.GraphVersion.parent_version_id == version_id
    ).all()

    count = 0
    for child in children:
        count += _delete_version_recursive(db, child.id)

    # Delete the current version
    db.query(models.GraphVersion).filter(
        models.GraphVersion.id == version_id
    ).delete()
    count += 1

    return count


def delete_version_tree(db: Session, project_id: str, tree_id: str) -> tuple[bool, int]:
    """
    Delete the entire inference tree (all versions under tree_id)

    Args:
        db: Database session
        project_id: Project ID
        tree_id: Propagation tree ID

    Returns:
        (Success or failure, number of deleted versions)
    """
    # Find all versions of this tree
    versions = db.query(models.GraphVersion).filter(
        models.GraphVersion.project_id == project_id,
        models.GraphVersion.tree_id == tree_id
    ).all()

    if not versions:
        return False, 0

    # Delete all versions
    deleted_count = db.query(models.GraphVersion).filter(
        models.GraphVersion.project_id == project_id,
        models.GraphVersion.tree_id == tree_id
    ).delete()

    db.commit()
    return True, deleted_count


def checkout_version(db: Session, project_id: str, version_id: str) -> bool:
    """
    Switch to the current version of the project

    Args:
        db: Database session
        project_id: Project ID
        version_id: Target version ID.

    Returns:
        Whether successful
    """
    # The verified version exists and belongs to this project.
    version = db.query(models.GraphVersion).filter(
        models.GraphVersion.id == version_id,
        models.GraphVersion.project_id == project_id
    ).first()

    if not version:
        return False

    # Update the current version of the project
    project = get_project(db, project_id)
    if not project:
        return False

    project.current_version_id = version_id
    project.updated_at = datetime.utcnow()
    db.commit()
    return True


def get_current_version(db: Session, project_id: str) -> Optional[models.GraphVersion]:
    """Get the current version of the project"""
    project = get_project(db, project_id)
    if not project or not project.current_version_id:
        return None

    return get_graph_version(db, project.current_version_id)
