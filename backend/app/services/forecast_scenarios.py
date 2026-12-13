"""Bounded forward scenarios over a frozen research snapshot; never writes KG."""

from pydantic import Field

from app.models.linear_forecast import Contract
from app.prompts.forecast_lab import SCENARIOS


class ScenarioStep(Contract):
    event: str = Field(min_length=1, max_length=1200)
    condition: str = Field(min_length=1, max_length=1200)


class ScenarioPath(Contract):
    title: str = Field(min_length=1, max_length=200)
    explanation: str = Field(min_length=1, max_length=2000)
    conjecture: str = Field(min_length=1, max_length=2000)
    fact_ids: list[str] = Field(default_factory=list)
    steps: list[ScenarioStep] = Field(min_length=1, max_length=2)


class ScenarioGraph(Contract):
    paths: list[ScenarioPath] = Field(max_length=2)
    limitation: str = Field(min_length=1, max_length=3000)


async def generate_scenarios(service, state):
    # Feed facts and their actual excerpts, not full pages or previous forecasts.
    kg = state.knowledge_graph.model_dump(mode="json")
    for source in kg["evidence"]:
        source["content"] = "\n".join(
            quote.text
            for fact in state.knowledge_graph.facts
            for quote in fact.quotes
            if quote.evidence_id == source["id"]
        ) or source["note"]
    result = await service.call(
        "scenarios", SCENARIOS,
        dict(brief=state.brief.model_dump(mode="json"),
             knowledge_graph=kg, knowledge_as_of=max(
                 (e.retrieved_at for e in state.knowledge_graph.evidence),
                 default=state.as_of).isoformat()),
        ScenarioGraph,
    )
    known = {fact.id for fact in state.knowledge_graph.facts}
    for path in result.paths:
        if set(path.fact_ids) - known:
            raise ValueError("The scenario path refers to an unknown knowledge graph fact ID.")
    return result
