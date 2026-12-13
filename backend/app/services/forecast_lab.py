"""User-triggered experiment. Reuses clients, never touches project storage."""

import json
from datetime import date, datetime, time, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Literal
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, Field, model_validator

from app.models.linear_forecast import Contract, Entity, ResearchState
from app.prompts import forecast_lab as prompts
from app.prompts.templates import PROMPT_VERSION
from app.services.linear_forecast_state import ResearchUpdate, apply_update
from app.services.linear_initialization_pipeline import split_source
from app.services.linear_input_sources import source_key


def now():
    return datetime.now(timezone.utc)


class TaskCard(Contract):
    question: str = Field(min_length=1, max_length=2000)
    start_date: date
    end_date: date
    scope_include: str = Field(min_length=1, max_length=2000)
    scope_exclude: str = Field(default="", max_length=2000)
    resolution_criteria: str = Field(min_length=1, max_length=3000)
    answers: list[str] = Field(
        default_factory=lambda: ["发生", "未发生"], min_length=2, max_length=10
    )

    @model_validator(mode="after")
    def validate_dates(self):
        if self.end_date < self.start_date:
            raise ValueError("The end date must be on or after the start date.")
        initial = self.initial_state()  # also validates the answer space
        if initial.brief.target.window_end <= now():
            raise ValueError("Choose a forecast window that has not ended.")
        return self

    def initial_state(self):
        tz = ZoneInfo("Europe/Paris")
        return ResearchState(
            as_of=now(),
            brief=dict(
                target=dict(
                    id="target",
                    question=self.question,
                    window_start=datetime.combine(self.start_date, time.min, tz),
                    window_end=datetime.combine(
                        self.end_date + timedelta(days=1), time.min, tz
                    ),
                    answers=self.answers,
                    resolution_criteria=self.resolution_criteria,
                ),
                scope_include=self.scope_include,
                scope_exclude=self.scope_exclude,
            ),
        )


class SearchPlan(Contract):
    query: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class CandidateFact(Contract):
    id: str
    statement: str = Field(min_length=1)
    entity_ids: list[str] = Field(min_length=1)
    kind: Literal["Fact", "Capability", "Constraint"] = "Fact"
    actor_ids: list[str] = Field(default_factory=list)
    valid_at: AwareDatetime | None
    quote: str = Field(min_length=1)
    relevance: str = Field(min_length=1)


class Extraction(Contract):
    useful: bool
    reason: str
    entities: list[Entity]
    facts: list[CandidateFact]


def collect_document(text, extractions):
    """Remap local IDs and collapse exact duplicates; never synthesize a claim."""
    entities, facts, origins = [], [], []
    names, duplicates = {}, {}
    for part, extraction in extractions:
        context_id = f"chunk-{part['index']}"
        local_entities = {}
        for entity in extraction.entities:
            key = (entity.type, entity.name.casefold())
            if key not in names:
                names[key] = f"entity-{len(entities)+1}"
                entities.append(dict(id=names[key], name=entity.name, type=entity.type))
            local_entities[entity.id] = names[key]
        for fact in extraction.facts:
            value = fact.model_dump(mode="json")
            value["entity_ids"] = [local_entities[i] for i in fact.entity_ids]
            value["actor_ids"] = [local_entities[i] for i in fact.actor_ids]
            key = (
                fact.statement,
                fact.valid_at.isoformat() if fact.valid_at else None,
                fact.kind,
                tuple(sorted(value["actor_ids"])),
                tuple(sorted(value["entity_ids"])),
                fact.quote,
            )
            if key not in duplicates:
                value.update(id=f"fact-{len(facts)+1}", context_ids=[])
                duplicates[key] = value
                facts.append(value)
            merged = duplicates[key]
            if context_id not in merged["context_ids"]:
                merged["context_ids"].append(context_id)
            origins.append(
                dict(
                    context_id=context_id,
                    extracted_id=fact.id,
                    candidate_id=merged["id"],
                )
            )
    # Each original extraction segment appears once even if many candidates cite it.
    used = {c for f in facts for c in f["context_ids"]}
    used.update(f"chunk-{p['index']}" for p, e in extractions if e.useful)
    if not facts:
        used = {f"chunk-{p['index']}" for p, _ in extractions}
    contexts = [
        dict(
            id=f"chunk-{part['index']}",
            **part,
            content=text[part["start"] : part["end"]],
        )
        for part, _ in extractions
        if f"chunk-{part['index']}" in used
    ]
    return dict(
        fact_candidates=facts,
        entity_context=entities,
        contexts=contexts,
        required_fact_ids=[f["id"] for f in facts],
        origins=origins,
    )


