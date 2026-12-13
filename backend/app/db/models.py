"""
SQLAlchemy database model
"""

from sqlalchemy import Column, String, Float, Integer, Text, ForeignKey, DateTime, Boolean, Index, JSON
from sqlalchemy.orm import relationship as sa_relationship
from datetime import datetime
import uuid

from .base import Base
from app.config_llm import LinearWatcher


def generate_uuid():
    """Generate the UUID string"""
    return str(uuid.uuid4())


class Project(Base):
    """Project table"""
    __tablename__ = "projects"

    id = Column(String, primary_key=True, default=generate_uuid)
    name = Column(String, nullable=False)
    context = Column(Text, nullable=False)
    linear_input = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Current version ID (points to graph_versions table)
    current_version_id = Column(String, nullable=True)

    # Reasoning mode: "end_state_first" | "linear"
    reasoning_mode = Column(String, default="end_state_first", index=True)

    # Circular edge configuration
    allow_cycles = Column(Boolean, default=True)  # Is the loop edge allowed?
    cycle_handling = Column(String, default="mark")  # 'mark' | 'warn' | 'block'

    # Relationship
    stakeholders = sa_relationship("Stakeholder", back_populates="project", cascade="all, delete-orphan")
    end_states = sa_relationship("EndState", back_populates="project", cascade="all, delete-orphan")
    nodes = sa_relationship("Node", back_populates="project", cascade="all, delete-orphan")
    edges = sa_relationship("Edge", back_populates="project", cascade="all, delete-orphan")
    reality_checkpoints = sa_relationship("RealityCheckpoint", back_populates="project", cascade="all, delete-orphan")
    llm_calls = sa_relationship("LLMCallLog", back_populates="project", cascade="all, delete-orphan")
    graph_versions = sa_relationship(
        "GraphVersion",
        back_populates="project",
        foreign_keys="GraphVersion.project_id",
        cascade="all, delete-orphan"
    )
    linear_config = sa_relationship(
        "LinearSimulationConfig",
        back_populates="project",
        uselist=False,
        cascade="all, delete-orphan"
    )
    reality_watcher_config = sa_relationship(
        "RealityWatcherConfig",
        back_populates="project",
        uselist=False,
        cascade="all, delete-orphan"
    )
    reality_watcher_runs = sa_relationship(
        "RealityWatcherRun",
        back_populates="project",
        cascade="all, delete-orphan"
    )
    watcher_suggestions = sa_relationship(
        "WatcherSuggestion",
        back_populates="project",
        cascade="all, delete-orphan"
    )
    source_config = sa_relationship(
        "SourceConfig",
        back_populates="project",
        uselist=False,
        cascade="all, delete-orphan"
    )
    time_machine_runs = sa_relationship(
        "TimeMachineRun",
        back_populates="project",
        cascade="all, delete-orphan"
    )


class Stakeholder(Base):
    """Stakeholder table"""
    __tablename__ = "stakeholders"

    id = Column(String, primary_key=True, default=generate_uuid)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    leverage = Column(Float, nullable=False)  # 0-10
    resistance = Column(Float, nullable=False)  # 0-10
    relationship = Column(Float, nullable=False)  # 0-10
    hidden_agenda = Column(Text)

    # Relationship
    project = sa_relationship("Project", back_populates="stakeholders")


class EndState(Base):
    """Final game table"""
    __tablename__ = "end_states"

    id = Column(String, primary_key=True, default=generate_uuid)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, index=True)
    label = Column(String, nullable=False)
    description = Column(Text)
    probability = Column(Float, nullable=False)  # 0-1
    desirability = Column(Float)  # 0-1
    time_to_reach = Column(String)  # "12-18 months"
    key_indicators = Column(Text)  # JSON array serialization
    is_excluded = Column(Boolean, default=False, index=True)  # Has it been excluded?

    # Relationship
    project = sa_relationship("Project", back_populates="end_states")

    # Index (query sorted by probability)
    __table_args__ = (
        Index('idx_end_state_probability', project_id, probability.desc()),
    )


