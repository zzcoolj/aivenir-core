from types import SimpleNamespace

import pytest

from app.services.forecast_service import ForecastService


@pytest.mark.asyncio
async def test_forecast_returns_a_report_without_mutating_its_tree_input():
    service = ForecastService.__new__(ForecastService)

    class GenerationService:
        async def generate(self, *_args, **_kwargs):
            return SimpleNamespace(
                success=True,
                parsed_json={
                    "scenarios": [{"title": "Scenario", "probability": 1.0}],
                    "analysis_summary": "Summary",
                },
                input_tokens=10,
                output_tokens=20,
            )

    service.llm_service = GenerationService()
    nodes = [{"id": "initial", "label": "Initial"}]
    edges = []
    frontier = ["initial"]

    result = await service.generate_forecast(
        project_id="project-1", context="Context", stakeholders=[], nodes=nodes,
        edges=edges, frontier=frontier, reality_checkpoints=[], current_step=1,
        num_scenarios=2,
    )

    assert result.success
    assert result.scenarios[0]["id"] == "scenario_1"
    assert result.tokens_used == 30
    assert nodes == [{"id": "initial", "label": "Initial"}]
    assert edges == []
    assert frontier == ["initial"]
