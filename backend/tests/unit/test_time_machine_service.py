from datetime import date, datetime
from types import SimpleNamespace

import pytest

from app.db import models
from app.services import time_machine_service as time_machine_module
from app.services.search_service import GroundedSearchResponse
from app.services.time_machine_service import (
    TimeMachineConfig,
    TimeMachineService,
    TimeMachineStepResult,
)
from app.prompts.utils import has_complete_match_checks


def test_match_checks_fail_closed_and_require_all_six_dimensions():
    complete = {
        "same_actor": True,
        "same_direction": True,
        "same_status": True,
        "same_timing": True,
        "defining_mechanism_supported": True,
        "event_in_window": True,
    }

    assert has_complete_match_checks({"match_checks": complete})
    assert not has_complete_match_checks({"match_checks": {**complete, "same_timing": False}})
    assert not has_complete_match_checks({})


def test_time_window_count_matches_the_start_endpoint_formula():
    """Less than a range of interval is a window that cannot be overstated in the response."""
    service = TimeMachineService.__new__(TimeMachineService)
    start = date(2026, 9, 20)
    end = date(2026, 9, 25)
    interval_days = 7

    response_count = ((end - start).days + interval_days - 1) // interval_days

    assert response_count == len(service._calculate_time_steps(start, end, interval_days)) == 1


def test_time_machine_separates_judgment_and_generation_models(monkeypatch):
    judgment_service = object()
    generation_service = object()
    monkeypatch.setattr(
        time_machine_module,
        "get_judgment_llm_service",
        lambda: judgment_service,
    )

    service = TimeMachineService(
        search_service=object(),
        generation_llm_service=generation_service,
        linear_service=object(),
    )

    assert service.llm_service is judgment_service
    assert service.generation_llm_service is generation_service


def test_time_machine_keeps_search_topic_separate_from_reasoning_context():
    config = TimeMachineConfig(
        start_date=date(2025, 1, 1),
        end_date=date(2025, 1, 8),
        topic="short search query",
        context="Detailed facts known at the historical starting point.",
    )

    assert config.topic == "short search query"
    assert config.reasoning_context == "Detailed facts known at the historical starting point."


def test_time_machine_uses_topic_when_optional_context_is_empty():
    config = TimeMachineConfig(
        start_date=date(2025, 1, 1),
        end_date=date(2025, 1, 8),
        topic="fallback context",
    )

    assert config.reasoning_context == "fallback context"


@pytest.mark.asyncio
async def test_reality_injection_uses_generation_model(monkeypatch):
    service = TimeMachineService.__new__(TimeMachineService)

    class JudgmentService:
        async def generate(self, **_):
            pytest.fail("Reality node prose must not use the judgment model")

    class GenerationService:
        async def generate(self, **_):
            return SimpleNamespace(
                success=True,
                parsed_json={"label": "实际发展", "description": "事实"},
                input_tokens=10,
                output_tokens=5,
                reported_cost_usd=0.001,
            )

    async def no_rate_limit_wait():
        return None

    service.llm_service = JudgmentService()
    service.generation_llm_service = GenerationService()
    monkeypatch.setattr(time_machine_module, "wait_for_rate_limit", no_rate_limit_wait)

    result = await service._generate_reality_node(
        project_context="Context",
        search_content="Evidence",
        window_start_str="2025-01-01",
        window_end_str="2025-01-08",
        frontier_nodes=[],
        fallback_label="Fallback event",
        fallback_description="Fallback facts",
    )

    assert result == {
        "label": "实际发展",
        "description": "事实",
        "key_facts": [],
        "tokens": 15,
        "cost_usd": 0.001,
    }