class Node(Base):
    """Node table (including terminal nodes, path step nodes, etc.)"""
    __tablename__ = "nodes"

    id = Column(String, primary_key=True, default=generate_uuid)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, index=True)
    label = Column(String, nullable=False)
    description = Column(Text)
    node_type = Column(String, nullable=False, index=True)  # 'end_state', 'step', 'initial'
    probability = Column(Float)

    # Path information (End-of-game priority mode)
    path_id = Column(String, index=True)  # Which path does it belong to?
    step_number = Column(Integer)  # What step in the path
    end_state_id = Column(String, index=True)  # The ultimate destination indicated

    # Linear reasoning special fields
    reasoning_step = Column(Integer)  # The steps of linear reasoning (1, 2, 3...)
    is_frontier = Column(Boolean, default=False, index=True)  # Is it the current frontier node?
    merged_from_ids = Column(Text)  # If it is a merged node, record the source node IDs (JSON array)

    # Real state
    reality_status = Column(String, default="pending", index=True)  # 'pending', 'happened', 'excluded'
    marked_at = Column(DateTime)
    actual_outcome = Column(Text)

    # Time information
    predicted_time = Column(DateTime)  # Predicted occurrence time
    actual_time = Column(DateTime)     # Actual occurrence time

    # React Flow layout
    position_x = Column(Float)
    position_y = Column(Float)

    # Additional data (JSON)
    extra_data = Column(Text)  # Store stakeholder_impacts and others.

    # Relationship
    project = sa_relationship("Project", back_populates="nodes")
    sources = sa_relationship("Source", back_populates="node", cascade="all, delete-orphan")

    # Composite index (common query pattern)
    __table_args__ = (
        Index('idx_node_project_type', project_id, node_type),
        Index('idx_node_project_reality', project_id, reality_status),
        Index('idx_node_path', path_id, step_number),
        Index('idx_node_project_frontier', project_id, is_frontier),
    )


class Edge(Base):
    """Side table (connections between nodes)"""
    __tablename__ = "edges"

    id = Column(String, primary_key=True, default=generate_uuid)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, index=True)
    source_id = Column(String, nullable=False, index=True)
    target_id = Column(String, nullable=False, index=True)
    action_label = Column(String)
    probability = Column(Float)

    # Circular edge markers
    is_cycle_edge = Column(Boolean, default=False, index=True)  # Whether there is a circular edge formed
    cycle_info = Column(Text)  # JSON: {"cycle_path": ["A","B","C","A"], "cycle_type": "feedback"}

    # Relationship
    project = sa_relationship("Project", back_populates="edges")


class RealityCheckpoint(Base):
    """Realization marker point table"""
    __tablename__ = "reality_checkpoints"

    id = Column(String, primary_key=True, default=generate_uuid)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, index=True)
    node_id = Column(String, ForeignKey("nodes.id"), nullable=False, index=True)
    marked_at = Column(DateTime, default=datetime.utcnow, index=True)
    actual_date = Column(DateTime)
    outcome_type = Column(String)  # 'better', 'expected', 'worse', 'different'
    new_facts = Column(Text)  # JSON array
    user_notes = Column(Text)

    # Relationship
    project = sa_relationship("Project", back_populates="reality_checkpoints")


class LLMCallLog(Base):
    """LLM Call log table (for call statistics)"""
    __tablename__ = "llm_call_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, index=True)
    called_at = Column(DateTime, default=datetime.utcnow, index=True)
    prompt_type = Column(String, index=True)  # 'generate_end_states', 'generate_paths', etc.
    model_name = Column(String, index=True)  # 'gemini-2.0-flash', 'gpt-4o', etc.
    input_tokens = Column(Integer)
    output_tokens = Column(Integer)
    latency_ms = Column(Integer)  # Call delay (milliseconds)
    success = Column(Boolean, default=True, index=True)
    error_message = Column(Text)

    # Relationship
    project = sa_relationship("Project", back_populates="llm_calls")

    # Composite index
    __table_args__ = (
        Index('idx_llm_call_project_date', project_id, called_at.desc()),
    )


