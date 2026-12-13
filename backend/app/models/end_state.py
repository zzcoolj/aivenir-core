"""
EndState Pydantic model
"""

from pydantic import BaseModel, Field
from typing import List, Dict, Optional


class EndStateBase(BaseModel):
    """Ultimate baseline model"""
    label: str = Field(..., min_length=1, max_length=200)
    description: str
    probability: float = Field(..., ge=0, le=1)
    desirability: Optional[float] = Field(None, ge=0, le=1)
    time_to_reach: Optional[str] = None
    key_indicators: List[str] = Field(default_factory=list)


class EndStateCreate(EndStateBase):
    """Create the ending"""
    stakeholder_favorability: Optional[Dict[str, float]] = None


class EndState(EndStateBase):
    """End-of-game response model"""
    id: str
    project_id: str

    class Config:
        from_attributes = True
