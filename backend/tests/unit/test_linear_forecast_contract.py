"""Structural guarantees, not tests of model accuracy or news semantics."""

import pytest
from pydantic import ValidationError

from app.models.linear_forecast import ResearchState
from app.services.linear_forecast_state import ResearchUpdate, apply_update
from scripts.validate_question_led_contract import at, run_demo, source


def state_at(index):
    run = run_demo()
    return ResearchState.model_validate(
        run["initial_state"] if index == 0 else run["events"][index - 1]["output"]
    )


def test_lifecycle_preserves_prediction_history_and_does_not_infer_outcome():
    run = run_demo()
    states = [ResearchState.model_validate(e["output"]) for e in run["events"]]
    assert len(states) == 8
    assert (
        len(states[1].reasoning_graph.forecasts) == 1
    )  # inquiry answered, no new forecast
    assert len(states[2].reasoning_graph.forecasts) == 1  # no news
    assert (
        len(states[4].knowledge_graph.facts) == 3
    )  # conflict is evidence, not two facts
    assert states[4].reasoning_graph.forecasts[-1].answer is None
    assert states[5].reasoning_graph.resolution is None  # cancellation announcement
    assert (
        states[6].reasoning_graph.resolution is None
    )  # deadline passed with no evidence
    final = states[-1]
    assert [p.id for p in final.reasoning_graph.forecasts] == ["P1", "P2", "P3", "P4"]
    assert final.reasoning_graph.resolution.fact_ids == ["F5"]
    assert {f.id for f in final.knowledge_graph.facts}.isdisjoint(
        {"P1", "P2", "P3", "P4"}
    )
    assert run["synthetic"] and run["model_calls"] == 0
    rejected = run["rejected_updates"][0]
    assert rejected["status"] == "failed" and rejected["state_unchanged"]
    assert "quotation is absent" in rejected["error"]


def test_later_retrieval_can_answer_past_question_but_not_rewrite_past_prediction():
    state = state_at(2)
    assert state.reasoning_graph.inquiries[0].answer_fact_ids == ["F2"]
    raw = state.model_dump(mode="json")
    raw["reasoning_graph"]["forecasts"][0]["fact_ids"].append("F2")
    with pytest.raises(ValidationError, match="unavailable"):
        ResearchState.model_validate(raw)


@pytest.mark.parametrize(
    "case",
    [
        "missing_source",
        "wrong_quote",
        "future_fact",
        "wrong_target",
        "missing_entity",
        "duplicate_id",
        "future_source",
        "invalid_answer",
        "missing_basis",
        "broken_history",
        "future_inquiry",
        "missing_limitation",
        "future_limitation",
        "future_inquiry_reference",
    ],
)
def test_invalid_references_and_time_boundaries_are_rejected(case):
    raw = state_at(6).model_dump(mode="json")
    kg, graph = raw["knowledge_graph"], raw["reasoning_graph"]
    f, p = kg["facts"][0], graph["forecasts"][0]
    if case == "missing_source":
        f["quotes"][0]["evidence_id"] = "absent"
    elif case == "wrong_quote":
        f["quotes"][0]["text"] = "not in source"
    elif case == "future_fact":
        f["valid_at"] = at("11-03")
    elif case == "wrong_target":
        f["target_id"] = "other"
    elif case == "missing_entity":
        f["entity_ids"] = ["absent"]
    elif case == "duplicate_id":
        kg["entities"][0]["id"] = "G1"
    elif case == "future_source":
        kg["evidence"][0]["retrieved_at"] = at("11-03")
    elif case == "invalid_answer":
        p["answer"] = "unknown-is-not-an-outcome"
    elif case == "missing_basis":
        p["fact_ids"] = []
    elif case == "broken_history":
        graph["forecasts"][1]["revises_id"] = None
    elif case == "future_inquiry":
        graph["inquiries"][0]["about_at"] = at("11-03")
    elif case == "missing_limitation":
        p["limitation_evidence_ids"] = ["absent"]
    elif case == "future_limitation":
        p["limitation_evidence_ids"] = ["E4a"]
    elif case == "future_inquiry_reference":
        p["inquiry_ids"] = ["I2"]
    with pytest.raises(ValidationError):
        ResearchState.model_validate(raw)


