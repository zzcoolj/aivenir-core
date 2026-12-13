"""
Linear Reasoning Pydantic Model
"""

from pydantic import BaseModel, Field, AliasChoices
from typing import List, Optional, Dict, Any
from datetime import datetime
from app.config_llm import LinearReasoningDefaults, LinearWatcher


# ============================================================================
# Configure the model
# ============================================================================

class LinearConfigBase(BaseModel):
    """Linear reasoning configuration basic model (no end state concept, trees can grow infinitely)"""
    max_total_steps: int = Field(default=LinearReasoningDefaults.MAX_TOTAL_STEPS, ge=1, le=200, description="Maximum number of steps of simulation (up to 100+ in time machine mode)")
    max_branches_per_step: int = Field(default=LinearReasoningDefaults.MAX_BRANCHES_PER_STEP, ge=1, le=10, description="Maximum number of branches per step")
    merge_frequency: int = Field(default=1, ge=0, le=10, description="Merge once every N steps (0 = disable)")
    search_budget: int = Field(default=LinearWatcher.MAX_SEARCHES, ge=1, le=20, description="Watcher can search for a maximum of several candidates separately each time.")
    # Public information mode
    is_public_info_mode: bool = Field(default=False, description="Is it based on a public information mode?")
    topic: Optional[str] = Field(default=None, validation_alias=AliasChoices("topic", "public_topic"), description="Track theme (networked search)")


class LinearConfigCreate(LinearConfigBase):
    """Create linear reasoning configuration"""
    pass


class LinearConfigUpdate(BaseModel):
    """Update linear reasoning configuration"""
    max_total_steps: Optional[int] = Field(None, ge=1, le=200)
    max_branches_per_step: Optional[int] = Field(None, ge=1, le=10)
    merge_frequency: Optional[int] = Field(None, ge=0, le=10)
    search_budget: Optional[int] = Field(None, ge=1, le=20)


class LinearConfigResponse(LinearConfigBase):
    """Linear reasoning configuration response"""
    id: str
    project_id: str
    current_step: int = 0
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ============================================================================
# Node and edge models
# ============================================================================

class LinearSource(BaseModel):
    """Source citation (search results, news, etc.)"""
    id: str
    source_type: str  # 'news_api' | 'search_engine' | 'official'
    provider: str     # 'tavily' | 'exa' | legacy providers
    url: str
    title: str
    source_name: Optional[str] = None  # Media name (Reuters, Bloomberg...)
    published_at: Optional[str] = None  # ISO format date
    snippet: Optional[str] = None
    relevance_score: float = 0.0

    class Config:
        from_attributes = True


class LinearNode(BaseModel):
    """Linear reasoning nodes"""
    id: str
    label: str
    description: Optional[str] = None
    node_type: str  # 'initial', 'step' (no concept of an end)
    probability: float = 0.0
    reasoning_step: Optional[int] = None  # Can be empty, the initial node has no inference steps.
    is_frontier: bool = False
    reality_status: str = "pending"
    predicted_time: Optional[str] = None  # Predicted occurrence time (ISO format)
    actual_time: Optional[str] = None     # Actual occurrence time (ISO format)
    actual_outcome: Optional[str] = None  # The actual results recorded in the real-time marking
    extra_data: Optional[Dict[str, Any]] = None
    sources: Optional[List[LinearSource]] = None  # Source citation

    class Config:
        from_attributes = True


class LinearEdge(BaseModel):
    """Linear reasoning edge"""
    id: str
    source_id: str
    target_id: str
    probability: Optional[float] = None

    class Config:
        from_attributes = True


# ============================================================================
# Operation request model
# ============================================================================

class LinearStartRequest(BaseModel):
    """Start linear reasoning request"""
    config: Optional[LinearConfigCreate] = None


class LinearAdvanceRequest(BaseModel):
    """Push forward to request further"""
    steps: int = Field(default=1, ge=1, le=5, description="Advance a few steps (default 1 step)")


class LinearAddBranchRequest(BaseModel):
    """Add new branch requests - to add different real-world developments from predictions"""
    label: str = Field(..., min_length=1, max_length=200, description="New branch tags")
    description: Optional[str] = Field(None, max_length=2000, description="Description of the new branch")
    source: str = Field(default="user", pattern="^(user|watcher)$", description="Source: user (manual user) | watcher (automatically by Agent)")
    evidence: Optional[Dict[str, Any]] = Field(None, description="Supporting evidence (optional)")


class LinearAddBranchResponse(BaseModel):
    """Add new branch response"""
    success: bool
    new_node_id: str
    new_frontier: List[str]  # Updated frontier node ID list
    message: str


# ============================================================================
# Response model
# ============================================================================

class LinearFrontierResponse(BaseModel):
    """Current frontier response"""
    project_id: str
    current_step: int
    frontier_nodes: List[LinearNode]
    total_nodes: int
    total_edges: int


class LinearStepResultResponse(BaseModel):
    """Single-step simulation result response"""
    success: bool
    step_number: int
    new_nodes: List[LinearNode]
    new_edges: List[LinearEdge]
    new_frontier: List[str]  # Node IDs
    merged_count: int
    total_tokens: int
    errors: List[str] = Field(default_factory=list)


class LinearGraphResponse(BaseModel):
    """Full picture response"""
    project_id: str
    reasoning_mode: str
    current_step: int
    nodes: List[LinearNode]
    edges: List[LinearEdge]
    frontier_node_ids: List[str]
    config: Optional[LinearConfigResponse] = None
    knowledge_graph: Optional[Dict[str, Any]] = None
    uncertainties: List[Dict[str, Any]] = Field(default_factory=list)


class LinearStatusResponse(BaseModel):
    """Linear reasoning state response"""
    project_id: str
    reasoning_mode: str
    is_initialized: bool
    current_step: int
    total_nodes: int
    total_edges: int
    frontier_count: int
    can_advance: bool  # Can we continue to move forward?
    max_steps_reached: bool
    config: Optional[LinearConfigBase] = None  # Configuration information (returns when is_initialized=True)


# ============================================================================
# LLM call record
# ============================================================================

class LLMCallRecord(BaseModel):
    """LLM call record"""
    node: str
    model: str
    success: bool
    input_tokens: int
    output_tokens: int
    latency_ms: int
    from_node_id: Optional[str] = None
    target_node_id: Optional[str] = None
    step_number: Optional[int] = None
