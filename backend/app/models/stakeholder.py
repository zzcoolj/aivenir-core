"""
Stakeholder Pydantic model
"""

from pydantic import BaseModel, Field
from typing import Optional


class StakeholderBase(BaseModel):
    """Stakeholder Basic Model"""
    name: str = Field(..., min_length=1, max_length=100)
    leverage: float = Field(..., ge=0, le=10)
    resistance: float = Field(..., ge=0, le=10)
    relationship: float = Field(..., ge=0, le=10)
    hidden_agenda: Optional[str] = None


class StakeholderCreate(StakeholderBase):
    """Create Stakeholder"""
    pass


class StakeholderUpdate(BaseModel):
    """Update Stakeholder (all fields optional)"""
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    leverage: Optional[float] = Field(None, ge=0, le=10)
    resistance: Optional[float] = Field(None, ge=0, le=10)
    relationship: Optional[float] = Field(None, ge=0, le=10)
    hidden_agenda: Optional[str] = None


class Stakeholder(StakeholderBase):
    """Stakeholder Response Model"""
    id: str
    project_id: str

    class Config:
        from_attributes = True  # Pydantic v2
