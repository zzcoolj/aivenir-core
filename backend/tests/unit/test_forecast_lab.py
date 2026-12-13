"""Offline controls. No real user run, search, model or project database writes."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

import forecast_lab as server
from app.services.forecast_lab import ForecastExperiment, TaskCard, now
from app.services.linear_parameters import LinearParameters


def card():
    today = now().date()
    return TaskCard(
        question="Will the planned event happen?",
        start_date=today,
        end_date=today + timedelta(days=3),
        scope_include="The target city",
        resolution_criteria="A direct record matching the event and dates",
    )


def model(data):
    async def generate(*args, **kwargs):
        result = next(data)
        return SimpleNamespace(
            success=True,
            content=str(result),
            parsed_json=result,
            model="offline-fixture",
            provider="mock",
            input_tokens=1,
            output_tokens=1,
            reported_cost_usd=None,
            latency_ms=0,
            error=None,
        )

    return SimpleNamespace(generate=AsyncMock(side_effect=generate))


@pytest.mark.asyncio
@pytest.mark.parametrize("include_invalid_date", [False, True])
async def test_rebuild_reuses_documents_keeps_undated_capability_and_actor_relation(include_invalid_date):
    initial = card().initial_state()
    frozen_at = initial.as_of.isoformat()
    text = "The agency can close the venue."
    extraction = dict(useful=True, reason="Action mechanism", entities=[
        dict(id="a", name="Agency", type="Actor"), dict(id="p", name="Venue", type="Place")],
        facts=[dict(id="f", kind="Capability", statement=text, entity_ids=["a", "p"],
                    actor_ids=["a"], valid_at=None, quote=text, relevance="Explains the relevant authority")])
    if include_invalid_date:
        extraction["facts"].append(dict(extraction["facts"][0], id="future", valid_at=(initial.as_of + timedelta(days=1)).isoformat()))
    generator = model(iter([extraction, dict(changed=True, reason="Limited evidence", answer=None,
        fact_ids=[], inquiry_ids=[], limitation_evidence_ids=[], assumptions=[], inquiries=[])]))
    judge = model(iter([dict(keep_source=True, reason="Supported", decisions=[
        dict(id=f"fact-{i}", decision="accept", reason="Model accepted") for i in range(1, 3 if include_invalid_date else 2)])]))
    events = []
    materials = dict(material_as_of=frozen_at,
        selected=[dict(title="Notice", url="https://example.org", published_date=None)],
        bodies={"https://example.org": text})
    result = await ForecastExperiment(None, None, generator, judge, LinearParameters.defaults(),
        lambda *args: events.append(args) or str(len(events))).run(initial, 1, materials=materials)
    assert len(result.knowledge_graph.facts) == 1
    check = next(e for e in events if e[0] == "candidate_check")
    assert len(check[3]["rejected"]) == int(include_invalid_date)
    fact = result.knowledge_graph.facts[0]
    assert fact.kind == "Capability" and fact.valid_at is None
    assert fact.actor_ids == ["R1N1"] and fact.entity_ids == ["R1N1", "R1N2"]
    assert result.knowledge_graph.entities[1].type == "Place"
    assert result.knowledge_graph.evidence[0].content == text
    assert result.knowledge_graph.evidence[0].retrieved_at.isoformat() == frozen_at
    assert judge.generate.call_count == 1
    assert not {"search", "plan", "read"} & {e[0] for e in events}
    payload = next(e[2]["data"] for e in events if e[0] == "review")
    assert payload["fact_candidates"][0]["actor_ids"] == ["entity-1"]


@pytest.mark.asyncio
@pytest.mark.parametrize("accepted", [True, False])
async def test_real_pipeline_enforces_review_and_preserves_user_question(accepted):
    initial = card().initial_state()
    moment = now().isoformat()
    source = SimpleNamespace(
        title="Original notice",
        url="https://example.org/event",
        snippet="NOT THE ARTICLE BODY",
        published_date=moment,
    )
    search = SimpleNamespace(
        search_and_analyze=AsyncMock(
            return_value=SimpleNamespace(
                success=True, search_results=[source, source], metadata={}, error=None
            )
        )
    )
    reader = SimpleNamespace(
        read=AsyncMock(return_value={source.url: "The organizer announced the event."})
    )
    extract = dict(
        useful=True,
        reason="Direct event notice",
        entities=[dict(id="a", name="Organizer", type="Actor"), dict(id="b", name="Venue", type="Place")],
        facts=[
            dict(
                id="f",
                statement="The organizer announced the event.",
                entity_ids=["a", "b"],
                valid_at=moment,
                quote="The organizer announced the event.",
                relevance="Announcement for the target event",
            )
        ],
    )
    assessment = dict(
        changed=True,
        reason="Limited evidence",
        answer="发生" if accepted else None,
        fact_ids=["R1F1"] if accepted else [],
        inquiry_ids=[],
        limitation_evidence_ids=[],
        assumptions=[],
        inquiries=[],
    )
    generate = model(
        iter(
            [
                dict(query="target event city", reason="Target monitoring"),
                extract,
                assessment,
            ]
        )
    )
    judge = model(
        iter(
            [
                dict(
                    keep_source=accepted,
                    reason="review",
                    decisions=[
                        dict(
                            id="fact-1",
                            decision="accept" if accepted else "reject",
                            reason="review",
                        )
                    ],
                )
            ]
        )
    )
    events = []

    def record(*args):
        events.append(args)
        return str(len(events))

    result = await ForecastExperiment(
        search, reader, generate, judge, LinearParameters.defaults(), record
    ).run(initial, 1)
    assert result.brief == initial.brief
    assert len(result.knowledge_graph.facts) == int(accepted)
    assert len(result.knowledge_graph.evidence) == int(accepted)
    assert initial.knowledge_graph.facts == []
    assert reader.read.call_args.args[0] == [
        source.url
    ]  # URL duplicate removed before reading
    assert result.reasoning_graph.forecasts[0].answer == assessment["answer"]
    assert "NOT THE ARTICLE BODY" not in generate.generate.call_args_list[1].args[0]
    review_input = next(e[2]["data"] for e in events if e[0] == "review")
    assert review_input["required_fact_ids"] == ["fact-1"]
    assert [f["id"] for f in review_input["fact_candidates"]] == ["fact-1"]
    assert [e["id"] for e in review_input["entity_context"]] == ["entity-1", "entity-2"]
    assert "candidates" not in review_input
    assert "Return no decisions for other IDs." in judge.generate.call_args.args[0]


@pytest.mark.asyncio
async def test_no_results_still_allows_abstention_and_no_body_model_calls():
    generate = model(
        iter(
            [
                dict(query="event city", reason="monitor"),
                dict(
                    changed=True,
                    reason="No evidence",
                    answer=None,
                    fact_ids=[],
                    inquiry_ids=[],
                    limitation_evidence_ids=[],
                    assumptions=[],
                    inquiries=[],
                ),
            ]
        )
    )
    judge = model(iter([]))
    search = SimpleNamespace(
        search_and_analyze=AsyncMock(
            return_value=SimpleNamespace(
                success=True, search_results=[], metadata={}, error=None
            )
        )
    )
    reader = SimpleNamespace(read=AsyncMock(return_value={}))
    result = await ForecastExperiment(
        search, reader, generate, judge, LinearParameters.defaults(), lambda *args: "e"
    ).run(card().initial_state(), 1)
    assert result.reasoning_graph.forecasts[0].answer is None
    assert result.knowledge_graph.facts == []
    judge.generate.assert_not_called()


@pytest.mark.asyncio
async def test_long_article_extracts_all_chunks_then_reviews_once_with_shared_contexts():
    initial = card().initial_state()
    moment = now().isoformat()
    quote1 = "The organizer announced the event."
    quote2 = "Police announced a road closure."
    text = "x" * 920 + quote1 + quote2
    text += "z" * (1900 - len(text))
    source = SimpleNamespace(
        title="Article",
        url="https://example.org/long",
        snippet="",
        published_date=moment,
    )
    search = SimpleNamespace(
        search_and_analyze=AsyncMock(
            return_value=SimpleNamespace(
                success=True, search_results=[source], metadata={}, error=None
            )
        )
    )
    reader = SimpleNamespace(read=AsyncMock(return_value={source.url: text}))

    def extraction(prefix):
        return dict(
            useful=True,
            reason="Relevant",
            entities=[dict(id=prefix + "e", name="Organizer", type="Actor")],
            facts=[
                dict(
                    id=prefix + str(i),
                    statement=q,
                    entity_ids=[prefix + "e"],
                    valid_at=moment,
                    quote=q,
                    relevance="Target event",
                )
                for i, q in enumerate([quote1, quote2])
            ],
        )

    generate = model(
        iter(
            [
                dict(query="event", reason="monitor"),
                extraction("a"),
                extraction("b"),
                dict(
                    changed=True,
                    answer=None,
                    reason="Not enough evidence",
                    fact_ids=[],
                    inquiry_ids=[],
                    limitation_evidence_ids=[],
                    assumptions=[],
                    inquiries=[],
                ),
            ]
        )
    )
    judge = model(
        iter(
            [
                dict(
                    keep_source=True,
                    reason="Relevant",
                    decisions=[
                        dict(id=f"fact-{i}", decision="accept", reason="Supported")
                        for i in [1, 2]
                    ],
                )
            ]
        )
    )
    events = []

    def record(*args):
        events.append(args)
        return str(len(events))

    parameters = LinearParameters.model_validate(
        dict(
            LinearParameters.defaults().model_dump(),
            source_chunk_chars=1000,
            source_chunk_overlap=100,
        )
    )
    output = await ForecastExperiment(
        search, reader, generate, judge, parameters, record
    ).run(initial, 1)
    assert judge.generate.call_count == 1
    assert [e[0] for e in events if e[1] == "running"] == [
        "plan",
        "search",
        "read",
        "extract",
        "extract",
        "review",
        "assess",
    ]
    payload = next(e[2]["data"] for e in events if e[0] == "review")
    assert payload["required_fact_ids"] == ["fact-1", "fact-2"]
    assert len(payload["contexts"]) == 2  # not duplicated for each of two candidates
    assert [c["content"] for c in payload["contexts"]] == [text[:1000], text[900:]]
    assert payload["contexts"][-1]["end"] == len(text)
    assert all(
        f["context_ids"] == ["chunk-1", "chunk-2"] for f in payload["fact_candidates"]
    )
    assert len(payload["origins"]) == 4
    assert len(output.knowledge_graph.facts) == 2
    assert output.knowledge_graph.evidence[0].content == text


@pytest.mark.asyncio
async def test_search_failure_stops_before_reader_and_forecast():
    generate = model(iter([dict(query="event city", reason="monitor")]))
    search = SimpleNamespace(
        search_and_analyze=AsyncMock(
            return_value=SimpleNamespace(
                success=False, search_results=[], metadata={}, error="offline failure"
            )
        )
    )
    reader = SimpleNamespace(read=AsyncMock())
    with pytest.raises(ValueError, match="offline failure"):
        await ForecastExperiment(
            search,
            reader,
            generate,
            None,
            LinearParameters.defaults(),
            lambda *args: "e",
        ).run(card().initial_state(), 1)
    reader.read.assert_not_called()
    assert generate.generate.call_count == 1


@pytest.mark.asyncio
async def test_failed_article_read_stops_before_extraction_and_is_visible():
    generate = model(iter([dict(query="event", reason="monitor")]))
    source = SimpleNamespace(
        title="Article",
        url="https://example.org/article",
        snippet="",
        published_date=None,
    )
    search = SimpleNamespace(
        search_and_analyze=AsyncMock(
            return_value=SimpleNamespace(
                success=True, search_results=[source], metadata={}, error=None
            )
        )
    )
    reader = SimpleNamespace(
        read=AsyncMock(return_value={source.url: ""}),
        documents=[dict(url=source.url, status="failed", error="HTTPStatusError")],
    )
    events = []

    def record(*args):
        events.append(args)
        return str(len(events))

    with pytest.raises(ValueError, match="None of the selected article bodies could be read"):
        await ForecastExperiment(
            search, reader, generate, None, LinearParameters.defaults(), record
        ).run(card().initial_state(), 1)
    assert events[-1][0:2] == ("read", "failed")
    assert events[-1][3]["documents"][0]["status"] == "failed"
    assert generate.generate.call_count == 1


def test_read_endpoints_and_invalid_form_cannot_trigger_business_calls(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(server, "ROOT", tmp_path)
    search = AsyncMock()
    monkeypatch.setattr(server, "get_search_service", search)
    with TestClient(server.app) as client:
        assert client.get("/api/forecast-lab/status").status_code == 200
        assert client.get("/api/forecast-lab/runs").json() == []
        assert client.get("/api/forecast-lab/runs/not-a-uuid").status_code == 404
        assert (
            client.post(
                "/api/forecast-lab/runs", json={"question": "Unclear question"}
            ).status_code
            == 422
        )
    search.assert_not_called()


def test_restart_marks_interrupted_record_failed_without_resuming(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(server, "ROOT", tmp_path)
    from uuid import uuid4

    identifier = str(uuid4())
    server.save(
        dict(
            id=identifier,
            status="running",
            events=[],
            state=card().initial_state().model_dump(mode="json"),
        )
    )
    with TestClient(server.app) as client:
        response = client.get("/api/forecast-lab/runs/" + identifier)
        assert response.status_code == 200
        assert response.json()["status"] == "failed"
    assert not server.TASKS


def test_rebuild_endpoint_uses_exact_saved_bodies_without_converting_old_kg(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.setattr(server, "dispatch", lambda run: run)
    identifier = "f73c2f77-3131-4949-8c42-f4724eca39f0"
    original_card = card().model_dump(mode="json")
    moment = now().isoformat()
    selected = [dict(title="Same article", url="https://example.org", published_date=None)]
    bodies = {"https://example.org": "Exact parsed body including punctuation."}
    source = dict(id=identifier, status="succeeded", round=3, card=original_card,
        state={"as_of": moment, "knowledge_graph": {"historical_raw_data": True}},
        events=[dict(stage="select", round=3, status="succeeded", output=dict(selected=selected)),
                dict(stage="read", round=3, status="succeeded", output=dict(bodies=bodies))])
    server.save(source)
    before = (tmp_path / f"{identifier}.json").read_bytes()
    with TestClient(server.app) as client:
        result = client.post(f"/api/forecast-lab/runs/{identifier}/rebuild-knowledge").json()
    assert result["card"] == original_card
    assert result["state"]["knowledge_graph"] == dict(entities=[], evidence=[], facts=[])
    assert result["materials"] == dict(selected=selected, bodies=bodies, material_as_of=moment)
    assert (tmp_path / f"{identifier}.json").read_bytes() == before