@pytest.mark.asyncio
async def test_reality_injection_uses_evidence_summary_if_prose_generation_fails(monkeypatch):
    """Failure to inject files cannot be disguised as a model output; it should be clear that the evidence has been retrieved."""
    service = TimeMachineService.__new__(TimeMachineService)

    class GenerationService:
        async def generate(self, **_):
            return SimpleNamespace(
                success=False, parsed_json=None, error="OpenRouter HTTP 429",
                input_tokens=10, output_tokens=0,
            )

    async def no_rate_limit_wait():
        return None

    service.generation_llm_service = GenerationService()
    monkeypatch.setattr(time_machine_module, "wait_for_rate_limit", no_rate_limit_wait)

    result = await service._generate_reality_node(
        project_context="Context",
        search_content="Evidence summary from the historical time window.",
        window_start_str="2025-01-01",
        window_end_str="2025-01-08",
        frontier_nodes=[],
        fallback_label="Evidence-backed fallback",
        fallback_description="Judgment already summarized the verified event.",
    )

    assert result == {
        "label": "Evidence-backed fallback",
        "description": "Judgment already summarized the verified event.",
        "key_facts": [],
        "tokens": 10,
        "cost_usd": 0.0,
    }


@pytest.mark.asyncio
async def test_time_machine_match_disables_reasoning_tokens():
    service = TimeMachineService.__new__(TimeMachineService)

    class JudgmentService:
        kwargs = None

        async def generate(self, **kwargs):
            self.kwargs = kwargs
            return SimpleNamespace(
                success=True,
                parsed_json={
                    "matched_node_index": None,
                    "confidence": 0,
                    "has_significant_unmatched_news": False,
                },
                input_tokens=10,
                output_tokens=5,
            )

    service.llm_service = JudgmentService()
    await service._analyze_frontier_match_with_time(
        frontier_nodes=[{"id": "node-1", "label": "Candidate", "description": ""}],
        search_result=SimpleNamespace(content="Evidence"),
        project_context="Context",
        window_start_str="2025-01-01",
        window_end_str="2025-01-08",
    )

    assert service.llm_service.kwargs["reasoning"] == {"enabled": False}


@pytest.mark.asyncio
async def test_time_machine_does_not_mark_a_rejected_prediction_and_cleans_suggestion_label():
    service = TimeMachineService.__new__(TimeMachineService)

    class JudgmentService:
        async def generate(self, **_):
            return SimpleNamespace(
                success=True,
                parsed_json={
                    "matched_node_index": "1",
                    "confidence": "0.95",
                    "outcome_type": "rejected",
                    "has_significant_unmatched_news": True,
                    "suggested_branch_if_unmatched": {
                        "label": "Node 3 [abc123]: Verified actual development",
                        "description": "Evidence-backed event",
                    },
                },
                input_tokens=10,
                output_tokens=5,
                reported_cost_usd=0.001,
            )

    service.llm_service = JudgmentService()
    result = await service._analyze_frontier_match_with_time(
        frontier_nodes=[{"id": "node-1", "label": "Prediction", "description": ""}],
        search_result=SimpleNamespace(content="Contradictory evidence"),
        project_context="Context",
        window_start_str="2025-01-01",
        window_end_str="2025-01-08",
    )

    assert result["best_match"] is None
    assert result["suggested_branch"]["label"] == "Verified actual development"


