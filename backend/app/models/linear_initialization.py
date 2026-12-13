"""Linear initialization: task, knowledge with sources, and unresolved questions."""
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from typing import Annotated, Literal, Optional, Union
from pydantic import BaseModel, ConfigDict, Field, model_validator, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Scope(StrictModel):
    include: str = Field(min_length=1)
    exclude: str



class Brief(StrictModel):
    question: str = Field(min_length=1)
    scope: Scope
    as_of: date
    horizon: str = Field(min_length=1)
    step_scale: str = Field(min_length=1)


class Evidence(StrictModel):
    id: str = Field(min_length=1)
    type: Literal["Evidence"] = "Evidence"
    label: str = Field(min_length=1)
    kind: Literal["user", "search"]
    content: str
    url: Optional[str] = None
    published_date: Optional[str] = None
    retrieved_at: Optional[datetime] = None
    review: Optional[dict] = None


class EvidenceQuote(StrictModel):
    source_id: str = Field(min_length=1)
    text: str = Field(min_length=1)


class Entity(StrictModel):
    id: str = Field(min_length=1)
    type: Literal["Actor", "Capability", "Constraint", "Fact"]
    label: str = Field(min_length=1)
    description: str = ""
    evidence_ids: list[str] = Field(min_length=1)
    valid_date: Optional[date] = None
    quotes: list[EvidenceQuote] = Field(default_factory=list)


Node = Annotated[Union[Entity, Evidence], Field(discriminator="type")]


class Relation(StrictModel):
    source: str = Field(min_length=1)
    type: Literal["has_capability", "constrained_by", "about"]
    target: str = Field(min_length=1)
    evidence_ids: list[str] = Field(min_length=1)


class KnowledgeGraph(StrictModel):
    nodes: list[Node] = Field(default_factory=list)
    edges: list[Relation] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_references(self):
        nodes = {n.id: n for n in self.nodes}
        if len(nodes) != len(self.nodes):
            raise ValueError("Duplicate KG node ID")
        evidence = {n.id for n in self.nodes if isinstance(n, Evidence)}
        for item in [*[n for n in self.nodes if isinstance(n, Entity)], *self.edges]:
            if not set(item.evidence_ids).issubset(evidence):
                raise ValueError("Unknown evidence node reference")
        for node in self.nodes:
            if isinstance(node, Entity):
                for quote in node.quotes:
                    if quote.source_id not in node.evidence_ids or quote.source_id not in evidence:
                        raise ValueError("Quote must reference supporting evidence")
                    if ''.join(quote.text.split()) not in ''.join(nodes[quote.source_id].content.split()):
                        raise ValueError("Quote is not present in source")
        endpoints = {"has_capability": ("Actor", "Capability"),
                     "constrained_by": ("Actor", "Constraint"), "about": ("Fact", "Actor")}
        seen = set()
        for edge in self.edges:
            pair = (edge.source, edge.type, edge.target)
            if pair in seen:
                raise ValueError("Duplicate KG edge")
            seen.add(pair)
            source, target = nodes.get(edge.source), nodes.get(edge.target)
            if not source or not target or (source.type, target.type) != endpoints[edge.type]:
                raise ValueError("Invalid KG edge endpoints")
        return self


class Uncertainty(StrictModel):
    id: str = Field(min_length=1)
    question: str = Field(min_length=1)
    status: Literal["open", "resolved"] = "open"
    resolution: Optional[dict] = None


def normalize_uncertainties(items):
    """Assign IDs to text questions once; preserve IDs and resolutions on objects."""
    result = []
    for i, item in enumerate(items):
        value = dict(id=f'g{i+1}', question=item) if isinstance(item, str) else item
        result.append(Uncertainty.model_validate(value).model_dump(mode='json', exclude_none=True))
    if len({item['id'] for item in result}) != len(result):
        raise ValueError('Duplicate uncertainty ID')
    return result


def normalize_uncertainty_fields(value):
    """Read persisted JSON without mutating its source; emit canonical field names."""
    result = dict(value)
    if 'uncertainties' in result:
        result['uncertainties'] = normalize_uncertainties(result['uncertainties'])
    if isinstance(result.get('reasoning_basis'), dict):
        result['reasoning_basis'] = normalize_uncertainty_fields(result['reasoning_basis'])
    return result


class Initialization(StrictModel):
    brief: Brief
    knowledge_graph: KnowledgeGraph
    uncertainties: list[Uncertainty]

    @field_validator("uncertainties", mode="before")
    @classmethod
    def read_uncertainties(cls, value):
        return normalize_uncertainties(value)

    @model_validator(mode="after")
    def check_dates(self):
        for node in self.knowledge_graph.nodes:
            if isinstance(node, Entity) and node.valid_date and node.valid_date > self.brief.as_of:
                raise ValueError("Fact date exceeds initialization starting date")
            if isinstance(node, Evidence) and node.kind == "search":
                if not node.published_date:
                    raise ValueError("Search evidence needs a publication date")
                try:
                    published = datetime.fromisoformat(node.published_date.replace("Z", "+00:00")).date()
                except ValueError:
                    try: published = parsedate_to_datetime(node.published_date).date()
                    except (TypeError, ValueError, AttributeError):
                        raise ValueError("Search evidence publication date is invalid")
                if published > self.brief.as_of:
                    raise ValueError("Search evidence exceeds initialization starting date")
        return self


def render_context(initialization: Initialization) -> str:
    """Human-readable projection for project lists and independent features."""
    b = initialization.brief
    lines = [f"Question: {b.question}", f"Included scope: {b.scope.include}",
             *([f"Excluded scope: {b.scope.exclude}"] if b.scope.exclude else []), f"Starting date: {b.as_of}",
             f"Horizon: {b.horizon}", f"Check interval: {b.step_scale}", "Source-supported knowledge:"]
    lines += [f"- [{n.type}; {', '.join(n.evidence_ids)}] {n.label}" for n in initialization.knowledge_graph.nodes if isinstance(n, Entity)]
    lines += ["Open questions:"] + [f"- [{q.id}; {q.status}] {q.question}" for q in initialization.uncertainties]
    return "\n".join(lines)
