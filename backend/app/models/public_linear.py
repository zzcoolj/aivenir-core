"""Versioned, read-only website contract. Never expose runtime debug payloads."""
from typing import Literal
from pydantic import BaseModel


class VersionInfo(BaseModel):
    id: str
    parent_version_id: str | None
    version_number: int
    created_at: str | None
    source: str


class CheckInfo(BaseModel):
    id: str
    status: Literal['pending', 'running', 'completed', 'failed']
    started_at: str | None
    completed_at: str | None
    action: str | None
    reason: str | None
    error: str | None
    auto_advance_status: str | None


class WatcherState(BaseModel):
    state: Literal['disabled', 'waiting', 'due', 'running', 'failed', 'stopped', 'not_started']
    enabled: bool
    current_step: int
    max_total_steps: int
    step_window: dict | None
    next_check_at: str | None
    latest_check: CheckInfo | None
    stop_reason: str | None


class PublicCaseSummary(BaseModel):
    slug: str
    title: str
    current_version: VersionInfo


class PublicCase(PublicCaseSummary):
    schema_version: Literal[1] = 1
    selected_version: VersionInfo
    brief: dict
    knowledge_graph: dict
    reasoning_graph: dict
    uncertainties: list[dict]
    watcher: WatcherState


class CaseList(BaseModel):
    schema_version: Literal[1] = 1
    cases: list[PublicCaseSummary]


class VersionList(BaseModel):
    schema_version: Literal[1] = 1
    versions: list[VersionInfo]
    next_before: str | None = None


class CheckList(BaseModel):
    schema_version: Literal[1] = 1
    checks: list[CheckInfo]
    next_offset: int | None = None