def test_update_is_atomic_even_when_source_is_valid_and_forecast_is_not():
    state = state_at(1)
    before = state.model_dump()
    update = ResearchUpdate(
        checked_at=at("10-30"),
        reason="test",
        evidence=[source("extra", "extra", at("10-30", 10))],
        forecasts=[
            dict(
                id="P2",
                target_id="G1",
                assessed_at=at("10-30"),
                answer="举行",
                reason="test",
                fact_ids=["absent"],
                revises_id="P1",
            )
        ],
    )
    with pytest.raises(ValidationError):
        apply_update(state, update)
    assert state.model_dump() == before


def test_noop_returns_an_independent_snapshot():
    state = state_at(1)
    original_name = state.knowledge_graph.entities[0].name
    result = apply_update(
        state, ResearchUpdate(checked_at=at("10-30"), reason="no update")
    )
    result.knowledge_graph.entities[0].name = "modified returned object"
    assert state.knowledge_graph.entities[0].name == original_name
    assert result.reasoning_graph.forecasts == state.reasoning_graph.forecasts


def test_typed_knowledge_accepts_unknown_time_but_requires_valid_actor():
    raw = state_at(1).model_dump(mode="json")
    f = raw["knowledge_graph"]["facts"][0]
    f.update(kind="Capability", actor_ids=["org"], valid_at=None)
    ResearchState.model_validate(raw)
    f["actor_ids"] = ["paris"]
    with pytest.raises(ValidationError, match="Actor"):
        ResearchState.model_validate(raw)
    f["actor_ids"] = []
    with pytest.raises(ValidationError, match="explicit Actor"):
        ResearchState.model_validate(raw)
    f["kind"] = "Constraint"
    ResearchState.model_validate(raw)  # Preserve a sourced restriction when its actor is unspecified.


@pytest.mark.parametrize("collection", ["evidence", "facts", "forecasts"])
def test_saved_records_cannot_be_silently_overwritten(collection):
    state = state_at(1)
    group = (
        state.reasoning_graph if collection == "forecasts" else state.knowledge_graph
    )
    record = getattr(group, collection)[0].model_dump()
    field = {"evidence": "content", "facts": "statement", "forecasts": "reason"}[
        collection
    ]
    record[field] = "changed"
    with pytest.raises(ValueError, match="overwritten"):
        apply_update(
            state,
            ResearchUpdate(
                checked_at=at("10-30"), reason="test", **{collection: [record]}
            ),
        )


def test_exact_source_reuse_keeps_one_source():
    state = state_at(1)
    result = apply_update(
        state,
        ResearchUpdate(
            checked_at=at("10-30"),
            reason="reuse",
            evidence=state.knowledge_graph.evidence,
        ),
    )
    assert len(result.knowledge_graph.evidence) == 1


def test_inquiry_identity_stays_stable_and_retiring_is_not_answering():
    state = state_at(1)
    q = state.reasoning_graph.inquiries[0].model_dump()
    changed = dict(q, question="another question")
    with pytest.raises(ValueError, match="identity"):
        apply_update(
            state,
            ResearchUpdate(checked_at=at("10-30"), reason="test", inquiries=[changed]),
        )
    result = apply_update(
        state,
        ResearchUpdate(
            checked_at=at("10-30"),
            reason="retire",
            inquiries=[dict(q, status="retired")],
        ),
    )
    assert result.reasoning_graph.inquiries[0].answer_fact_ids == []
    with pytest.raises(ValueError, match="Repeated inquiry"):
        apply_update(
            state,
            ResearchUpdate(checked_at=at("10-30"), reason="test", inquiries=[q, q]),
        )


def test_later_change_does_not_answer_past_question():
    raw = state_at(4).model_dump(mode="json")
    raw["reasoning_graph"]["inquiries"][0].update(
        status="answered", answer_fact_ids=["F3"]
    )
    with pytest.raises(ValidationError, match="later change"):
        ResearchState.model_validate(raw)


