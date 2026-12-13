"""
Version management API routing
provides query, switching, and deletion functions for the preview image version.
"""

import json
import logging
from typing import Optional, List
from pydantic import BaseModel, Field

from fastapi import APIRouter, Depends, status as http_status
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db import crud, models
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

class VersionInfo(BaseModel):
    """Version information"""
    id: str
    parent_version_id: Optional[str]
    tree_id: str
    tree_number: int
    version_number: int
    label: Optional[str]
    source: str
    version_metadata: Optional[str] = None
    created_at: str
    has_children: bool = False


class VersionTreeResponse(BaseModel):
    """Version tree response"""
    project_id: str
    current_version_id: Optional[str]
    trees: List[dict]  # [{tree_id, tree_number, versions: [VersionInfo]}]


class VersionDetailResponse(BaseModel):
    """Version details response"""
    id: str
    project_id: str
    parent_version_id: Optional[str]
    tree_id: str
    tree_number: int
    version_number: int
    label: Optional[str]
    source: str
    created_at: str
    snapshot_data: dict
    metadata: Optional[dict]


class UpdateVersionRequest(BaseModel):
    """Update version request"""
    label: Optional[str] = Field(None, description="Version tag")


class CheckoutResponse(BaseModel):
    """Version switching response"""
    success: bool
    project_id: str
    version_id: str
    message: str


class DeleteVersionResponse(BaseModel):
    """Delete version response"""
    success: bool
    deleted_count: int
    message: str
    new_current_version_id: Optional[str] = None  # If you need to switch versions, return to the new current version ID.


class DeleteTreeResponse(BaseModel):
    """Delete inference tree response"""
    success: bool
    deleted_count: int
    message: str
    new_current_version_id: Optional[str] = None


# ============================================================================
# Helper Functions
# ============================================================================

def _version_to_info(version: models.GraphVersion, db: Session) -> dict:
    """Convert version model to response format"""
    # Check if there are sub-versions
    has_children = db.query(models.GraphVersion).filter(
        models.GraphVersion.parent_version_id == version.id
    ).count() > 0

    return {
        "id": version.id,
        "parent_version_id": version.parent_version_id,
        "tree_id": version.tree_id,
        "tree_number": version.tree_number,
        "version_number": version.version_number,
        "label": version.label,
        "source": version.source,
        "version_metadata": version.version_metadata,
        "created_at": version.created_at.isoformat() if version.created_at else None,
        "has_children": has_children,
    }


# ============================================================================
# API Endpoints
# ============================================================================

@router.get("/projects/{project_id}/versions", response_model=VersionTreeResponse)
async def get_version_trees(
    project_id: str,
    db: Session = Depends(get_db),
):
    """
    Get all version trees of the project

    The version tree structure after grouping returns, with each tree containing all its versions.
    The latest version tree (tree_number max) is placed at the front.

    Args:
        project_id: Project ID

    Returns:
        Version tree list
    """
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    trees_data = crud.get_project_version_trees(db, project_id)

    # Convert to response format
    trees_response = []
    for tree in trees_data:
        tree_info = {
            "tree_id": tree["tree_id"],
            "tree_number": tree["tree_number"],
            "versions": [_version_to_info(v, db) for v in tree["versions"]]
        }
        trees_response.append(tree_info)

    return VersionTreeResponse(
        project_id=project_id,
        current_version_id=project.current_version_id,
        trees=trees_response,
    )


@router.get("/projects/{project_id}/versions/{version_id}", response_model=VersionDetailResponse)
async def get_version_detail(
    project_id: str,
    version_id: str,
    db: Session = Depends(get_db),
):
    """
    Get details for a specific version

    Includes complete snapshot data (end_states, nodes, edges)

    Args:
        project_id: Project ID
        version_id: Version ID

    Returns:
        Version details, including snapshot data
    """
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    version = crud.get_graph_version(db, version_id)
    if not version or version.project_id != project_id:
        raise AivenirException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.NOT_FOUND,
            message=f"Version {version_id} was not found.",
            details={"version_id": version_id}
        )

    return VersionDetailResponse(
        id=version.id,
        project_id=version.project_id,
        parent_version_id=version.parent_version_id,
        tree_id=version.tree_id,
        tree_number=version.tree_number,
        version_number=version.version_number,
        label=version.label,
        source=version.source,
        created_at=version.created_at.isoformat() if version.created_at else None,
        snapshot_data=json.loads(version.snapshot_data) if version.snapshot_data else {},
        metadata=json.loads(version.version_metadata) if version.version_metadata else None,
    )


