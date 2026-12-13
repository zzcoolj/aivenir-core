"""Independent source extraction and review, followed by a constrained merge."""
import json
import logging
from typing import Literal
from pydantic import Field, ConfigDict, field_validator
from app.models.linear_initialization import StrictModel, Entity, Relation, Evidence, EvidenceQuote, Uncertainty, normalize_uncertainties
from app.prompts.inputs.linear import SOURCE_EXTRACT, SOURCE_JUDGE, MERGE
from app.prompts.templates import render_prompt
from app.services.linear_evidence import quoted_evidence
from app.services.runtime_settings import get_runtime_model_settings


class CandidateNode(Entity):
    quote: str = Field(min_length=1)

    @field_validator('description', mode='before')
    @classmethod
    def empty_description(cls, value):
        return '' if value is None else value


class CandidateEdge(Relation):
    quote: str = Field(min_length=1)


class Extraction(StrictModel):
    nodes: list[CandidateNode]
    edges: list[CandidateEdge] = Field(default_factory=list)


class Decision(StrictModel):
    # Extra commentary cannot change the candidate; only these three fields drive decisions.
    model_config = ConfigDict(extra='ignore', str_strip_whitespace=True)
    id: str
    decision: Literal['accept', 'reject']
    reason: str = Field(min_length=1)


class Review(StrictModel):
    model_config = ConfigDict(extra='ignore', str_strip_whitespace=True)
    decisions: list[Decision]


def source_review_schema(candidate_ids=None):
    """Use the same review contract for the provider and the local validator."""
    schema = Review.model_json_schema()
    schema['additionalProperties'] = False
    schema['$defs']['Decision']['additionalProperties'] = False
    if candidate_ids is not None:
        schema['properties']['decisions'].update(minItems=len(candidate_ids), maxItems=len(candidate_ids))
        schema['$defs']['Decision']['properties']['id']['enum'] = list(candidate_ids)
    return schema