@pytest.mark.asyncio
async def test_significant_unmatched_event_injects_reality_then_advances(monkeypatch):
    """The injection branch must replace the old frontier and move from the actual nodes that have occurred."""
    service = TimeMachineService.__new__(TimeMachineService)

    class SearchService:
        provider = "test"

        async def search_and_analyze_time_bounded(self, **_):
            return GroundedSearchResponse(
                content="An important, unrelated event happened.", success=True,
                search_results=[], input_tokens=3, output_tokens=2,
            )

        def estimate_cost(self, *_):
            return 0.0

    class JudgmentService:
        async def generate(self, **_):
            return SimpleNamespace(
                success=True,
                parsed_json={
                    "matched_node_index": None,
                    "confidence": 0,
                    "has_significant_unmatched_news": True,
                    "suggested_branch_if_unmatched": {
                        "label": "Unexpected reality", "description": "Actual event",
                    },
                },
                input_tokens=10, output_tokens=5,
            )

    class GenerationService:
        async def generate(self, **_):
            return SimpleNamespace(
                success=True,
                parsed_json={"label": "Confirmed reality", "description": "Evidence-backed fact"},
                input_tokens=8, output_tokens=4,
            )

    class LinearService:
        async def advance_one_step(self, *, nodes, current_frontier, current_step, **_):
            reality_node = next(node for node in nodes if node["id"] == current_frontier[0])
            assert reality_node["reality_status"] == "happened"
            assert current_step == 2
            return SimpleNamespace(
                success=True, step_number=3, total_tokens=0,
                new_nodes=[{"id": "next", "reality_status": "pending"}],
                new_edges=[], new_frontier=["next"],
            )

    async def no_rate_limit_wait():
        return None

    monkeypatch.setattr(time_machine_module, "wait_for_rate_limit", no_rate_limit_wait)
    service.search_service = SearchService()
    service.llm_service = JudgmentService()
    service.generation_llm_service = GenerationService()
    service.linear_service = LinearService()
    nodes = [
        {"id": "parent", "label": "Parent", "reality_status": "happened"},
        {"id": "candidate", "label": "Prediction", "reality_status": "pending", "is_frontier": True},
    ]
    edges = [{"id": "e1", "source_id": "parent", "target_id": "candidate"}]
    frontier = ["candidate"]

    result = await service._execute_single_step(
        step_number=1,
        time_window_start=datetime(2025, 1, 1), time_window_end=datetime(2025, 1, 8),
        nodes=nodes, edges=edges, frontier=frontier, current_step=1,
        config=TimeMachineConfig(
            start_date=date(2025, 1, 1), end_date=date(2025, 1, 8), topic="Replay",
        ),
        project_id="project-1",
    )

    injected = next(node for node in nodes if node["label"] == "Confirmed reality")
    assert result.success and result.action == "reality_injected"
    assert nodes[1]["reality_status"] == "excluded"
    assert injected["reality_status"] == "happened"
    assert injected["actual_time"] == "2025-01-08T00:00:00"
    assert frontier == ["next"]


def create_project_and_run(test_db, status="pending"):
    project = models.Project(
        name="Time Machine test",
        context="Historical replay test",
        reasoning_mode="linear",
    )
    test_db.add(project)
    test_db.flush()

    run = models.TimeMachineRun(
        project_id=project.id,
        start_date=datetime(2025, 1, 1),
        end_date=datetime(2025, 1, 8),
        step_interval_days=7,
        max_branches_per_step=2,
        topic="Historical replay test",
        status=status,
        total_steps=1,
    )
    test_db.add(run)
    test_db.commit()
    return project, run


@pytest.mark.asyncio
async def test_search_failure_stops_the_step_without_advancing(monkeypatch):
    service = TimeMachineService.__new__(TimeMachineService)

    class SearchService:
        async def search_and_analyze_time_bounded(self, **_):
            return GroundedSearchResponse(
                content="",
                success=False,
                error="search unavailable",
                input_tokens=3,
                output_tokens=2,
            )

        def estimate_cost(self, input_tokens, output_tokens):
            return (input_tokens + output_tokens) / 1_000_000

    async def no_rate_limit_wait():
        return None

    monkeypatch.setattr(time_machine_module, "wait_for_rate_limit", no_rate_limit_wait)
    service.search_service = SearchService()

    nodes = [{"id": "node-1", "label": "Candidate", "probability": 0.8}]
    frontier = ["node-1"]
    result = await service._execute_single_step(
        step_number=1,
        time_window_start=datetime(2025, 1, 1),
        time_window_end=datetime(2025, 1, 8),
        nodes=nodes,
        edges=[],
        frontier=frontier,
        current_step=1,
        config=TimeMachineConfig(
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 8),
            topic="Historical replay test",
        ),
        project_id="project-1",
    )

    assert not result.success
    assert result.action == "error"
    assert result.tokens_used == 5
    assert frontier == ["node-1"]


