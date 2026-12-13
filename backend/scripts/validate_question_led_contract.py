"""Synthetic contract execution only: no model, search, database or application startup."""

import argparse
import hashlib
import json
from pathlib import Path
from pydantic import ValidationError
from app.models.linear_forecast import ResearchState
from app.services.linear_forecast_state import ResearchUpdate, apply_update


def at(day, hour=12):
    return f"2026-{day}T{hour:02}:00:00+01:00"


def source(identifier, content, published, retrieved=None, note=""):
    return dict(
        id=identifier,
        title=identifier + "(Assumed material)",
        content=content,
        published_at=published,
        retrieved_at=retrieved or published,
        note=note,
    )


def fact(identifier, text, evidence, valid, entities=None):
    return dict(
        id=identifier,
        statement=text,
        entity_ids=entities or ["org"],
        valid_at=valid,
        quotes=[dict(evidence_id=evidence, text=text)],
        target_id="G1",
        relevance="Impact on the conduct of the target event or verification of its results",
    )


def run_demo():
    initial = ResearchState.model_validate(
        dict(
            as_of=at("10-29", 9),
            brief=dict(
                target=dict(
                    id="G1",
                    question="Did the rally, which was called for by A, actually take place in Paris at the scheduled weekend?",
                    window_start=at("10-31", 0),
                    window_end=at("11-02", 0),
                    answers=["Held", "Not held"],
                    resolution_criteria="After-action organizer records and independent live reports on the event; evidence continues to be verified in case of conflict",
                ),
                scope_include="The organization A mobilized and the change of location is still included.",
                scope_exclude="Other organizations or independent spontaneous activities",
            ),
        )
    )
    q1 = dict(
        id="I1",
        target_id="G1",
        question="E1 Where is the gathering location mentioned in the original announcement?",
        purpose="Confirmation of the location of activities and determination of whether or not restrictions apply",
        created_at=at("10-29", 12),
        about_at=at("10-29", 12),
    )
    q2 = dict(
        id="I2",
        target_id="G1",
        question="How was the event organized in two of the organizational notices cited in the report?",
        purpose="Verification of current evidence conflicts rather than forecasting future decisions",
        created_at=at("10-30", 16),
        about_at=at("10-30", 16),
    )
    f1 = fact("F1", "The march has been announced by the organization A on weekends.", "E1", at("10-29", 10))
    f2 = fact(
        "F2",
        "The assembly point referred to in the original 29th bulletin has been located in Paris City.",
        "E2",
        at("10-29", 10),
        ["org", "paris"],
    )
    f3 = fact(
        "F3",
        "The competent authorities issued restrictive decisions covering the original location and time period.",
        "E3",
        at("10-30", 12),
        ["paris"],
    )
    f4 = fact(
        "F4", "At 1400 hours on 30 March, OIE issued an original notification announcing the cancellation of the event.", "E5", at("10-30", 14)
    )
    f5 = fact("F5", "The event did not actually take place on the target weekend.", "E6", at("11-02", 0))
    f5["quotes"].append(dict(evidence_id="E7", text=f5["statement"]))
    patches = [
        (
            "Get a bulletin to create conditional initial projections",
            dict(
                checked_at=at("10-29"),
                entities=[dict(id="org", name="Organization A", type="Actor"), dict(id="paris", name="Paris", type="Place")],
                evidence=[source("E1", f1["statement"], at("10-29", 10))],
                facts=[f1],
                inquiries=[q1],
                forecasts=[
                    dict(
                        id="P1",
                        target_id="G1",
                        assessed_at=at("10-29"),
                        answer="Held",
                        reason="There is a call for mobilization, and it's about being set up.",
                        fact_ids=["F1"],
                        inquiry_ids=["I1"],
                        assumptions=["Maintenance of arrangements and practical implementation"],
                    )
                ],
            ),
        ),
        (
            "Later, information was obtained on the location of the site and sub-questions were answered but projections maintained",
            dict(
                checked_at=at("10-30", 10),
                evidence=[source("E2", f2["statement"], at("10-30", 9))],
                facts=[f2],
                inquiries=[dict(**q1, status="answered", answer_fact_ids=["F2"])],
            ),
        ),
        ("No new information added, save check but not force predictions", dict(checked_at=at("10-30", 11))),
        (
            "Target monitoring found unpredicted restrictive decisions",
            dict(
                checked_at=at("10-30", 13),
                evidence=[source("E3", f3["statement"], at("10-30", 12))],
                facts=[f3],
                forecasts=[
                    dict(
                        id="P2",
                        target_id="G1",
                        assessed_at=at("10-30", 13),
                        answer="Not held",
                        reason="Limitations on the enforceability of original arrangements",
                        fact_ids=["F1", "F2", "F3"],
                        assumptions=["Organizer adheres to restrictions and does not change location"],
                        revises_id="P1",
                    )
                ],
            ),
        ),
        (
            "The conflict of origin only limits judgement and does not create two opposite facts.",
            dict(
                checked_at=at("10-30", 16),
                evidence=[
                    source(
                        "E4a",
                        "Media A claimed that the organizers had cancelled their activities.",
                        at("10-30", 15),
                        note="This read time is in conflict with E4b and the original organizer has not yet been obtained",
                    ),
                    source(
                        "E4b",
                        "Media B claims that the organization maintains its original arrangements.",
                        at("10-30", 15),
                        note="This reading is in conflict with E4a and the original text of the organization has not yet been obtained",
                    ),
                ],
                inquiries=[q2],
                forecasts=[
                    dict(
                        id="P3",
                        target_id="G1",
                        assessed_at=at("10-30", 16),
                        answer=None,
                        reason="Material conflict, not enough to choose a reasoned answer",
                        fact_ids=["F3"],
                        inquiry_ids=["I2"],
                        limitation_evidence_ids=["E4a", "E4b"],
                        revises_id="P2",
                    )
                ],
            ),
        ),
        (
            "Access to previously published original notifications, answer questions and revise projections",
            dict(
                checked_at=at("10-30", 18),
                evidence=[
                    source(
                        "E5",
                        f4["statement"],
                        at("10-30", 14),
                        retrieved=at("10-30", 17),
                    )
                ],
                facts=[f4],
                inquiries=[dict(**q2, status="answered", answer_fact_ids=["F4"])],
                forecasts=[
                    dict(
                        id="P4",
                        target_id="G1",
                        assessed_at=at("10-30", 18),
                        answer="Not held",
                        reason="The formal cancellation of the notice supports the judgement that no meeting is taking place and the actual results for the weekend are still not observed",
                        fact_ids=["F4"],
                        inquiry_ids=["I2"],
                        assumptions=["The event was not re-organized."],
                        revises_id="P3",
                    )
                ],
            ),
        ),
        ("Target time passed without proof of result, and no verifications were made.", dict(checked_at=at("11-02", 8))),
        (
            "Ex post facto evidence to match the target, visible verification results",
            dict(
                checked_at=at("11-02", 12),
                evidence=[
                    source("E6", f5["statement"], at("11-02", 10)),
                    source("E7", f5["statement"], at("11-02", 11)),
                ],
                facts=[f5],
                resolution=dict(
                    target_id="G1",
                    resolved_at=at("11-02", 12),
                    answer="Not held",
                    fact_ids=["F5"],
                    reason="After-action material matches the event with the target time.",
                    coverage="Organizer ' s ex post facto and independent live coverage of targeted activities; materials are manually configured, non-machineized",
                ),
            ),
        ),
    ]
    state = initial
    events = []
    for index, (label, patch) in enumerate(patches, 1):
        update = ResearchUpdate.model_validate(dict(reason=label, **patch))
        state = apply_update(state, update)
        events.append(
            dict(
                id=f"check-{index}",
                node_id="apply_update",
                status="succeeded",
                title=label,
                input=update.model_dump(mode="json"),
                output=state.model_dump(mode="json"),
            )
        )
    invalid_update = ResearchUpdate(
        checked_at=at("11-03"),
        reason="Example: The new material is valid, but the quotations from the facts are not in the original text.",
        evidence=[source("E8", "This is an additional material.", at("11-03", 10))],
        facts=[fact("F6", "This sentence is not in the original version.", "E8", at("11-03", 10))],
    )
    before = state.model_dump(mode="json")
    try:
        apply_update(state, invalid_update)
    except ValidationError as exc:
        rejected = dict(
            id="rejected-1",
            node_id="apply_update",
            status="failed",
            source_state_event_id="check-8",
            input=invalid_update.model_dump(mode="json"),
            error=str(exc),
            state_unchanged=state.model_dump(mode="json") == before,
        )
    else:
        raise AssertionError("Invalid quote unexpectedly accepted")
    root = Path(__file__).resolve().parents[1]
    sources = [
        Path("app/models/linear_forecast.py"),
        Path("app/services/linear_forecast_state.py"),
        Path("scripts/validate_question_led_contract.py"),
    ]
    return dict(
        synthetic=True,
        source_hashes={
            str(p): hashlib.sha256((root / p).read_bytes()).hexdigest() for p in sources
        },
        execution="pure_contract",
        model_calls=0,
        semantic_admission="Relevance decisions are manually entered; programs are not semantic filtered",
        initial_state=initial.model_dump(mode="json"),
        events=events,
        rejected_updates=[rejected],
        annotations=[
            dict(
                event_id="check-5",
                note="Conflict expressed in evidence note; automatic detection and resolution of conflict not yet achieved",
            ),
            dict(
                event_id="check-8",
                note="Results verified as visible input;coverage is not proof that the program has validated the adequacy of reporting",
            ),
        ],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run_demo()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            dict(checks=len(result["events"]), model_calls=0, output=str(args.output))
        )
    )
