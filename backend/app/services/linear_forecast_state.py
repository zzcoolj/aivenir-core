"""Atomic, side-effect-free updates for the question-led data contract.

Semantic admission and resolution decisions are explicit inputs, not claims
that these structural validators can establish relevance or real-world truth.
"""

from pydantic import AwareDatetime, Field
from app.models.linear_forecast import (
    Contract,
    ResearchState,
    Entity,
    Evidence,
    Fact,
    Inquiry,
    Forecast,
    Resolution,
)


class ResearchUpdate(Contract):
    checked_at: AwareDatetime
    reason: str = Field(min_length=1)
    entities: list[Entity] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)
    inquiries: list[Inquiry] = Field(default_factory=list)
    forecasts: list[Forecast] = Field(default_factory=list)
    resolution: Resolution | None = None


def append_records(saved, incoming):
    result = list(saved)
    by_id = {item["id"]: item for item in result}
    for item in incoming:
        if item["id"] in by_id:
            if by_id[item["id"]] != item:
                raise ValueError(
                    "Existing evidence, facts and predictions cannot be overwritten"
                )
        else:
            result.append(item)
            by_id[item["id"]] = item
    return result


def apply_update(state: ResearchState, update: ResearchUpdate) -> ResearchState:
    """Validate a complete new state before returning; never mutate the input."""
    if update.checked_at < state.as_of:
        raise ValueError("A check cannot roll the snapshot clock backwards")
    value = state.model_dump(mode="python")
    patch = update.model_dump(mode="python")
    value["as_of"] = update.checked_at
    for name in ("entities", "evidence", "facts"):
        value["knowledge_graph"][name] = append_records(
            value["knowledge_graph"][name], patch[name]
        )
    graph = value["reasoning_graph"]
    saved_forecasts = {f["id"] for f in graph["forecasts"]}
    new_forecasts = [f for f in patch["forecasts"] if f["id"] not in saved_forecasts]
    if graph["resolution"] and new_forecasts:
        raise ValueError("Cannot add forecasts to a resolved target")
    if any(f["assessed_at"] < state.as_of for f in new_forecasts):
        raise ValueError("New forecasts cannot be inserted into past snapshots")
    graph["forecasts"] = append_records(graph["forecasts"], patch["forecasts"])
    inquiries = {q["id"]: q for q in graph["inquiries"]}
    seen = set()
    for item in patch["inquiries"]:
        if item["id"] in seen:
            raise ValueError("Repeated inquiry update")
        seen.add(item["id"])
        old = inquiries.get(item["id"])
        if old and any(
            old[k] != item[k]
            for k in ("target_id", "question", "purpose", "created_at", "about_at")
        ):
            raise ValueError(
                "An inquiry identity cannot be changed into another question"
            )
        inquiries[item["id"]] = item
    graph["inquiries"] = list(inquiries.values())
    if patch["resolution"]:
        if graph["resolution"] and graph["resolution"] != patch["resolution"]:
            raise ValueError("A resolved outcome cannot be silently overwritten")
        graph["resolution"] = patch["resolution"]
    return ResearchState.model_validate(value)