def test_resolution_needs_evidence_and_cannot_be_silently_replaced():
    state = state_at(8)
    resolution = state.reasoning_graph.resolution.model_dump()
    with pytest.raises(ValidationError):
        ResearchUpdate(
            checked_at=at("11-03"),
            reason="test",
            resolution=dict(resolution, fact_ids=[]),
        )
    with pytest.raises(ValueError, match="silently overwritten"):
        apply_update(
            state,
            ResearchUpdate(
                checked_at=at("11-03"),
                reason="test",
                resolution=dict(resolution, answer="举行"),
            ),
        )
    new = state.reasoning_graph.forecasts[-1].model_dump()
    new.update(id="P5", revises_id="P4", assessed_at=at("10-31"))
    with pytest.raises(ValueError, match="resolved target"):
        apply_update(
            state,
            ResearchUpdate(checked_at=at("11-03"), reason="test", forecasts=[new]),
        )


def test_target_and_time_cannot_be_changed_by_check_updates():
    for field in ["brief", "uncertainties"]:
        with pytest.raises(ValidationError):
            ResearchUpdate(checked_at=at("10-30"), reason="test", **{field: {}})
    with pytest.raises(ValueError, match="backwards"):
        apply_update(state_at(1), ResearchUpdate(checked_at=at("10-28"), reason="test"))


def test_contract_supports_multiple_outcomes_without_case_specific_rules():
    state = ResearchState.model_validate(
        dict(
            as_of=at("10-29"),
            brief=dict(
                target=dict(
                    id="election",
                    question="Which combination will control the chambers?",
                    window_start=at("11-01"),
                    window_end=at("11-09"),
                    answers=["AA", "AB", "BA", "BB"],
                    resolution_criteria="Certified results for both chambers",
                ),
                scope_include="The two chambers",
            ),
        )
    )
    text = "The polling agency published a new survey."
    result = apply_update(
        state,
        ResearchUpdate(
            checked_at=at("10-30"),
            reason="New survey",
            entities=[dict(id="agency", name="Polling agency", type="Actor")],
            evidence=[source("survey", text, at("10-30", 10))],
            facts=[
                dict(
                    id="poll",
                    statement=text,
                    entity_ids=["agency"],
                    valid_at=at("10-30", 10),
                    quotes=[dict(evidence_id="survey", text=text)],
                    target_id="election",
                    relevance="Survey concerns the target election",
                )
            ],
            forecasts=[
                dict(
                    id="assessment",
                    target_id="election",
                    assessed_at=at("10-30"),
                    answer="AB",
                    reason="Synthetic interface test, not a real election assessment",
                    fact_ids=["poll"],
                )
            ],
        ),
    )
    assert result.reasoning_graph.forecasts[0].answer == "AB"


def test_new_forecast_cannot_be_backdated_before_last_check():
    state = state_at(3)
    forecast = state.reasoning_graph.forecasts[-1].model_dump()
    forecast.update(id="P2", revises_id="P1", assessed_at=at("10-30", 10))
    with pytest.raises(ValueError, match="past snapshots"):
        apply_update(
            state,
            ResearchUpdate(checked_at=at("10-30"), reason="test", forecasts=[forecast]),
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("fact_ids", ["absent"]),
        ("resolved_at", at("11-02", 9)),
        ("answer", "other"),
    ],
)
def test_resolution_rejects_unknown_references_and_unavailable_evidence(field, value):
    raw = state_at(8).model_dump(mode="json")
    raw["reasoning_graph"]["resolution"][field] = value
    with pytest.raises(ValidationError):
        ResearchState.model_validate(raw)


@pytest.mark.parametrize("answers", [[" ", "yes"], ["yes", " yes "]])
def test_answer_space_rejects_blank_and_duplicate_labels(answers):
    raw = state_at(0).model_dump(mode="json")
    raw["brief"]["target"]["answers"] = answers
    with pytest.raises(ValidationError):
        ResearchState.model_validate(raw)


def test_forecast_cannot_be_issued_at_the_exclusive_end_of_target_window():
    raw = state_at(7).model_dump(mode="json")
    raw["reasoning_graph"]["forecasts"][-1]["assessed_at"] = raw["brief"]["target"][
        "window_end"
    ]
    with pytest.raises(ValidationError, match="target window"):
        ResearchState.model_validate(raw)