class Decision(Contract):
    id: str
    decision: Literal["accept", "reject"]
    reason: str


class Review(Contract):
    keep_source: bool
    reason: str
    decisions: list[Decision]


class QuestionUpdate(Contract):
    id: str
    question: str
    purpose: str
    about_at: AwareDatetime
    status: Literal["open", "answered", "retired"]
    answer_fact_ids: list[str]


class Assessment(Contract):
    changed: bool
    reason: str
    answer: str | None
    fact_ids: list[str]
    inquiry_ids: list[str]
    limitation_evidence_ids: list[str]
    assumptions: list[str]
    inquiries: list[QuestionUpdate]


def publication_time(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
        except (ValueError, TypeError):
            return None
    return parsed if parsed.tzinfo else None


class ForecastExperiment:
    def __init__(self, search, reader, generate, judge, parameters, record):
        self.search, self.reader = search, reader
        self.generate, self.judge = generate, judge
        self.parameters, self.record = parameters, record

    async def call(self, stage, instruction, payload, schema, judge=False):
        prompt = (
            prompts.CONTEXT
            + instruction
            + "\n output schema: \n."
            + json.dumps(schema.model_json_schema(), ensure_ascii=False)
            + "\n Input: \n."
            + json.dumps(payload, ensure_ascii=False, default=str)
        )
        model = self.judge if judge else self.generate
        p = self.parameters
        recorded_input = dict(
            data=payload,
            prompt=prompt,
            prompt_version=PROMPT_VERSION,
            parameters=dict(
                temperature=(
                    p.source_judge_temperature if judge else p.extraction_temperature
                ),
                max_tokens=p.pipeline_max_tokens,
                timeout=p.pipeline_timeout,
            ),
        )
        event = self.record(stage, "running", recorded_input, None)
        response = await model.generate(
            prompt,
            expect_json=True,
            temperature=(
                p.source_judge_temperature if judge else p.extraction_temperature
            ),
            max_tokens=p.pipeline_max_tokens,
            timeout=p.pipeline_timeout,
        )
        parsed = None
        validation_error = None
        if response.success:
            try:
                parsed = schema.model_validate(response.parsed_json)
            except ValueError as exc:
                validation_error = str(exc)
        self.record(
            stage,
            "succeeded" if response.success and not validation_error else "failed",
            recorded_input,
            dict(
                content=response.content,
                parsed_json=response.parsed_json,
                model=response.model,
                provider=response.provider,
                input_tokens=response.input_tokens,
                output_tokens=response.output_tokens,
                reported_cost_usd=response.reported_cost_usd,
                latency_ms=response.latency_ms,
                error=response.error,
                validation_error=validation_error,
            ),
            event,
        )
        if not response.success:
            raise ValueError(response.error or "The model call failed.")
        if validation_error:
            raise ValueError(validation_error)
        return parsed

    async def run(self, state, round_number, materials=None):
        if state.brief.target.window_end <= now():
            raise ValueError("The forecast window has ended. Forecast Lab does not verify outcomes in this workflow.")
        basis = dict(
            brief=state.brief.model_dump(mode="json"),
            inquiries=[
                q.model_dump(mode="json") for q in state.reasoning_graph.inquiries
            ],
            checked_at=materials["material_as_of"] if materials else now().isoformat(),
        )
        if materials is not None:
            selected = [SimpleNamespace(**item) for item in materials["selected"]]
            bodies = materials["bodies"]
            self.record("materials", "succeeded", materials,
                        dict(note="Reuses the same parsing text and source date; no re-searching, downloading, or parsing of web pages."))
        else:
            plan = await self.call("plan", prompts.PLAN, basis, SearchPlan)
            event = self.record("search", "running", plan.model_dump(), None)
            response = await self.search.search_and_analyze(
                query=plan.query,
                max_results=self.parameters.search_results,
                language="zh",
                focus_recent_days=7,
            )
            self.record(
                "search",
                "succeeded" if response.success else "failed",
                plan.model_dump(),
                dict(
                    results=[vars(r) for r in response.search_results],
                    metadata=response.metadata,
                    error=response.error,
                ),
                event,
            )
            if not response.success:
                raise ValueError(response.error or "Search failed.")
            seen = {source_key(s.url) for s in state.knowledge_graph.evidence if s.url}
            selected, excluded = [], []
            for r in response.search_results:
                key = source_key(r.url)
                published = publication_time(r.published_date)
                reason = (
                    "Repeated URL (including saved source)"
                    if key in seen
                    else (
                        "Published date is later than the current time."
                        if published and published > now()
                        else (
                            "Has reached the limit on the number of articles in this post."
                            if len(selected) >= self.parameters.selected_sources
                            else ""
                        )
                    )
                )
                if reason:
                    excluded.append(dict(url=r.url, reason=reason))
                else:
                    seen.add(key)
                    selected.append(r)
            self.record(
                "select",
                "succeeded",
                dict(max_sources=self.parameters.selected_sources),
                dict(selected=[vars(r) for r in selected], excluded=excluded),
            )
            event = self.record(
                "read", "running", dict(urls=[r.url for r in selected]), None
            )
            bodies = await self.reader.read([r.url for r in selected])
            read_failed = bool(selected) and not any(bodies.values())
            self.record(
                "read",
                "failed" if read_failed else "succeeded",
                dict(urls=[r.url for r in selected]),
                dict(bodies=bodies, documents=getattr(self.reader, "documents", [])),
                event,
            )
            if read_failed:
                raise ValueError("None of the selected article bodies could be read. Search snippets cannot replace article text.")
        entities, evidence, facts = [], [], []
        known_names = {(e.type, e.name.casefold()): e.id for e in state.knowledge_graph.entities}
        for index, r in enumerate(selected, 1):
            text = bodies.get(r.url, "")
            if not text:
                self.record(
                    "source", "skipped", dict(url=r.url), dict(reason="No main text obtained")
                )
                continue
            identifier = f"R{round_number}E{index}"
            acquired = datetime.fromisoformat(materials["material_as_of"]) if materials else now()
            extractions = []
            parts = split_source(
                text,
                self.parameters.source_chunk_chars,
                self.parameters.source_chunk_overlap,
            )
            for part in parts:
                segment = text[part["start"] : part["end"]]
                payload = dict(
                    **basis,
                    source=dict(
                        id=identifier,
                        title=r.title,
                        url=r.url,
                        published_at=publication_time(r.published_date),
                        content=segment,
                        chunk=part,
                    ),
                )
                extract = await self.call(
                    "extract", prompts.EXTRACT, payload, Extraction
                )
                entity_map = {e.id: e for e in extract.entities}
                if len(entity_map) != len(extract.entities) or len(
                    {f.id for f in extract.facts}
                ) != len(extract.facts):
                    raise ValueError("The model returned duplicate candidate IDs.")
                for f in extract.facts:
                    if (
                        f.quote not in segment
                        or not set(f.entity_ids) <= entity_map.keys()
                        or not set(f.actor_ids) <= set(f.entity_ids)
                        or any(entity_map[i].type != "Actor" for i in f.actor_ids)
                        or (f.kind == "Capability" and not f.actor_ids)
                    ):
                        raise ValueError("A candidate quote, entity reference, or effective date is invalid.")
                extractions.append((part, extract))
            document = collect_document(text, extractions)
            source = dict(
                id=identifier,
                title=r.title,
                url=r.url,
                published_at=publication_time(r.published_date),
                source_chars=len(text),
            )
            self.record(
                "collect",
                "succeeded",
                dict(source=source, extraction_chunks=[p for p, _ in extractions]),
                document,
            )
            review = await self.call(
                "review",
                prompts.REVIEW,
                dict(**basis, source=source, **document),
                Review,
                judge=True,
            )
            if len(review.decisions) != len(document["fact_candidates"]) or {
                d.id for d in review.decisions
            } != set(document["required_fact_ids"]):
                raise ValueError("The review did not cover every candidate.")
            accepted = {d.id for d in review.decisions if d.decision == "accept"}
            if accepted and not review.keep_source:
                raise ValueError("The review accepted a fact and rejected its source.")
            # Keep the model's original candidates and decisions, but veto only
            # the offending item. One future date must not discard a whole article.
            rejected = [dict(id=f["id"], reason="The establishment time is later than the material deadline, so it will not be entered into KG.")
                        for f in document["fact_candidates"]
                        if f["valid_at"] is not None
                        and datetime.fromisoformat(f["valid_at"]) > acquired]
            accepted -= {item["id"] for item in rejected}
            self.record("candidate_check", "succeeded",
                        dict(material_as_of=acquired.isoformat(), decisions=review.model_dump(mode="json")),
                        dict(accepted_ids=sorted(accepted), rejected=rejected,
                             note="Program check, does not call LLM; does not modify the candidate or model review conclusions."))
            entity_map = {e["id"]: e for e in document["entity_context"]}
            for f in document["fact_candidates"]:
                if f["id"] not in accepted:
                    continue
                mapped = []
                for eid in f["entity_ids"]:
                    entity = entity_map[eid]
                    name = (entity["type"], entity["name"].casefold())
                    if name not in known_names:
                        new_id = f"R{round_number}N{len(entities)+1}"
                        known_names[name] = new_id
                        entities.append(dict(id=new_id, name=entity["name"], type=entity["type"]))
                    mapped.append(known_names[name])
                facts.append(
                    dict(
                        id=f"R{round_number}F{len(facts)+1}",
                        statement=f["statement"],
                        entity_ids=mapped,
                        kind=f["kind"],
                        actor_ids=[known_names[(entity_map[i]["type"], entity_map[i]["name"].casefold())] for i in f["actor_ids"]],
                        valid_at=f["valid_at"],
                        quotes=[dict(evidence_id=identifier, text=f["quote"])],
                        target_id=state.brief.target.id,
                        relevance=f["relevance"],
                    )
                )
            if review.keep_source:
                evidence.append(
                    dict(
                        id=identifier,
                        title=r.title,
                        url=r.url,
                        content=text,
                        published_at=publication_time(r.published_date),
                        retrieved_at=acquired,
                        note="Review explanation (not as a fact):" + review.reason,
                    )
                )
        checked = now()
        knowledge_update = ResearchUpdate(
            checked_at=checked,
            reason="Organize knowledge after reviewing from the source",
            entities=entities,
            evidence=evidence,
            facts=facts,
        )
        working = apply_update(state, knowledge_update)
        self.record(
            "knowledge",
            "succeeded",
            knowledge_update.model_dump(mode="json"),
            working.model_dump(mode="json"),
        )
        # Prediction context uses cited excerpts, not another copy of every article.
        context = working.model_dump(mode="json")
        for s in context["knowledge_graph"]["evidence"]:
            s["content"] = (
                "\n".join(
                    q.text
                    for f in working.knowledge_graph.facts
                    for q in f.quotes
                    if q.evidence_id == s["id"]
                )
                or s["note"]
            )
        result = await self.call("assess", prompts.ASSESS, context, Assessment)
        assessed = now()
        existing = {q.id: q for q in state.reasoning_graph.inquiries}
        inquiries, question_ids = [], {}
        for q in result.inquiries:
            if q.id in question_ids:
                raise ValueError("Duplicate inquiry ID.")
            old = existing.get(q.id)
            new_id = old.id if old else f"R{round_number}I{len(inquiries)+1}"
            question_ids[q.id] = new_id
            inquiries.append(
                dict(
                    q.model_dump(),
                    id=new_id,
                    target_id=state.brief.target.id,
                    created_at=old.created_at if old else assessed,
                )
            )
        previous = (
            state.reasoning_graph.forecasts[-1]
            if state.reasoning_graph.forecasts
            else None
        )
        forecast = []
        if result.changed or not previous:
            forecast.append(
                dict(
                    id=f"R{round_number}P",
                    target_id=state.brief.target.id,
                    assessed_at=assessed,
                    answer=result.answer,
                    reason=result.reason,
                    fact_ids=result.fact_ids,
                    inquiry_ids=[question_ids.get(i, i) for i in result.inquiry_ids],
                    limitation_evidence_ids=result.limitation_evidence_ids,
                    assumptions=result.assumptions,
                    revises_id=previous.id if previous else None,
                )
            )
        elif result.answer != previous.answer:
            raise ValueError("The model marked the forecast unchanged but returned a different answer.")
        # Validate/publish the complete round together. Intermediate working state is trace only.
        update = ResearchUpdate(
            checked_at=assessed,
            reason=result.reason,
            entities=entities,
            evidence=evidence,
            facts=facts,
            inquiries=inquiries,
            forecasts=forecast,
        )
        output = apply_update(state, update)
        self.record(
            "publish",
            "succeeded",
            update.model_dump(mode="json"),
            output.model_dump(mode="json"),
        )
        return output
