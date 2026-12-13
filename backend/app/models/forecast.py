"""
Forecast Final Prediction Pydantic Model
Long-term end state prediction analysis independent of tree structure
"""

from pydantic import BaseModel, Field
from typing import List, Optional
from datetime import datetime


class ForecastScenario(BaseModel):
    """Single final scene"""
    id: str
    title: str = Field(..., description="Scene title")
    description: str = Field(..., description="Describe this final scene in detail")
    probability: float = Field(..., ge=0.0, le=1.0, description="Probability of occurrence (0-1)")
    time_horizon: str = Field(..., description="Estimated time range, such as '3-6 months'")
    key_drivers: List[str] = Field(default_factory=list, description="Key driving factors")
    early_signals: List[str] = Field(default_factory=list, description="Early warning signals")
    impact_assessment: str = Field(default="", description="Description of impact assessment")


class ForecastRequest(BaseModel):
    """Final prediction request"""
    num_scenarios: int = Field(default=5, ge=2, le=7, description="Generate the number of scenes (2-7)")


class ForecastResponse(BaseModel):
    """Final outcome prediction response"""
    success: bool
    forecast_id: str
    project_id: str
    generated_at: datetime
    scenarios: List[ForecastScenario]
    analysis_summary: str = Field(..., description="Comprehensive analysis of the text, explaining the relationships and development paths of each scenario.")
    methodology_note: str = Field(..., description="Methodological explanation, such as 'analysis of N nodes based on the current tree'.")
    tokens_used: int = 0
    cost_usd: float = 0.0


class ForecastHistoryItem(BaseModel):
    """Historical prediction records"""
    forecast_id: str
    generated_at: datetime
    scenarios_count: int
    top_scenario_title: str
    top_scenario_probability: float