class GraphVersion(Base):
    """Push-forward image version table - Supports version tree structure"""
    __tablename__ = "graph_versions"

    id = Column(String, primary_key=True, default=generate_uuid)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, index=True)
    parent_version_id = Column(String, ForeignKey("graph_versions.id"), nullable=True)

    # Version tree information (supports multiple trees)
    tree_id = Column(String, nullable=False, index=True)  # Version tree ID, shared on the same tree
    tree_number = Column(Integer, nullable=False)  # Recommended episodes #1, #2, #3...

    # Version information
    version_number = Column(Integer, nullable=False)  # Internal version numbers v1, v2, v3...
    label = Column(String)  # Tags that users can edit
    source = Column(String, nullable=False)  # 'simulation' | 'restructure'

    # Timestamp
    created_at = Column(DateTime, default=datetime.utcnow)

    # Snapshot data (JSON) - Store complete picture data
    # Format: {end_states: [...], nodes: [...], edges: [...]}
    snapshot_data = Column(Text, nullable=False)

    # Metadata (JSON) - Storage mode, llm_cost, tokens, etc.
    version_metadata = Column(Text)

    # Relationship
    project = sa_relationship("Project", back_populates="graph_versions")
    parent = sa_relationship("GraphVersion", remote_side=[id], backref="children")

    # Index
    __table_args__ = (
        Index('idx_version_project_tree', project_id, tree_id),
        Index('idx_version_tree_number', project_id, tree_number),
    )


class LinearSimulationConfig(Base):
    """Linear reasoning configuration table (no concept of an end, trees can grow infinitely)"""
    __tablename__ = "linear_simulation_configs"

    id = Column(String, primary_key=True, default=generate_uuid)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, unique=True, index=True)

    # Step count limit
    max_total_steps = Column(Integer, default=10)  # How many steps can it be extrapolated to at most?
    max_branches_per_step = Column(Integer, default=3)  # Maximum number of branches per step

    search_budget = Column(Integer, default=LinearWatcher.MAX_SEARCHES, nullable=False)

    # Combined configuration
    merge_frequency = Column(Integer, default=1)  # Merge once every N steps (0=disable, 1=every step)
    merge_confidence_threshold = Column(Float, default=0.7)

    # Status tracking
    current_step = Column(Integer, default=0)  # What step has it currently progressed to?

    # Current frontier node IDs (JSON array)
    current_frontier = Column(Text)

    # Public information mode
    is_public_info_mode = Column(Boolean, default=False)  # Is it based on public information (online search)?
    topic = Column(Text)  # Initialize the tracking themes saved in the conversation

    # Timestamp
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationship
    project = sa_relationship("Project", back_populates="linear_config")


class RealityWatcherConfig(Base):
    """Reality Watcher Configuration Table - One for each project"""
    __tablename__ = "reality_watcher_configs"

    id = Column(String, primary_key=True, default=generate_uuid)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, unique=True, index=True)

    # Enabled status (users enter read-only mode after activation)
    is_enabled = Column(Boolean, default=False, index=True)

    # Scheduling configuration
    schedule_type = Column(String, default="interval")  # 'interval' | 'cron'
    interval_hours = Column(Integer, default=6)  # Interval mode: executed every N hours.
    cron_expression = Column(String)  # cron pattern: such as "0 9,18 * * *"

    # Decision threshold
    confidence_threshold = Column(Float, default=0.7)  # Do not operate if it is below this value.

    # Search configuration
    search_keywords = Column(Text)  # JSON array, customize search keywords
    search_language = Column(String, default="zh")

    # Cost control
    monthly_budget_usd = Column(Float, default=10.0)
    current_month_cost = Column(Float, default=0.0)
    cost_reset_month = Column(String)  # Format: "2026-01", used to determine whether a reset is required.

    # Statistics
    last_run_at = Column(DateTime)
    next_run_at = Column(DateTime)
    total_runs = Column(Integer, default=0)
    total_marks = Column(Integer, default=0)
    total_branches_added = Column(Integer, default=0)

    # Timestamp
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationship
    project = sa_relationship("Project", back_populates="reality_watcher_config")
    runs = sa_relationship("RealityWatcherRun", back_populates="config", cascade="all, delete-orphan")


