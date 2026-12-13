"""Question-led domain contract. No database, provider or legacy input adapters."""

from typing import Literal
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Target(Contract):
    id: str = Field(min_length=1)
    question: str = Field(min_length=1)
    window_start: AwareDatetime
    window_end: AwareDatetime
    answers: list[str] = Field(min_length=2)
    resolution_criteria: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_target(self):
        self.answers = [answer.strip() for answer in self.answers]
        if self.window_start >= self.window_end:
            raise ValueError("Target window must increase")
        if any(not a for a in self.answers) or len(set(self.answers)) != len(
            self.answers
        ):
            raise ValueError("Target answers must be nonempty and unique")
        return self


class Brief(Contract):
    target: Target
    scope_include: str = Field(min_length=1)
    scope_exclude: str = ""


class Entity(Contract):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    type: Literal["Actor", "Place", "Other"]


class Evidence(Contract):
    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    content: str = Field(min_length=1)
    published_at: AwareDatetime | None = None
    retrieved_at: AwareDatetime
    url: str | None = None
    note: str = ""

    @model_validator(mode="after")
    def validate_time(self):
        if self.published_at and self.published_at > self.retrieved_at:
            raise ValueError("Evidence cannot be retrieved before publication")
        return self


class Quote(Contract):
    evidence_id: str = Field(min_length=1)
    text: str = Field(min_length=1)


class Fact(Contract):
    id: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    entity_ids: list[str] = Field(min_length=1)
    kind: Literal["Fact", "Capability", "Constraint"] = "Fact"
    actor_ids: list[str] = Field(default_factory=list)
    valid_at: AwareDatetime | None
    quotes: list[Quote] = Field(min_length=1)
    target_id: str = Field(min_length=1)
    relevance: str = Field(min_length=1)


class Inquiry(Contract):
    id: str = Field(min_length=1)
    target_id: str = Field(min_length=1)
    question: str = Field(min_length=1)
    purpose: str = Field(min_length=1)
    created_at: AwareDatetime
    about_at: AwareDatetime
    status: Literal["open", "answered", "retired"] = "open"
    answer_fact_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_answer(self):
        if self.status == "answered" and not self.answer_fact_ids:
            raise ValueError("An answered inquiry needs facts")
        if self.status == "open" and self.answer_fact_ids:
            raise ValueError("An open inquiry cannot already carry an answer")
        return self


class Forecast(Contract):
    id: str = Field(min_length=1)
    target_id: str = Field(min_length=1)
    assessed_at: AwareDatetime
    answer: str | None
    reason: str = Field(min_length=1)
    fact_ids: list[str] = Field(default_factory=list)
    inquiry_ids: list[str] = Field(default_factory=list)
    limitation_evidence_ids: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    revises_id: str | None = None

    @model_validator(mode="after")
    def validate_basis(self):
        if self.answer is not None and not self.fact_ids:
            raise ValueError("A directional forecast needs a fact basis")
        return self


class Resolution(Contract):
    target_id: str = Field(min_length=1)
    resolved_at: AwareDatetime
    answer: str = Field(min_length=1)
    fact_ids: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1)
    coverage: str = Field(min_length=1)


class KnowledgeGraph(Contract):
    entities: list[Entity] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)


class ReasoningGraph(Contract):
    inquiries: list[Inquiry] = Field(default_factory=list)
    forecasts: list[Forecast] = Field(default_factory=list)
    resolution: Resolution | None = None