@router.post("/projects/{project_id}/versions/{version_id}/checkout", response_model=CheckoutResponse)
async def checkout_version(
    project_id: str,
    version_id: str,
    db: Session = Depends(get_db),
):
    """
    Switch to the specified version

    Set the current version of the project to a specified version.
    This will not change the version tree structure, it just changes the current version being viewed.

    Args:
        project_id: Project ID
        version_id: Target version ID.

    Returns:
        Switch results
    """
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    success = crud.checkout_version(db, project_id, version_id)
    if not success:
        raise AivenirException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.NOT_FOUND,
            message=f"Version {version_id} was not found for this project.",
            details={"version_id": version_id}
        )

    # Synchronized version snapshot to database table (especially for linear reasoning mode, synchronization of frontier is required)
    version = crud.get_graph_version(db, version_id)
    if version and version.snapshot_data:
        try:
            import json
            from app.routers.simulation import _sync_snapshot_to_tables
            snapshot = json.loads(version.snapshot_data)
            _sync_snapshot_to_tables(db, project_id, snapshot)
            db.commit()
        except json.JSONDecodeError as e:
            # Snapshot data corrupted, recording warning but not interrupted.
            import logging
            logger = logging.getLogger(__name__)
            logger.warning(f"[CheckoutVersion] Failed to parse snapshot data: {e}")

    return CheckoutResponse(
        success=True,
        project_id=project_id,
        version_id=version_id,
        message=f"has been switched to version {version_id}.",
    )


@router.patch("/projects/{project_id}/versions/{version_id}")
async def update_version(
    project_id: str,
    version_id: str,
    request: UpdateVersionRequest,
    db: Session = Depends(get_db),
):
    """
    Update version information

    Currently only supports updating the version label (label).

    Args:
        project_id: Project ID
        version_id: Version ID
        request: Update request

    Returns:
        Updated version information
    """
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    version = crud.get_graph_version(db, version_id)
    if not version or version.project_id != project_id:
        raise AivenirException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.NOT_FOUND,
            message=f"Version {version_id} was not found.",
            details={"version_id": version_id}
        )

    updated = crud.update_graph_version(db, version_id, label=request.label)
    return _version_to_info(updated, db)


@router.delete("/projects/{project_id}/versions/{version_id}", response_model=DeleteVersionResponse)
async def delete_version(
    project_id: str,
    version_id: str,
    db: Session = Depends(get_db),
):
    """
    Delete the version and all its sub-versions

    ⚠️ Warning: This will recursively delete all sub-versions of this version!

    If the deleted version is the current version, it will automatically switch to the parent version (if there is one).

    Args:
        project_id: Project ID
        version_id: Version ID

    Returns:
        Delete result
    """
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    version = crud.get_graph_version(db, version_id)
    if not version or version.project_id != project_id:
        raise AivenirException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.NOT_FOUND,
            message=f"Version {version_id} was not found.",
            details={"version_id": version_id}
        )

    # If you are deleting the current version, first switch to the parent version.
    new_current_version_id = None
    if project.current_version_id == version_id:
        if version.parent_version_id:
            crud.checkout_version(db, project_id, version.parent_version_id)
            new_current_version_id = version.parent_version_id
        else:
            # No parent version, try switching to another version of the same tree.
            same_tree_versions = db.query(models.GraphVersion).filter(
                models.GraphVersion.project_id == project_id,
                models.GraphVersion.tree_id == version.tree_id,
                models.GraphVersion.id != version_id
            ).order_by(models.GraphVersion.created_at.desc()).first()

            if same_tree_versions:
                crud.checkout_version(db, project_id, same_tree_versions.id)
                new_current_version_id = same_tree_versions.id
            else:
                # There are no other versions for the same tree, try switching to another tree.
                other_trees = crud.get_project_version_trees(db, project_id)
                other_trees = [t for t in other_trees if t["tree_id"] != version.tree_id]
                if other_trees and other_trees[0]["versions"]:
                    latest_version = max(other_trees[0]["versions"], key=lambda v: v.created_at)
                    crud.checkout_version(db, project_id, latest_version.id)
                    new_current_version_id = latest_version.id
                else:
                    # There are no other versions left, clear the current version.
                    project.current_version_id = None
                    db.commit()

    success, deleted_count = crud.delete_graph_version(db, version_id)
    if not success:
        raise AivenirException(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code=ErrorCode.INTERNAL_ERROR,
            message="Could not delete the version.",
            details={"version_id": version_id}
        )

    return DeleteVersionResponse(
        success=True,
        deleted_count=deleted_count,
        message=f"has deleted the {deleted_count} version.",
        new_current_version_id=new_current_version_id,
    )