class RealityWatcherRun(Base):
    """Reality Watcher Execution Record Sheet"""
    __tablename__ = "reality_watcher_runs"

    id = Column(String, primary_key=True, default=generate_uuid)
    config_id = Column(String, ForeignKey("reality_watcher_configs.id"), nullable=False, index=True)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, index=True)

    # Execution status
    status = Column(String, default="pending", index=True)  # 'pending' | 'running' | 'completed' | 'failed'
    started_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime)

    # Execution results
    frontier_count = Column(Integer, default=0)  # The number of frontier nodes analyzed
    tokens_used = Column(Integer, default=0)
    cost_usd = Column(Float, default=0.0)

    # Action results
    action = Column(String)  # 'marked_and_advanced' | 'added_branch' | 'no_action'
    marked_node_id = Column(String)  # If the node is marked
    added_node_id = Column(String)  # If a new branch has been added
    reason = Column(Text)  # Explanation of the reason for the action

    # Detailed data (JSON, for debugging/auditing)
    # Format: {search_query, search_results, analysis, decision_reasoning}
    run_data = Column(Text)
    error_message = Column(Text)

    # Relationship
    config = sa_relationship("RealityWatcherConfig", back_populates="runs")
    project = sa_relationship("Project", back_populates="reality_watcher_runs")

    # Index
    __table_args__ = (
        Index('idx_watcher_run_project_status', project_id, status),
        Index('idx_watcher_run_started', started_at.desc()),
    )


class WatcherSuggestion(Base):
    """AI Watcher Recommendation Table - Recommendations when reality does not match prediction"""
    __tablename__ = "watcher_suggestions"

    id = Column(String, primary_key=True, default=generate_uuid)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, index=True)
    run_id = Column(String, ForeignKey("reality_watcher_runs.id"), nullable=False)

    # Recommendation content
    suggestion_type = Column(String, nullable=False)  # 'add_node' | 'update_node'
    suggested_label = Column(String, nullable=False)  # Recommended node tags
    suggested_description = Column(Text)  # Recommended node description
    search_evidence = Column(Text)  # JSON: Evidence found during search

    # Associated frontier nodes (which nodes are recommended for)
    related_node_ids = Column(Text)  # JSON array

    # Status
    status = Column(String, default="pending", index=True)  # 'pending' | 'accepted' | 'ignored'
    resolved_at = Column(DateTime)
    resolved_by = Column(String)  # 'user' | 'system'

    # If accepted, the new node created is ID.
    created_node_id = Column(String)

    # Timestamp
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationship
    project = sa_relationship("Project", back_populates="watcher_suggestions")
    run = sa_relationship("RealityWatcherRun", backref="suggestions")

    # Index
    __table_args__ = (
        Index('idx_suggestion_project_status', project_id, status),
    )