class ResearchState(Contract):
    as_of: AwareDatetime
    brief: Brief
    knowledge_graph: KnowledgeGraph = Field(default_factory=KnowledgeGraph)
    reasoning_graph: ReasoningGraph = Field(default_factory=ReasoningGraph)

    @model_validator(mode="after")
    def validate_graphs(self):
        kg, graph, target = (
            self.knowledge_graph,
            self.reasoning_graph,
            self.brief.target,
        )
        collections = [
            kg.entities,
            kg.evidence,
            kg.facts,
            graph.inquiries,
            graph.forecasts,
        ]
        identifiers = [target.id] + [item.id for items in collections for item in items]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Object IDs must be unique")
        entities = {n.id: n for n in kg.entities}
        evidence = {n.id: n for n in kg.evidence}
        facts = {n.id: n for n in kg.facts}
        inquiries = {n.id: n for n in graph.inquiries}
        for source in kg.evidence:
            if source.retrieved_at > self.as_of:
                raise ValueError("Evidence is not available at this snapshot time")
        for fact in kg.facts:
            if fact.target_id != target.id or not set(fact.entity_ids) <= entities.keys():
                raise ValueError("Fact target or entity reference is unknown")
            if fact.valid_at is not None and fact.valid_at > self.as_of:
                raise ValueError("A future event cannot be stored as a current fact")
            if (not set(fact.actor_ids) <= set(fact.entity_ids)
                    or any(entities[i].type != "Actor" for i in fact.actor_ids)):
                raise ValueError("Knowledge actor references must name involved Actors")
            if fact.kind == "Capability" and not fact.actor_ids:
                raise ValueError("Capabilities need an explicit Actor")
            for quote in fact.quotes:
                source = evidence.get(quote.evidence_id)
                if source is None or quote.text not in source.content:
                    raise ValueError("Fact quotation is absent from its evidence")
        for inquiry in graph.inquiries:
            if (
                inquiry.target_id != target.id
                or not set(inquiry.answer_fact_ids) <= facts.keys()
            ):
                raise ValueError("Inquiry target or answer reference is unknown")
            if inquiry.about_at > self.as_of:
                raise ValueError(
                    "Information inquiries ask about existing information, not future outcomes"
                )
            if inquiry.created_at > self.as_of or inquiry.about_at > inquiry.created_at:
                raise ValueError("Inquiry creation must follow the state it asks about")
            if any(
                facts[i].valid_at is None or facts[i].valid_at > inquiry.about_at
                for i in inquiry.answer_fact_ids
            ):
                raise ValueError(
                    "A later change cannot answer a question about an earlier state"
                )
        previous = None
        for forecast in graph.forecasts:
            if forecast.target_id != target.id or (
                forecast.answer is not None and forecast.answer not in target.answers
            ):
                raise ValueError("Forecast target or answer is invalid")
            if (
                forecast.assessed_at > self.as_of
                or forecast.assessed_at >= target.window_end
            ):
                raise ValueError(
                    "Forecast cannot be issued after the target window or snapshot"
                )
            if (
                not set(forecast.fact_ids) <= facts.keys()
                or not set(forecast.inquiry_ids) <= inquiries.keys()
            ):
                raise ValueError("Forecast references unknown facts or inquiries")
            if any(
                inquiries[i].created_at > forecast.assessed_at
                for i in forecast.inquiry_ids
            ):
                raise ValueError("Forecast references an inquiry not yet created")
            if not set(forecast.limitation_evidence_ids) <= evidence.keys():
                raise ValueError("Forecast limitation references unknown evidence")
            if any(
                evidence[i].retrieved_at > forecast.assessed_at
                for i in forecast.limitation_evidence_ids
            ):
                raise ValueError("Forecast limitation uses unavailable evidence")
            for identifier in forecast.fact_ids:
                if (facts[identifier].valid_at is not None and facts[identifier].valid_at > forecast.assessed_at) or any(
                    evidence[q.evidence_id].retrieved_at > forecast.assessed_at
                    for q in facts[identifier].quotes
                ):
                    raise ValueError(
                        "Forecast uses information unavailable when it was issued"
                    )
            if forecast.revises_id != (previous.id if previous else None):
                raise ValueError(
                    "Forecast revisions must preserve a single ordered history"
                )
            if previous and forecast.assessed_at <= previous.assessed_at:
                raise ValueError(
                    "Forecast revisions must advance their assessment time"
                )
            previous = forecast
        resolution = graph.resolution
        if resolution:
            if (
                resolution.target_id != target.id
                or resolution.answer not in target.answers
            ):
                raise ValueError("Resolution target or answer is invalid")
            if (
                resolution.resolved_at > self.as_of
                or not set(resolution.fact_ids) <= facts.keys()
            ):
                raise ValueError("Resolution time or fact reference is invalid")
            if any(
                (f.valid_at is not None and f.valid_at > resolution.resolved_at)
                or any(
                    evidence[q.evidence_id].retrieved_at > resolution.resolved_at
                    for q in f.quotes
                )
                for f in (facts[i] for i in resolution.fact_ids)
            ):
                raise ValueError("Resolution uses unavailable evidence")
            if previous and previous.assessed_at > resolution.resolved_at:
                raise ValueError("Cannot issue forecasts after a resolved outcome")
        return self
