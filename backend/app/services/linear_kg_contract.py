"""Typed one-step contract shared by the linear service and its isolated experiment."""
from datetime import date, timedelta
import re
import calendar
from typing import Literal
from pydantic import Field, model_validator
from app.models.linear_initialization import StrictModel, Brief, normalize_uncertainty_fields
from app.prompts.linear_kg import START, STEP
from app.services.linear_parameters import MAX_KG_CANDIDATES
from app.services.linear_time import interval_days
VERSION = 'linear-first-step-v2'

class Observation(StrictModel):
    text: str = Field(min_length=1)
    fact_ids: list[str] = Field(min_length=1)

class InitialNode(StrictModel):
    id: Literal['initial']
    summary: str = Field(min_length=1)
    observations: list[Observation] = Field(max_length=6)
    gap_ids: list[str]

class Candidate(StrictModel):
    id: str = Field(min_length=1)
    event: str = Field(min_length=1)
    conditions: list[str] = Field(min_length=1)
    state_changes: list[str] = Field(min_length=1)
    fact_ids: list[str] = Field(min_length=1)
    assumptions: list[str]
    gap_ids: list[str]
    window_start: date | None
    window_end: date | None
    indicators: list[str] = Field(min_length=1)

    @model_validator(mode='after')
    def prediction_dates(self):
        if (self.window_start is None) != (self.window_end is None):
            raise ValueError('prediction dates must both be known or both null')
        if self.window_start and self.window_start > self.window_end:
            raise ValueError('prediction start must not exceed end')
        return self

class Coexistence(StrictModel):
    first: str
    second: str
    relation: Literal['can_cooccur', 'mutually_exclusive', 'unknown']
    reason: str = Field(min_length=1)

class Step(StrictModel):
    candidates: list[Candidate] = Field(max_length=MAX_KG_CANDIDATES)
    coexistence: list[Coexistence]
    limitation: str


def horizon_date(value, start):
    text = value.strip()
    try: return date.fromisoformat(text)
    except ValueError: pass
    dates = re.findall(r'\d{4}-\d{2}-\d{2}', text)
    if len(dates) == 1: return date.fromisoformat(dates[0])
    match = re.fullmatch(r'(?:未来|接下来)?([一二两三四五六七八九十]|\d{1,2})个?(天|周|月)', text)
    if not match: raise ValueError('Horizon needs an ISO end date or explicit number of days/weeks/months')
    number, unit = match.groups()
    count = int(number) if number.isdigit() else {'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9,'十':10}[number]
    if count < 1: raise ValueError('Horizon must be positive')
    if unit == '天': return start + timedelta(days=count)
    if unit == '周': return start + timedelta(days=7*count)
    total = start.year*12 + start.month-1 + count
    year, month = total//12, total%12+1
    return date(year, month, min(start.day, calendar.monthrange(year,month)[1]))



def prepare_brief(data):
    brief = Brief.model_validate(data).model_dump(mode='json')
    days = interval_days(brief['step_scale'])
    start = date.fromisoformat(brief['as_of']); horizon = horizon_date(brief['horizon'], start)
    brief['horizon'] = horizon.isoformat()
    end = min(start + timedelta(days=days), horizon)
    if end <= start: raise ValueError('prediction window must extend beyond starting date')
    return brief


def prepare(seed):
    if seed.get('status') != 'completed': raise ValueError('requires completed enrichment trace')
    brief = prepare_brief(seed['brief'])
    start = date.fromisoformat(brief['as_of'])
    end = min(start + timedelta(days=interval_days(brief['step_scale'])), date.fromisoformat(brief['horizon']))
    graph = seed['accepted']; facts = graph['assertions']
    if any(a['kind'] not in ('state', 'capability', 'constraint') for a in facts):
        raise ValueError('predictions/assumptions must not enter fact KG')
    if len({a['id'] for a in facts}) != len(facts): raise ValueError('duplicate fact ID')
    gaps = normalize_uncertainty_fields(seed)['uncertainties']
    if len({g['id'] for g in gaps}) != len(gaps): raise ValueError('duplicate gap ID')
    return {'brief': brief, 'fact_kg': graph, 'uncertainties': gaps,
            'source_dates': [{'id': s['id'], 'title': s['title'], 'published_date': s.get('published_date')} for s in seed['sources']],
            'step_window': {'start': start.isoformat(), 'end': end.isoformat()}}


def validate_initial(data, payload):
    node = InitialNode.model_validate(data); facts = {a['id']: a for a in payload['fact_kg']['assertions']}
    if set(node.gap_ids) != {g['id'] for g in payload['uncertainties'] if g.get('status','open')=='open'}:
        raise ValueError('starting node must retain all unresolved gaps')
    for o in node.observations:
        if not set(o.fact_ids) <= facts.keys(): raise ValueError('unknown starting fact reference')
    return node


def validate_step(data, payload):
    step = Step.model_validate(data)
    facts = {a['id'] for a in payload['fact_kg']['assertions']}; gaps = {g['id'] for g in payload['uncertainties']}
    if len({c.id for c in step.candidates}) != len(step.candidates) or any(c.id == 'initial' for c in step.candidates):
        raise ValueError('duplicate or reserved candidate ID')
    for c in step.candidates:
        if not set(c.fact_ids) <= facts or not set(c.gap_ids) <= gaps: raise ValueError('unknown step reference')
        if c.window_start and c.window_start < date.fromisoformat(payload['step_window']['start']):
            raise ValueError('candidate prediction starts before current check window')
    from itertools import combinations
    expected = {frozenset(pair) for pair in combinations([c.id for c in step.candidates], 2)}
    actual = [frozenset((pair.first, pair.second)) for pair in step.coexistence]
    if set(actual) != expected or len(actual) != len(expected):
        raise ValueError('coexistence must cover each candidate pair exactly once')
    return step