@router.get("/projects/{project_id}/versions/current")
async def get_current_version(
    project_id: str,
    db: Session = Depends(get_db),
):
    """
    Get the current version of the project

    Args:
        project_id: Project ID

    Returns:
        Current version information; if there is no version, return null.
    """
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    version = crud.get_current_version(db, project_id)
    if not version:
        return {"current_version": None}

    return {"current_version": _version_to_info(version, db)}


@router.delete("/projects/{project_id}/trees/{tree_id}", response_model=DeleteTreeResponse)
async def delete_version_tree(
    project_id: str,
    tree_id: str,
    db: Session = Depends(get_db),
):
    """
    Delete the entire inference tree

    ⚠️ Warning: This will delete all versions under this preview!

    If the tree that was deleted contains the current version, it will automatically switch to the latest version of another tree.

    Args:
        project_id: Project ID
        tree_id: Propagation tree ID

    Returns:
        Delete result
    """
    project = crud.get_project(db, project_id)
    if not project:
        raise ProjectNotFoundException(project_id)

    # Check if the inference tree exists
    tree_versions = db.query(models.GraphVersion).filter(
        models.GraphVersion.project_id == project_id,
        models.GraphVersion.tree_id == tree_id
    ).all()

    if not tree_versions:
        raise AivenirException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.NOT_FOUND,
            message=f"Reasoning tree {tree_id} was not found.",
            details={"tree_id": tree_id}
        )

    # Check if the current version is in the tree to be deleted
    current_in_tree = any(v.id == project.current_version_id for v in tree_versions)
    new_current_version_id = None

    if current_in_tree:
        # Need to switch to the latest version of another tree.
        other_trees = crud.get_project_version_trees(db, project_id)
        # Filter out trees that need to be deleted
        other_trees = [t for t in other_trees if t["tree_id"] != tree_id]

        if other_trees:
            # Find the latest version in the latest tree (tree_number max)
            latest_tree = other_trees[0]  # has been sorted in descending order according to tree_number.
            if latest_tree["versions"]:
                # Find the latest version created
                latest_version = max(latest_tree["versions"], key=lambda v: v.created_at)
                new_current_version_id = latest_version.id
                crud.checkout_version(db, project_id, new_current_version_id)
        else:
            # There are no other trees left, clear the current version.
            project.current_version_id = None
            db.commit()

    # Delete the entire tree
    success, deleted_count = crud.delete_version_tree(db, project_id, tree_id)
    if not success:
        raise AivenirException(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code=ErrorCode.INTERNAL_ERROR,
            message="Could not delete the reasoning tree.",
            details={"tree_id": tree_id}
        )

    return DeleteTreeResponse(
        success=True,
        deleted_count=deleted_count,
        message=f"The inference tree has been deleted, with a total of {deleted_count} versions.",
        new_current_version_id=new_current_version_id,
    )
