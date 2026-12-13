from unittest.mock import AsyncMock

import pytest

from app.services import langgraph_service
from app.services.llm_service import LLMResponse
from app.services.node_merger_service import MergeGroup, NodeMergeResult
from app.prompts.utils import infer_output_language


def _state():
    return {
        "project_id": "project-1",
        "context": "An English-language scenario.",
        "stakeholders": [],
        "max_end_states": 3,
        "num_paths_per_end_state": 1,
        "max_path_depth": 3,
        "enable_node_merge": False,
        "style_prefix": None,
        "end_states": [],
        "paths": [],
        "nodes": [],
        "edges": [],
        "llm_calls": [],
        "errors": [],
        "current_end_state_index": 0,
    }


@pytest.mark.asyncio
async def test_end_state_probabilities_are_normalized_and_cost_recorded(monkeypatch):
    service = type("Service", (), {"model": "test/model", "generate": AsyncMock()})()
    service.generate.return_value = LLMResponse(
        content="{}",
        success=True,
        parsed_json={
            "end_states": [
                {"id": "a", "label": "A", "probability": 0.4},
                {"id": "b", "label": "B", "probability": 0.28},
                {"id": "c", "label": "C", "probability": 0.2},
            ]
        },
        input_tokens=10,
        output_tokens=20,
        reported_cost_usd=0.001,
    )
    monkeypatch.setattr(langgraph_service, "get_llm_service", lambda: service)
    monkeypatch.setattr(langgraph_service, "wait_for_rate_limit", AsyncMock())

    result = await langgraph_service.generate_end_states_node(_state())

    assert result["errors"] == []
    assert sum(item["probability"] for item in result["end_states"]) == pytest.approx(1.0)
    assert result["llm_calls"][0]["cost_usd"] == 0.001
    prompt = service.generate.call_args.args[0]
    assert prompt.startswith("You are a strategic forecasting expert.")
    assert "MANDATORY OUTPUT LANGUAGE: English" in prompt


@pytest.mark.asyncio
async def test_invalid_end_state_probability_fails_closed(monkeypatch):
    service = type("Service", (), {"model": "test/model", "generate": AsyncMock()})()
    service.generate.return_value = LLMResponse(
        content="{}",
        success=True,
        parsed_json={"end_states": [{"id": "a", "label": "A", "probability": 1.2}]},
    )
    monkeypatch.setattr(langgraph_service, "get_llm_service", lambda: service)
    monkeypatch.setattr(langgraph_service, "wait_for_rate_limit", AsyncMock())

    result = await langgraph_service.generate_end_states_node(_state())

    assert result["end_states"] == []
    assert result["errors"] == ["End state probabilities must be finite non-negative numbers"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("A customer-facing product launch with multiple stakeholders.", "English"),
        ("这是一个涉及多个利益相关者的复杂决策。", "Chinese"),
        ("Cette décision concerne les clients et les équipes dans une entreprise française.", "French"),
    ],
)
def test_infer_output_language_for_supported_locales(text, expected):
    assert infer_output_language(text) == expected


def test_path_graph_has_one_canonical_initial_root():
    nodes, edges = langgraph_service._build_graph_from_paths(
        [
            {
                "id": "path-a",
                "end_state_id": "end-a",
                "steps": [{"id": "a-1", "step_number": 1, "label": "A", "probability": 0.6}],
            },
            {
                "id": "path-b",
                "end_state_id": "end-b",
                "steps": [{"id": "b-1", "step_number": 1, "label": "B", "probability": 0.4}],
            },
        ],
        [
            {"id": "end-a", "label": "A end", "probability": 0.6},
            {"id": "end-b", "label": "B end", "probability": 0.4},
        ],
    )

    assert next(node for node in nodes if node["id"] == "initial")["node_type"] == "initial"
    assert {(edge["source"], edge["target"]) for edge in edges if edge["source"] == "initial"} == {
        ("initial", "a-1"),
        ("initial", "b-1"),
    }


@pytest.mark.parametrize(
    ("language", "expected_label"),
    [("English", "Current situation"), ("French", "Situation actuelle"), ("Chinese", "当前状态")],
)
def test_path_graph_localizes_virtual_initial_root(language, expected_label):
    nodes, _ = langgraph_service._build_graph_from_paths(
        paths=[],
        end_states=[],
        output_language=language,
    )

    assert nodes[0]["label"] == expected_label


def test_snapshot_maps_the_canonical_root_without_duplicate_edges():
    result = langgraph_service.SimulationResult(
        success=True,
        end_states=[{"id": "end-a", "label": "终局", "description": "", "probability": 1.0}],
        nodes=[
            {"id": "initial", "label": "当前状态", "description": "起点", "node_type": "initial"},
            {"id": "shared", "label": "共同准备", "description": "", "node_type": "step", "step_number": 1},
            {"id": "end-a", "label": "终局", "description": "", "node_type": "end_state"},
        ],
        edges=[
            {"id": "root", "source": "initial", "target": "shared", "probability": 1.0},
            {"id": "finish", "source": "shared", "target": "end-a", "probability": 1.0},
        ],
    )

    from app.routers.simulation import _build_snapshot_data
    snapshot = _build_snapshot_data(result, "context", [])

    initial = next(node for node in snapshot["nodes"] if node["node_type"] == "initial")
    shared = next(node for node in snapshot["nodes"] if node["label"] == "共同准备")
    root_edges = [edge for edge in snapshot["edges"] if edge["source_id"] == initial["id"]]
    assert [(edge["source_id"], edge["target_id"]) for edge in root_edges] == [(initial["id"], shared["id"])]


@pytest.mark.asyncio
async def test_end_state_run_always_applies_merge_stage():
    final_state = _state()
    final_state.update({
        "end_states": [{"id": "end-a", "label": "A", "probability": 1.0}],
        "paths": [],
        "nodes": [
            {"id": "initial", "node_type": "initial"},
            {"id": "first", "node_type": "step", "step_number": 1, "reality_status": "pending"},
            {"id": "second", "node_type": "step", "step_number": 1, "reality_status": "pending"},
        ],
        "edges": [
            {"id": "root-first", "source": "initial", "target": "first"},
            {"id": "root-second", "source": "initial", "target": "second"},
        ],
    })

    class Compiled:
        async def ainvoke(self, _state):
            return final_state

    class Merger:
        llm_service = type("LLM", (), {"model": "test/merge"})()

        async def merge_similar_nodes(self, **kwargs):
            assert kwargs["nodes"] == final_state["nodes"]
            return NodeMergeResult(
                success=True,
                merge_groups=[MergeGroup("g", ["first", "second"], "same", "shared", "shared", "first", 0.9)],
                nodes_before=3,
                nodes_after=2,
                merged_nodes=[{"id": "initial", "node_type": "initial"}, {"id": "first", "node_type": "step"}],
                merged_edges=[{"id": "root-first", "source": "initial", "target": "first"}],
            )

    service = langgraph_service.SimulationService()
    service._compiled = Compiled()

    result = await service.run_simulation(
        project_id="project-1",
        context="A scenario.",
        stakeholders=[],
        node_merger_service=Merger(),
    )

    assert result.success
    assert [node["id"] for node in result.nodes] == ["initial", "first"]
    assert result.node_merge_result["groups"] == 1