class TimeMachineRun(Base):
    """Time Machine Execution Record"""
    __tablename__ = "time_machine_runs"

    id = Column(String, primary_key=True, default=generate_uuid)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, index=True)

    # Configure snapshot (unchanged during runtime)
    start_date = Column(DateTime, nullable=False)
    end_date = Column(DateTime, nullable=False)
    step_interval_days = Column(Integer, nullable=False, default=7)
    max_branches_per_step = Column(Integer, nullable=False, default=3)
    topic = Column(Text, nullable=False)
    confidence_threshold = Column(Float, default=0.5)
    search_language = Column(String, default="zh")

    # Execution status
    status = Column(String, default="pending", index=True)  # pending|running|completed|failed|cancelled
    started_at = Column(DateTime)
    completed_at = Column(DateTime)

    # Progress tracking
    total_steps = Column(Integer, default=0)
    completed_steps = Column(Integer, default=0)
    current_time_cursor = Column(DateTime)

    # Result
    result_version_id = Column(String)  # Finally GraphVersion ID.
    total_nodes = Column(Integer, default=0)
    total_edges = Column(Integer, default=0)
    total_marks = Column(Integer, default=0)
    total_no_match = Column(Integer, default=0)
    total_tokens = Column(Integer, default=0)
    total_cost_usd = Column(Float, default=0.0)
    error_message = Column(Text)

    # Timestamp
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationship
    project = sa_relationship("Project", back_populates="time_machine_runs")
    step_logs = sa_relationship("TimeMachineStepLog", back_populates="run", cascade="all, delete-orphan")

    # Index
    __table_args__ = (
        Index('idx_tm_run_project_status', project_id, status),
    )


class TimeMachineStepLog(Base):
    """Time Machine step-by-step execution log"""
    __tablename__ = "time_machine_step_logs"

    id = Column(String, primary_key=True, default=generate_uuid)
    run_id = Column(String, ForeignKey("time_machine_runs.id"), nullable=False, index=True)

    # Time information
    step_number = Column(Integer, nullable=False)
    time_window_start = Column(DateTime, nullable=False)
    time_window_end = Column(DateTime, nullable=False)

    # Execution results
    action = Column(String)  # marked_and_advanced|reality_injected|skipped|error
    matched_node_id = Column(String)
    match_confidence = Column(Float, default=0.0)
    search_summary = Column(Text)
    reasoning = Column(Text)

    # Step output
    new_nodes_count = Column(Integer, default=0)
    frontier_count = Column(Integer, default=0)

    # Cost
    tokens_used = Column(Integer, default=0)
    cost_usd = Column(Float, default=0.0)

    # Timestamp
    executed_at = Column(DateTime, default=datetime.utcnow)

    # Relationship
    run = sa_relationship("TimeMachineRun", back_populates="step_logs")


class Source(Base):
    """Source Citation Table - Real news/search sources of storage nodes"""
    __tablename__ = "sources"

    id = Column(String, primary_key=True, default=generate_uuid)
    node_id = Column(String, ForeignKey("nodes.id"), nullable=False, index=True)

    # Source type
    source_type = Column(String, nullable=False)  # 'news_api' | 'search_engine' | 'official'
    provider = Column(String, nullable=False)     # 'google_news' | 'tavily' | 'newsapi_org' | 'perplexity'

    # Content
    url = Column(String, nullable=False)          # Original link
    title = Column(String, nullable=False)        # Title
    source_name = Column(String)                  # Media name (Reuters, Bloomberg...).
    published_at = Column(DateTime)               # Release time
    snippet = Column(Text)                        # Summary fragment

    # Credibility
    relevance_score = Column(Float, default=0.0)  # The relevance with the node (0-1)

    # Timestamp
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationship
    node = sa_relationship("Node", back_populates="sources")

    # Index
    __table_args__ = (
        Index('idx_source_node', node_id),
        Index('idx_source_type_provider', source_type, provider),
    )


class SourceConfig(Base):
    """Information Source Configuration Table - Information Source Settings at Project Level"""
    __tablename__ = "source_configs"

    id = Column(String, primary_key=True, default=generate_uuid)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, unique=True, index=True)

    # Activated information source (JSON array)
    enabled_providers = Column(Text)  # ['google_news', 'tavily', ...]

    # API Keys (JSON, encrypted storage)
    api_keys = Column(Text)  # {'newsapi_org': 'xxx', ...}

    # Search parameters
    search_language = Column(String, default="zh")  # 'zh' | 'en'
    search_region = Column(String, default="CN")    # 'CN' | 'US' | ...

    # Timestamp
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationship
    project = sa_relationship("Project", back_populates="source_config")
