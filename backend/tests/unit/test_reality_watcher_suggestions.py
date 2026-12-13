from types import SimpleNamespace

import pytest

from app.db import models
from app.routers import linear as linear_router
from app.routers import reality_watcher as watcher_router
from app.services import reality_watcher_service
from app.services.reality_watcher_service import (
    FrontierAnalysis,
    MarkData,
    NodeMatch,
    RealityWatcherService,
    WatchRunResult,
)


def test_watcher_uses_the_judgment_model_by_default(monkeypatch):
    judgment_service = object()
    monkeypatch.setattr(
        reality_watcher_service,
        "get_judgment_llm_service",
        lambda: judgment_service,
    )

    service = RealityWatcherService(search_service=object())

    assert service.llm_service is judgment_service


def create_project_run_and_suggestion(test_db):
    project = models.Project(
        name="Watcher suggestion test",
        context="Test watcher suggestion provenance",
        reasoning_mode="linear",
    )
    test_db.add(project)
    test_db.flush()

    config = models.RealityWatcherConfig(project_id=project.id)
    test_db.add(config)
    test_db.flush()

    run = models.RealityWatcherRun(
        config_id=config.id,
        project_id=project.id,
        status="completed",
        run_data='{"suggestion_id": "suggestion-1"}',
    )
    test_db.add(run)
    test_db.flush()

    suggestion = models.WatcherSuggestion(
        project_id=project.id,
        run_id=run.id,
        suggestion_type="add_node",
        suggested_label="Unexpected development",
        suggested_description="A development not covered by the frontier",
        status="pending",
    )
    test_db.add(suggestion)
    test_db.commit()
    return project, run, suggestion


@pytest.mark.asyncio
async def test_suggestion_keeps_its_originating_watcher_run(test_db):
    project, run, _ = create_project_run_and_suggestion(test_db)

    service = RealityWatcherService.__new__(RealityWatcherService)
    suggestion = await service._create_suggestion(
        project_id=project.id,
        run_id=run.id,
        label="Unexpected development",
        description="A development not covered by the frontier",
        search_evidence="Evidence",
        frontier_node_ids=["frontier-1"],
        db=test_db,
    )
    test_db.commit()

    assert suggestion is not None
    assert suggestion.run_id == run.id
    assert suggestion.run.id == run.id


@pytest.mark.asyncio
async def test_accept_suggestion_appends_audit_to_completed_run(test_db, monkeypatch):
    project, run, suggestion = create_project_run_and_suggestion(test_db)

    async def add_branch(**_):
        return {"node_id": "new-node"}

    monkeypatch.setattr(linear_router, "_add_branch_internal", add_branch)

    await watcher_router.accept_watcher_suggestion(
        project.id, suggestion.id, None, test_db
    )

    test_db.refresh(suggestion)
    test_db.refresh(run)
    assert suggestion.status == "accepted"
    assert suggestion.created_node_id == "new-node"
    assert run.status == "completed"
    assert "suggestion_accepted" in run.run_data


@pytest.mark.asyncio
async def test_ignore_suggestion_appends_audit_to_completed_run(test_db):
    project, run, suggestion = create_project_run_and_suggestion(test_db)

    await watcher_router.ignore_watcher_suggestion(project.id, suggestion.id, test_db)

    test_db.refresh(suggestion)
    test_db.refresh(run)
    assert suggestion.status == "ignored"
    assert run.status == "completed"
    assert "suggestion_ignored" in run.run_data


@pytest.mark.asyncio
async def test_execute_entry_passes_run_id_to_service(monkeypatch, test_db):
    captured = {}

    class StubWatcherService:
        async def execute_watch(self, project_id, db, run_id):
            captured.update(project_id=project_id, db=db, run_id=run_id)
            return WatchRunResult(success=True, action="no_action")

    monkeypatch.setattr(
        reality_watcher_service,
        "get_reality_watcher_service",
        lambda: StubWatcherService(),
    )

    db = test_db
    result = await reality_watcher_service.execute_reality_watch(
        "project-1", db, "run-1"
    )

    assert result.success
    assert captured == {"project_id": "project-1", "db": db, "run_id": "run-1"}


