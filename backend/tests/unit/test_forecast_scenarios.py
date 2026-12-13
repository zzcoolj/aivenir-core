"""Offline checks for frozen-input scenario generation, not model-quality claims."""

from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

import forecast_lab as server
from app.services.forecast_scenarios import ScenarioGraph, generate_scenarios
from app.models.linear_forecast import Evidence
from tests.unit.test_forecast_lab import card, model


def graph():
    return dict(paths=[dict(title="Possible route", explanation="Worth exploring",
                           conjecture="Both changes are hypothetical", fact_ids=[],
                           steps=[dict(event="A public announcement may appear", condition="If organizers proceed"),
                                  dict(event="A gathering may follow", condition="If the call attracts participants")])],
                limitation="No new search; not exhaustive")


@pytest.mark.asyncio
async def test_scenarios_call_once_leave_snapshot_unchanged():
    state = card().initial_state()
    before = state.model_dump(mode="json")
    service = SimpleNamespace(call=AsyncMock(return_value=ScenarioGraph(**graph())))
    result = await generate_scenarios(service, state)
    assert len(result.paths[0].steps) == 2
    service.call.assert_awaited_once()
    payload = service.call.call_args.args[2]
    assert payload["brief"] == before["brief"]
    assert "reasoning_graph" not in payload  # Do not seed generation with a previous answer.
    assert state.model_dump(mode="json") == before


@pytest.mark.asyncio
async def test_unknown_references_stop_instead_of_silent_remapping():
    value = graph()
    value["paths"][0]["fact_ids"] = ["invented"]
    service = SimpleNamespace(call=AsyncMock(return_value=ScenarioGraph(**value)))
    with pytest.raises(ValueError, match="unknown knowledge graph fact ID"):
        await generate_scenarios(service, card().initial_state())


@pytest.mark.asyncio
async def test_material_cutoff_is_not_the_later_processing_time():
    state = card().initial_state()
    acquired = state.as_of - timedelta(days=1)
    state.knowledge_graph.evidence.append(Evidence(
        id="source", title="Earlier material", content="Original body", retrieved_at=acquired))
    service = SimpleNamespace(call=AsyncMock(return_value=ScenarioGraph(**graph())))
    await generate_scenarios(service, state)
    assert service.call.call_args.args[2]["knowledge_as_of"] == acquired.isoformat()


def test_structural_limits_allow_short_or_empty_routes():
    value = graph()
    path = deepcopy(value["paths"][0])
    value["paths"] = [path, path, path]
    with pytest.raises(ValueError):
        ScenarioGraph(**value)
    value["paths"] = [deepcopy(path)]
    value["paths"][0]["steps"] *= 2
    with pytest.raises(ValueError):
        ScenarioGraph(**value)
    assert ScenarioGraph(paths=[], limitation="Insufficient materials").paths == []


def test_frozen_endpoint_persists_new_run_without_search_or_source_edits(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.setattr(server, "get_search_service", lambda: pytest.fail("No search allowed"))
    monkeypatch.setattr(server, "get_judgment_llm_service", lambda: pytest.fail("No judge allowed"))
    generator = model(iter([graph()]))
    monkeypatch.setattr(server, "get_llm_service", lambda: generator)
    identifier = "f73c2f77-3131-4949-8c42-f4724eca39f0"
    state = card().initial_state().model_dump(mode="json")
    state["knowledge_graph"]["evidence"] = [dict(id="source", title="Source", content="An announcement",
        retrieved_at=state["as_of"], published_at=None, url="https://example.org", note="fixture")]
    source = dict(id=identifier, status="succeeded", round=3, card=card().model_dump(mode="json"),
                  state=state, events=[], versions=[], annotations=[])
    server.save(source)
    before = (tmp_path / f"{identifier}.json").read_bytes()
    with TestClient(server.app) as client:
        created = client.post(f"/api/forecast-lab/runs/{identifier}/scenarios").json()
        # TestClient executes the scheduled task before the next request.
        import time
        for _ in range(100):
            result = client.get(f"/api/forecast-lab/runs/{created['id']}").json()
            if result["status"] != "running":
                break
            time.sleep(0.01)
        assert result["status"] == "succeeded", result.get("error")
        assert result["state"] == source["state"]
        assert result["scenario_graph"] == graph()
        assert [e["stage"] for e in result["events"]] == ["snapshot", "scenarios", "save_scenarios"]
        assert client.post(f"/api/forecast-lab/runs/{created['id']}/checks").status_code == 422
        assert generator.generate.call_count == 1
        assert (tmp_path / f"{identifier}.json").read_bytes() == before