@pytest.mark.asyncio
async def test_failed_step_stops_run_without_saving_graph_version(test_db):
    project, run = create_project_and_run(test_db)
    service = TimeMachineService.__new__(TimeMachineService)

    class LinearService:
        async def initialize(self, **_):
            return SimpleNamespace(
                nodes=[], edges=[], current_frontier=[], current_step=0, total_tokens=0
            )

        async def advance_one_step(self, **_):
            return SimpleNamespace(
                success=True,
                new_nodes=[],
                new_edges=[],
                new_frontier=["candidate-1"],
                step_number=1,
                total_tokens=0,
            )

    async def failed_step(**_):
        return TimeMachineStepResult(
            success=False,
            step_number=1,
            time_window_start=datetime(2025, 1, 1),
            time_window_end=datetime(2025, 1, 8),
            action="error",
            tokens_used=5,
            cost_usd=0.01,
            error="search unavailable",
        )

    service.linear_service = LinearService()
    service._calculate_time_steps = lambda *_: [(datetime(2025, 1, 1), datetime(2025, 1, 8))]
    service._execute_single_step = failed_step
    service._save_graph_version = lambda **_: pytest.fail("must not save a partial graph")

    result = await service.execute(
        project_id=project.id,
        config=TimeMachineConfig(
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 8),
            topic="Historical replay test",
        ),
        run_id=run.id,
        db=test_db,
    )

    test_db.refresh(run)
    assert not result.success
    assert run.status == "failed"
    assert run.completed_steps == 0
    assert run.result_version_id is None
    assert test_db.query(models.GraphVersion).filter(
        models.GraphVersion.project_id == project.id
    ).count() == 0
    assert test_db.query(models.TimeMachineStepLog).filter(
        models.TimeMachineStepLog.run_id == run.id
    ).count() == 1


@pytest.mark.asyncio
async def test_cancelled_run_never_starts_or_saves_a_graph_version(test_db):
    project, run = create_project_and_run(test_db, status="cancelled")
    service = TimeMachineService.__new__(TimeMachineService)

    result = await service.execute(
        project_id=project.id,
        config=TimeMachineConfig(
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 8),
            topic="Historical replay test",
        ),
        run_id=run.id,
        db=test_db,
    )

    test_db.refresh(run)
    assert result.success
    assert run.status == "cancelled"
    assert run.result_version_id is None
    assert test_db.query(models.GraphVersion).filter(
        models.GraphVersion.project_id == project.id
    ).count() == 0


@pytest.mark.asyncio
async def test_cancellation_after_last_step_skips_final_graph_version(test_db):
    project, run = create_project_and_run(test_db)
    service = TimeMachineService.__new__(TimeMachineService)

    class LinearService:
        async def initialize(self, **_):
            return SimpleNamespace(
                nodes=[], edges=[], current_frontier=[], current_step=0, total_tokens=0
            )

        async def advance_one_step(self, **_):
            return SimpleNamespace(
                success=True,
                new_nodes=[],
                new_edges=[],
                new_frontier=["candidate-1"],
                step_number=1,
                total_tokens=0,
            )

    async def cancel_after_step(**_):
        run.status = "cancelled"
        return TimeMachineStepResult(
            success=True,
            step_number=1,
            time_window_start=datetime(2025, 1, 1),
            time_window_end=datetime(2025, 1, 8),
            action="skipped",
        )

    service.linear_service = LinearService()
    service._calculate_time_steps = lambda *_: [(datetime(2025, 1, 1), datetime(2025, 1, 8))]
    service._execute_single_step = cancel_after_step
    service._save_graph_version = lambda **_: pytest.fail("must not save a cancelled run")

    result = await service.execute(
        project_id=project.id,
        config=TimeMachineConfig(
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 8),
            topic="Historical replay test",
        ),
        run_id=run.id,
        db=test_db,
    )

    test_db.refresh(run)
    assert result.success
    assert run.status == "cancelled"
    assert run.result_version_id is None