class MergePlan(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    node_groups: list[list[str]]
    uncertainties: list[str]


class PipelineOutput(StrictModel):
    name: str
    nodes: list[Entity]
    edges: list[Relation]
    uncertainties: list[Uncertainty]
    evidence: list[Evidence]

    @field_validator('uncertainties', mode='before')
    @classmethod
    def read_uncertainties(cls, value):
        return normalize_uncertainties(value)


def in_text(quote: str, text: str):
    return ''.join(quote.split()) in ''.join(text.split())


def split_source(text, size, overlap):
    """Cover every character, overlapping boundaries without dropping a suffix."""
    parts = []
    start = 0
    while True:
        end = min(len(text), start + size)
        parts.append(dict(index=len(parts)+1, start=start, end=end, source_chars=len(text)))
        if end == len(text):
            return parts
        start = end - overlap


class InitializationPipeline:
    def __init__(self, generate, read):
        self.parameters = get_runtime_model_settings().linear
        self.generate = generate
        self.read = read
        self.events = []

    def record(self, stage, input, output, source_id=None):
        part = input.get('source_chunk') or input.get('source', {}).get('source_chunk', {})
        logging.getLogger(__name__).info('Source processing: stage=%s source=%s segment=%s', stage, source_id, part.get('index'))
        self.events.append({'stage': stage, 'source_id': source_id, 'input': input, 'output': output})

    async def run(self, brief, evidence):
        urls = [e.url for e in evidence if e.kind == 'search']
        bodies = await self.read(urls)
        self.record('read', {'urls': urls}, bodies)
        if urls and not any(bodies.get(url) for url in urls):
            for source in evidence:
                if source.kind == 'search':
                    source.content = ''
                    source.review = {'status':'read_failed','reason':'The article body could not be read.'}
                    self.record('source_error', {'source':source.model_dump(mode='json')}, source.review, source.id)
            raise ValueError('No selected source article could be read')
        nodes = {}; edges = []
        for source in evidence:
            if source.kind == 'search':
                source.content = bodies.get(source.url, '')
                if not source.content:
                    source.review = {'status': 'read_failed', 'reason': 'The article body could not be read.'}
                    self.record('source_error', {'source': source.model_dump(mode='json')}, source.review, source.id)
                    continue
            parts = split_source(source.content, self.parameters.source_chunk_chars, self.parameters.source_chunk_overlap)
            audit = {'status':'reviewed', 'chunk_ranges':parts, 'extraction':{'nodes':[], 'edges':[]},
                     'judgment':{'decisions':[]}, 'accepted_ids':[], 'rejected':[], 'accepted_quotes':[], 'skipped_judge_segments':[]}
            for part in parts:
                source_data = source.model_dump(mode='json', exclude={'review'})
                source_data['content'] = source.content[part['start']:part['end']]
                source_data['source_chunk'] = part
                candidate_prefix = source.id if len(parts) == 1 else f"{source.id}:part{part['index']}"
                extraction_input = {'brief': brief.model_dump(mode='json'), 'source': source_data}
                raw = await self.generate('extract', render_prompt(SOURCE_EXTRACT,
                    brief=brief.model_dump_json(), source=json.dumps(source_data, ensure_ascii=False)))
                self.record('extract', extraction_input, raw, source.id)
                extracted = Extraction.model_validate(raw)
                local_nodes = {n.id: n for n in extracted.nodes}
                if len(local_nodes) != len(extracted.nodes) or any(n.startswith('edge:') for n in local_nodes):
                    raise ValueError('Duplicate or reserved candidate ID')
                candidates = [{'id': n.id, 'kind': 'node', 'content': n.model_dump(mode='json')} for n in extracted.nodes]
                candidates += [{'id': f'edge:{i}', 'kind': 'edge', 'content': e.model_dump(mode='json')} for i,e in enumerate(extracted.edges)]
                judge_input = {**extraction_input, 'candidates': candidates}
                if candidates:
                    judged = await self.generate('judge', render_prompt(SOURCE_JUDGE,
                        brief=brief.model_dump_json(), source=json.dumps(source_data, ensure_ascii=False),
                        candidates=json.dumps(candidates, ensure_ascii=False),
                        candidate_count=len(candidates), candidate_ids=json.dumps([c['id'] for c in candidates])),
                        response_schema=source_review_schema([c['id'] for c in candidates]))
                    self.record('judge', judge_input, judged, source.id)
                else:
                    judged = {'decisions': []}
                    audit['skipped_judge_segments'].append(part['index'])
                decisions = Review.model_validate(judged).decisions
                by_id = {d.id: d for d in decisions}
                if len(by_id) != len(decisions) or set(by_id) != {c['id'] for c in candidates}:
                    logging.getLogger(__name__).warning('Judge ID mismatch: expected=%s returned=%s', [c['id'] for c in candidates], [d.id for d in decisions])
                    raise ValueError('Judge must decide every candidate exactly once')
                accepted = []; rejected = []
                for candidate in candidates:
                    cid = candidate['id']; item = candidate['content']; d = by_id[cid]
                    reason = d.reason if d.decision == 'reject' else None
                    if item['evidence_ids'] != [source.id]:
                        reason = 'The citation does not refer to the current source.'
                    elif not in_text(item['quote'], source_data['content']):
                        reason = 'The quotation does not occur in the source passage.'
                    elif candidate['kind'] == 'node' and item.get('valid_date') and item['valid_date'] > brief.as_of.isoformat():
                        reason = 'The effective date is after the starting date.'
                    elif candidate['kind'] == 'edge' and (item['source'] not in local_nodes or item['target'] not in local_nodes):
                        reason = 'An edge endpoint is missing.'
                    elif candidate['kind'] == 'edge':
                        expected = {'has_capability':('Actor','Capability'),
                                    'constrained_by':('Actor','Constraint'), 'about':('Fact','Actor')}[item['type']]
                        if (local_nodes[item['source']].type, local_nodes[item['target']].type) != expected:
                            reason = 'Invalid edge endpoint types.'
                    if reason:
                        rejected.append({'id': cid, 'reason': reason, 'judge_decision': d.decision})
                    else:
                        accepted.append(cid)
                kept_nodes = {n.id for n in extracted.nodes if n.id in accepted}
                for i, edge in enumerate(extracted.edges):
                    cid = f'edge:{i}'
                    if cid in accepted and (edge.source not in kept_nodes or edge.target not in kept_nodes):
                        accepted.remove(cid)
                        rejected.append({'id': cid, 'reason': 'An edge endpoint did not pass review.', 'judge_decision': by_id[cid].decision})
                review = {'status':'reviewed', 'extraction':raw, 'judgment':judged,
                          'accepted_ids':accepted, 'rejected':rejected}
                self.record('accepted', {'source_id':source.id, 'source_chunk':part, 'judge_skipped':not candidates}, review, source.id)
                prefix = '' if len(parts) == 1 else f"part{part['index']}:"
                for item in raw['nodes']:
                    audit['extraction']['nodes'].append({**item, 'id':prefix+item['id']})
                for item in raw.get('edges', []):
                    audit['extraction']['edges'].append({**item, 'source':prefix+item['source'], 'target':prefix+item['target']})
                audit['judgment']['decisions'].extend({**d, 'id':prefix+d['id']} for d in judged['decisions'])
                audit['accepted_ids'].extend(prefix+cid for cid in accepted)
                audit['rejected'].extend({**r,'id':prefix+r['id']} for r in rejected)
                audit['accepted_quotes'].extend(c['content']['quote'] for c in candidates if c['id'] in accepted)
                for n in extracted.nodes:
                    if n.id in kept_nodes:
                        key = f'{candidate_prefix}:{n.id}'
                        nodes[key] = Entity(**{**n.model_dump(exclude={'quote','quotes'}), 'id':key,
                            'quotes':[EvidenceQuote(source_id=source.id,text=n.quote)]})
                for i, edge in enumerate(extracted.edges):
                    if f'edge:{i}' in accepted:
                        edges.append(Relation(**{**edge.model_dump(exclude={'quote'}),
                            'source':f'{candidate_prefix}:{edge.source}', 'target':f'{candidate_prefix}:{edge.target}'}))
            audit['accepted_quotes'] = list(dict.fromkeys(audit['accepted_quotes']))
            source.review = audit
        merge_input = {'brief':brief.model_dump(mode='json'),
            'accepted':{'nodes':[n.model_dump(mode='json') for n in nodes.values()],
                        'edges':[e.model_dump(mode='json') for e in edges]},
            'evidence':quoted_evidence(evidence, list(nodes.values()))}
        raw = await self.generate('merge', render_prompt(MERGE, brief=brief.model_dump_json(),
            accepted=json.dumps(merge_input['accepted'],ensure_ascii=False),
            evidence=json.dumps(merge_input['evidence'],ensure_ascii=False)))
        self.record('merge', merge_input, raw)
        plan = MergePlan.model_validate(raw)
        grouped = [nid for group in plan.node_groups for nid in group]
        if any(not group for group in plan.node_groups) or not set(grouped).issubset(nodes):
            raise ValueError('Merge groups must contain known, nonempty candidates')
        # Ambiguous membership must not merge otherwise unrelated groups.
        # Keep repeated candidates separate, preserving their reviewed content.
        from collections import Counter
        repeated={nid for nid,count in Counter(grouped).items() if count>1}
        plan.node_groups=[clean for group in plan.node_groups if (clean:=[nid for nid in group if nid not in repeated])]
        plan.node_groups.extend([nid] for nid in nodes if nid in repeated)
        # Preserve ungrouped candidates without inventing content.
        plan.node_groups.extend([nid] for nid in nodes if nid not in set(grouped))
        compatible_groups = []
        for group in plan.node_groups:
            buckets = {}
            for nid in group:
                node = nodes[nid]
                buckets.setdefault((node.type, node.valid_date), []).append(nid)
            compatible_groups.extend(buckets.values())
        merged = []; remap = {}
        for i, group in enumerate(compatible_groups):
            items = [nodes[nid] for nid in group]
            node = items[0].model_copy(deep=True);node.id=f'n{i+1}'
            node.description='\n'.join(dict.fromkeys(n.description for n in items if n.description))
            node.evidence_ids=list(dict.fromkeys(eid for n in items for eid in n.evidence_ids))
            node.quotes=[q for n in items for q in n.quotes]
            merged.append(node)
            remap.update({nid:node.id for nid in group})
        relations = {}
        for edge in edges:
            key=(remap[edge.source],edge.type,remap[edge.target])
            if key not in relations:
                relations[key]=edge.model_copy(update={'source':key[0],'target':key[2]},deep=True)
            else:
                relations[key].evidence_ids=list(dict.fromkeys(relations[key].evidence_ids+edge.evidence_ids))
        return PipelineOutput(name=plan.name,nodes=merged,edges=list(relations.values()),
                              uncertainties=plan.uncertainties,evidence=evidence)
