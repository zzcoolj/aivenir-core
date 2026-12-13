"""Contracts for an entire window's automatic reality check."""
from datetime import date
from typing import Literal
from pydantic import Field
from app.models.linear_initialization import StrictModel, EvidenceQuote
from app.services.linear_initialization_pipeline import in_text
from app.services.linear_kg_service import metadata

class EventValidation(StrictModel):
    node_id: str
    outcome: Literal['confirmed','modified','rejected','unknown']
    reason: str = Field(min_length=1)
    actual_outcome: str | None
    actual_time: date | None
    fact_ids: list[str]
    quotes: list[EvidenceQuote]

class UncertaintyUpdate(StrictModel):
    uncertainty_id: str
    reason: str = Field(min_length=1)
    quotes: list[EvidenceQuote] = Field(min_length=1)

class RealityValidation(StrictModel):
    reason: str = Field(min_length=1)
    events: list[EventValidation]
    uncertainty_updates: list[UncertaintyUpdate]


def reality_review_schema(candidates, basis, sources):
    """Keep prior KG as context, but constrain citations to this check's evidence."""
    schema = RealityValidation.model_json_schema()
    definitions = schema['$defs']
    schema['properties']['events'].update(minItems=len(candidates), maxItems=len(candidates))
    definitions['EventValidation']['properties']['node_id']['enum'] = [n['id'] for n in candidates]
    source_ids = {e.id for e in sources if e.content}
    fact_ids = [f['id'] for f in basis['fact_kg']['assertions'] if source_ids.intersection(f['evidence_ids'])]
    fact_items = definitions['EventValidation']['properties']['fact_ids']
    if fact_ids:
        fact_items['items']['enum'] = fact_ids
    else:
        fact_items['maxItems'] = 0
    quote_id = definitions['EvidenceQuote']['properties']['source_id']
    if source_ids:
        quote_id['enum'] = sorted(source_ids)
    else:
        definitions['EventValidation']['properties']['quotes']['maxItems'] = 0
    question_ids = [q['id'] for q in basis['uncertainties'] if q.get('status') == 'open']
    if question_ids and source_ids:
        definitions['UncertaintyUpdate']['properties']['uncertainty_id']['enum'] = question_ids
    else:
        schema['properties']['uncertainty_updates']['maxItems'] = 0
    return schema


def validate_reality(raw, candidates, basis, sources, window):
    result = RealityValidation.model_validate(raw)
    ids = [e.node_id for e in result.events]
    if len(ids)!=len(set(ids)) or set(ids)!={n['id'] for n in candidates}:
        raise ValueError('Watcher must validate every candidate exactly once')
    facts = {f['id']:f for f in basis['fact_kg']['assertions']}
    by_id = {n['id']:n for n in candidates}
    texts = {e.id:e.content for e in sources if e.content}
    def check_quotes(quotes):
        if any(q.source_id not in texts or not in_text(q.text,texts[q.source_id]) for q in quotes):
            raise ValueError('Watcher quote is not in a retrieved source')
    for event in result.events:
        check_quotes(event.quotes)
        if not set(event.fact_ids).issubset(facts):
            raise ValueError('Unknown Watcher fact reference')
        if event.outcome!='unknown':
            if not event.actual_outcome or not event.fact_ids or not event.quotes:
                raise ValueError('A decisive validation needs actual outcome, reviewed facts and quotes')
            source_ids = {q.source_id for q in event.quotes}
            if any(not source_ids.intersection(facts[f]['evidence_ids']) for f in event.fact_ids):
                raise ValueError('Validation facts need supporting current sources')
        elif event.actual_outcome or event.actual_time:
            raise ValueError('Unknown event cannot carry an actual result')
        node = by_id[event.node_id]
        details = metadata(node.get('extra_data'))
        if event.actual_time and event.actual_time.isoformat()>window['end']:
            raise ValueError('Actual event date is after this check')
        prediction_start=details.get('window_start')
        prediction_end=details.get('window_end')
        if event.outcome=='confirmed' and (prediction_start or prediction_end):
            if not event.actual_time:
                raise ValueError('Dated prediction confirmation needs actual event date')
            actual=event.actual_time.isoformat()
            if (prediction_start and actual<prediction_start) or (prediction_end and actual>prediction_end):
                raise ValueError('Out-of-range actual event must be modified, not confirmed')
    open_ids = {g['id'] for g in basis['uncertainties'] if g.get('status')=='open'}
    resolved = [update.uncertainty_id for update in result.uncertainty_updates]
    if len(resolved)!=len(set(resolved)) or not set(resolved).issubset(open_ids):
        raise ValueError('Unknown or repeated unresolved question')
    for update in result.uncertainty_updates: check_quotes(update.quotes)
    return result
