"""
Project Pydantic model
"""

from pydantic import BaseModel, Field, AliasChoices, model_validator
from typing import List, Optional
from datetime import datetime

from .stakeholder import Stakeholder, StakeholderCreate
from .end_state import EndState
from .linear_initialization import Initialization


class ProjectBase(BaseModel):
    """Project basic model"""
    name: str = Field(..., min_length=1, max_length=200)
    context: str = Field(..., min_length=1)


class ProjectCreate(ProjectBase):
    """Create a project"""
    linear_input: Optional[Initialization] = None
    stakeholders: List[StakeholderCreate] = Field(default_factory=list)
    reasoning_mode: str = Field(..., pattern="^(end_state_first|linear)$")
    # Public information mode (linear mode is valid only)
    is_public_info_mode: bool = Field(default=False, description="Is it based on a public information mode?")
    topic: Optional[str] = Field(default=None, validation_alias=AliasChoices("topic", "public_topic"), description="Track theme (networked search)")


    @model_validator(mode="after")
    def validate_linear_input(self):
        if self.linear_input is not None and (self.reasoning_mode != "linear" or self.stakeholders):
            raise ValueError("Structured linear initialization cannot include scored stakeholders or end-state mode")
        return self


class StakeholderUpdateWithId(BaseModel):
    """Stakeholder update with ID (for updating existing stakeholders)"""
    id: Optional[str] = None  # If there is ID it indicates an update, and if there is no ID it indicates a new one.
    name: str = Field(..., min_length=1, max_length=100)
    leverage: float = Field(..., ge=0, le=10)
    resistance: float = Field(..., ge=0, le=10)
    relationship: float = Field(..., ge=0, le=10)
    hidden_agenda: Optional[str] = None


class ProjectUpdate(BaseModel):
    """Update project"""
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    context: Optional[str] = Field(None, min_length=1)
    stakeholders: Optional[List[StakeholderUpdateWithId]] = None  # Complete replacement of stakeholders list


class Project(ProjectBase):
    """Project Response Model"""
    id: str
    linear_input: Optional[dict] = None  # Saved JSON; new writes validate through ProjectCreate
    reasoning_mode: Optional[str] = None  # "end_state_first" | "linear"
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ProjectDetail(Project):
    """Project details (including related data)"""
    stakeholders: List[Stakeholder] = Field(default_factory=list)
    end_states: List[EndState] = Field(default_factory=list)
    node_count: int = 0
    edge_count: int = 0


class ProjectSummary(BaseModel):
    """Project summary (for the list)"""
    id: str
    name: str
    context_summary: str  # First 100 words
    reasoning_mode: Optional[str] = None  # "end_state_first" | "linear"
    created_at: datetime
    updated_at: datetime
    stakeholder_count: int
    node_count: int

    class Config:
        from_attributes = True


class BatchDeleteRequest(BaseModel):
    """Bulk deletion request"""
    project_ids: List[str] = Field(..., min_length=1)


class BatchDeleteResponse(BaseModel):
    """Batch delete response"""
    deleted_count: int
    failed_ids: List[str]