@pytest.mark.asyncio
async def test_matched_watcher_run_relies_on_mark_reality_auto_advance(
    test_db,
):
    project = models.Project(
        name="Watcher matching test",
        context="Test matched watcher execution",
        reasoning_mode="linear",
    )
    test_db.add(project)
    test_db.flush()
    test_db.add(models.RealityWatcherConfig(project_id=project.id))
    test_db.commit()

    class SearchResult:
        success = True
        content = "Relevant current event"
        input_tokens = 10
        output_tokens = 5
        search_results = []

    class SearchService:
        async def search_and_analyze(self, **_):
            return SearchResult()

        def estimate_cost(self, *_):
            return 0.01

    service = RealityWatcherService.__new__(RealityWatcherService)
    service.search_service = SearchService()
    service._get_frontier_nodes = lambda *_: [{"id": "node-1", "label": "Candidate"}]
    service._build_search_query = lambda *_: "query"

    async def analyze(**_):
        return FrontierAnalysis(
            best_match=NodeMatch(
                node_id="node-1",
                node_label="Candidate",
                confidence=0.9,
                mark_data=MarkData(outcome_type="confirmed", actual_outcome="Occurred"),
                reasoning="Matches current event",
            )
        )

    async def mark(**_):
        # mark_node_as_reality already owns the one-layer auto-advance.
        return {
            "success": True,
            "auto_advanced": True,
            "auto_advance_status": "advanced",
        }

    async def direct_advance(*_):
        raise AssertionError("Watcher must not advance a second time")

    service._analyze_frontier_match = analyze
    service._execute_mark = mark
    service._attach_sources_to_node = lambda **_: None
    service._execute_advance = direct_advance

    result = await service.execute_watch(project.id, test_db, "run-1")

    assert result.success
    assert result.action == "marked_and_advanced"
    assert result.auto_advance_status == "advanced"


def test_watcher_run_response_exposes_recoverable_auto_advance_status(test_db):
    project, run, _ = create_project_run_and_suggestion(test_db)
    run.action = "marked"
    run.run_data = '{"auto_advance_status": "rate_limited"}'
    test_db.commit()

    response = watcher_router._watcher_run_response(run)

    assert response.action == "marked"
    assert response.auto_advance_status == "rate_limited"


@pytest.mark.asyncio
async def test_analysis_tokens_belong_to_its_own_result():
    service = RealityWatcherService.__new__(RealityWatcherService)

    class LlmService:
        kwargs = None

        async def generate(self, **_):
            self.kwargs = _
            return SimpleNamespace(
                success=False,
                parsed_json=None,
                error="Invalid analysis response",
                input_tokens=12,
                output_tokens=8,
            )

    service.llm_service = LlmService()
    analysis = await service._analyze_frontier_match(
        frontier_nodes=[{"id": "node-1", "label": "Candidate", "description": ""}],
        search_result=SimpleNamespace(content="News"),
        project_context="Context",
    )

    assert analysis.tokens_used == 20
    assert service.llm_service.kwargs["reasoning"] == {"enabled": False}


@pytest.mark.asyncio
async def test_trigger_rejects_a_second_active_run(test_db):
    project, run, _ = create_project_run_and_suggestion(test_db)
    active_run = models.RealityWatcherRun(
        config_id=run.config_id,
        project_id=project.id,
        status="running",
    )
    test_db.add(active_run)
    test_db.commit()

    from fastapi import BackgroundTasks

    with pytest.raises(watcher_router.HTTPException) as exc_info:
        await watcher_router.trigger_watcher_run(
            project.id,
            BackgroundTasks(),
            through_date=None,
            db=test_db,
        )

    assert exc_info.value.status_code == 409


@pytest.mark.asyncio
async def test_legacy_enable_does_not_schedule_a_watcher_run(test_db):
    project = models.Project(
        name="Manual reality check",
        context="Watcher is manual until a scheduler exists",
        reasoning_mode="linear",
    )
    test_db.add(project)
    test_db.commit()

    response = await watcher_router.enable_watcher(project.id, test_db)

    config = test_db.query(models.RealityWatcherConfig).filter(
        models.RealityWatcherConfig.project_id == project.id
    ).one()
    assert response.success
    assert "Automatic scheduling is not available" in response.message
    assert config.is_enabled is True
    assert test_db.query(models.RealityWatcherRun).filter(
        models.RealityWatcherRun.project_id == project.id
    ).count() == 0
