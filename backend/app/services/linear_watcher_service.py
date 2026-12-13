"""One completed window: sources → reviewed KG → reality validation → next step.

The original project initialization is immutable. Evolving knowledge and question
records live in graph snapshots, alongside the events they support.
"""
import copy
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from app.db import models, crud
from app.models.linear_initialization import Initialization, KnowledgeGraph, Evidence
from app.prompts.linear_watcher import VALIDATE
from app.prompts.utils import infer_output_language
from app.services.linear_kg_service import build_reasoning_basis, metadata, kg_node, step_window, prepare_step_input
from app.services.linear_initialization_pipeline import InitializationPipeline
from app.services.linear_input_sources import select_initialization_sources, source_key
from app.services.linear_source_reader import LinearSourceReader
from app.services.linear_time import interval_days
from app.services.linear_evidence import quoted_evidence
from app.services.linear_watcher_contract import validate_reality, reality_review_schema, RealityValidation, EventValidation
from app.services.llm_service import get_llm_service, get_judgment_llm_service
from app.services.search_service import get_search_service
from app.services.rate_limiter import wait_for_rate_limit



def uses_kg_watcher(project, db):
    if not project or project.reasoning_mode!='linear' or not project.linear_input or not project.current_version_id:
        return False
    version=db.get(models.GraphVersion,project.current_version_id)
    if not version or not version.snapshot_data: return False
    return any(kg_node(n) for n in json.loads(version.snapshot_data).get('nodes',[]))


def current_state(project, db):
    version=db.get(models.GraphVersion,project.current_version_id) if project.current_version_id else None
    if not version or not version.snapshot_data: raise ValueError('Start linear reasoning before checking reality')
    snapshot=metadata(json.loads(version.snapshot_data))
    for node in snapshot.get('nodes', []):
        if kg_node(node): node['extra_data']=metadata(node.get('extra_data'))
    root=next((n for n in snapshot.get('nodes',[]) if n.get('node_type')=='initial' and kg_node(n)),None)
    if not root or not project.linear_input: raise ValueError('This check requires a KG-backed linear graph')
    config=db.query(models.LinearSimulationConfig).filter_by(project_id=project.id).one()
    if config.current_step<1: raise ValueError('Generate the first prediction window before checking reality')
    basis=metadata(root.get('extra_data'))['reasoning_basis']
    starts={metadata(n.get('extra_data'))['search_since'] for n in snapshot['nodes']
            if kg_node(n) and n.get('reasoning_step')==config.current_step and n.get('node_type')!='initial'}
    if len(starts)!=1: raise ValueError('Current prediction round needs one check window start')
    start=date.fromisoformat(starts.pop())
    end=min(start+timedelta(days=interval_days(basis['brief']['step_scale'])),date.fromisoformat(basis['brief']['horizon']))
    window=dict(start=start.isoformat(),end=end.isoformat())
    if snapshot.get('watcher_check',{}).get('step')==config.current_step:
        window=snapshot['watcher_check']['step_window']
    return version,snapshot,root,config,window


def check_due_at(window):
    # Date windows include their final day; check after that day has ended (UTC).
    return datetime.combine(date.fromisoformat(window['end'])+timedelta(days=1),datetime.min.time())


def check_schedule(node, brief):
    """Read explicit scheduling; derive missing metadata without rewriting predictions."""
    details = metadata(node.get('extra_data'))
    created = step_window(brief, max(0, node.get('reasoning_step', 1) - 1))
    return dict(next_check_date=details.get('next_check_date') or details.get('window_start') or created['end'],
                search_since=details.get('search_since') or created['start'],
                last_checked_date=details.get('last_checked_date'))


def due_candidates(snapshot, brief, window):
    candidates = [n for n in snapshot['nodes'] if kg_node(n) and n.get('node_type') != 'initial'
                  and n.get('reality_status') == 'pending'
                  and check_schedule(n, brief)['next_check_date'] <= window['end']]
    return sorted(candidates, key=lambda n: (check_schedule(n, brief)['next_check_date'], n['id']))


def knowledge_key(node):
    # Actor identity is its name; statement descriptions must not be silently changed.
    return (node.type,node.label,None if node.type=='Actor' else node.valid_date,
            '' if node.type=='Actor' else node.description)


def reuse_saved_sources(sources, bodies, graph):
    """Reuse a saved source only when its URL, publication date and body match."""
    saved={(source_key(n.url),n.published_date,n.content):n.id
           for n in graph.nodes if n.type=='Evidence' and n.kind=='search' and n.url and n.content}
    mappings=[]
    for source in sources:
        body=bodies.get(source.url,'')
        identifier=saved.get((source_key(source.url),source.published_date,body)) if body else None
        if identifier and identifier!=source.id:
            mappings.append(dict(selected_id=source.id,source_id=identifier))
            source.id=identifier
    return mappings


def merge_knowledge(old, incoming):
    """Append reviewed information; preserve old IDs and historical facts."""
    graph=old.model_copy(deep=True)
    existing={knowledge_key(n):n for n in graph.nodes if n.type!='Evidence'}
    remap={}; added=[]
    for node in incoming.nodes:
        if node.type=='Evidence': continue
        key=knowledge_key(node)
        if key in existing:
            target=existing[key]
            target.evidence_ids=list(dict.fromkeys(target.evidence_ids+node.evidence_ids))
            target.quotes += [q for q in node.quotes if q not in target.quotes]
        else:
            target=node.model_copy(deep=True)
            target.id=node.id if node.id.startswith('w:') and node.id not in {n.id for n in graph.nodes} else 'w:'+str(uuid.uuid4())
            graph.nodes.append(target);existing[key]=target;added.append(target.id)
        remap[node.id]=target.id
    evidence = incoming.evidence if hasattr(incoming,'evidence') else [n for n in incoming.nodes if n.type=='Evidence']
    evidence_ids={n.id for n in graph.nodes if n.type=='Evidence'}
    graph.nodes.extend(n.model_copy(deep=True) for n in evidence if n.id not in evidence_ids)
    edges={(e.source,e.type,e.target):e for e in graph.edges}
    for index,edge in enumerate(incoming.edges):
        key=(remap[edge.source],edge.type,remap[edge.target])
        if key in edges:
            edges[key].evidence_ids=list(dict.fromkeys(edges[key].evidence_ids+edge.evidence_ids))
        else:
            target=edge.model_copy(update={'source':key[0],'target':key[2]},deep=True)
            graph.edges.append(target);edges[key]=target;added.append('relation:'+str(len(graph.edges)))
        remap[f'kg:r{index+1}']=f'kg:r{next(i for i,e in enumerate(graph.edges) if (e.source,e.type,e.target)==key)+1}'
    return KnowledgeGraph.model_validate(graph.model_dump()),added,remap


class LinearWatcherService:
    def __init__(self, search=None, generate=None, read=None):
        self.search=search
        self.external_generate=generate
        self.read=read
        self.events=[];self.calls=[]

    def record(self,node_id,title,input,output,**extra):
        status=extra.pop('status','completed')
        self.events.append(dict(id=f'event-{len(self.events)+1:03}',node_id=node_id,title=title,
            input=copy.deepcopy(input),output=copy.deepcopy(output),status=status,**copy.deepcopy(extra)))

    async def generate(self,stage,prompt,response_schema=None):
        if self.external_generate: return await self.external_generate(stage,prompt)
        await wait_for_rate_limit()
        service=self.judgment_service if stage in ('judge','validate') else self.generation_service
        response=await service.generate(prompt,expect_json=True,
            temperature=self.parameters.source_judge_temperature if stage=='judge' else self.parameters.extraction_temperature,
            max_tokens=self.parameters.pipeline_max_tokens,timeout=self.parameters.pipeline_timeout,reasoning={'enabled':False},
            **({'response_schema': response_schema} if response_schema is not None else {}))
        self.calls.append(dict(stage=stage,model=response.model,success=response.success,
            input_tokens=response.input_tokens,output_tokens=response.output_tokens,
            cost_usd=response.reported_cost_usd,latency_ms=response.latency_ms,
            prompt=prompt,output=response.parsed_json,error=response.error))
        if not response.success or response.parsed_json is None: raise ValueError(f'{stage}: {response.error}')
        return response.parsed_json

    async def run(self,project,db,run_id,now=None):
        from app.services.runtime_settings import get_runtime_model_settings
        self.parameters = get_runtime_model_settings().linear
        self.generation_service = get_llm_service() if not self.external_generate else None
        self.judgment_service = get_judgment_llm_service() if not self.external_generate else None
        version,snapshot,root,config,window=current_state(project,db)
        base_version_id=version.id
        now=(now or datetime.now(timezone.utc)).replace(tzinfo=None)
        if now<check_due_at(window): raise ValueError('This check interval has not ended yet')
        previous=snapshot.get('watcher_check',{})
        if previous.get('step')==config.current_step:
            raise ValueError('This window was already checked; retry next-step generation instead')
        run_record=db.get(models.RealityWatcherRun,run_id)
        through=metadata(run_record.run_data).get('through_date') if run_record else None
        if through:
            through=date.fromisoformat(through)
            if through>now.date() or through<date.fromisoformat(window['end']):
                raise ValueError('Check-through date must be between the due window end and today UTC')
            window['end']=min(through,date.fromisoformat(metadata(root['extra_data'])['reasoning_basis']['brief']['horizon'])).isoformat()
        init=Initialization.model_validate(project.linear_input)
        stored=metadata(root['extra_data'])
        old=KnowledgeGraph.model_validate(snapshot.get('knowledge_graph') or init.knowledge_graph.model_dump())
        before_basis=copy.deepcopy(stored['reasoning_basis'])
        eligible=due_candidates(snapshot,before_basis['brief'],window)
        budget=config.search_budget
        if budget < 1: raise ValueError('Watcher max_searches must be positive')
        candidates=eligible[:budget]
        deferred=eligible[budget:]
        candidate_counts=dict(current=sum(n.get('reasoning_step')==config.current_step for n in candidates),
                              previous=sum(n.get('reasoning_step')!=config.current_step for n in candidates))
        run_record=db.get(models.RealityWatcherRun,run_id)
        if run_record: run_record.frontier_count=len(candidates)
        self.record('A','Load both graphs and select due candidates',dict(version_id=base_version_id,effective_settings=self.parameters.model_dump()),
            dict(brief=before_basis['brief'],step_window=window,candidates=candidates,deferred_candidates=deferred,search_budget=budget,candidate_counts=candidate_counts,knowledge_graph=old.model_dump(mode='json'),uncertainties=before_basis['uncertainties']),
            graph_state={**snapshot,'current_step':config.current_step},knowledge_graph=old.model_dump(mode='json'))
        if candidates: self.search=self.search or get_search_service()
        from app.services.search_service import SearchService
        searches=[];candidate_results=[];source_registry={};body_cache={};model_cache={}
        reader=self.read or LinearSourceReader(self.search).read
        cache_hits=[]
        async def cached_read(urls):
            missing=[url for url in urls if url not in body_cache]
            if missing:
                bodies=await reader(missing)
                body_cache.update({url:bodies.get(url,'') for url in missing})
            return {url:body_cache[url] for url in urls}
        async def cached_generate(stage,prompt,response_schema=None):
            key=(stage,prompt,json.dumps(response_schema,sort_keys=True))
            if key in model_cache:
                cache_hits.append(stage)
                return copy.deepcopy(model_cache[key])
            raw=await self.generate(stage,prompt,response_schema=response_schema)
            model_cache[key]=copy.deepcopy(raw)
            return raw
        reviewed_sources=set()
        brief=init.brief.model_copy(update={'as_of':date.fromisoformat(window['end']),
            'horizon':before_basis['brief']['horizon']})
        for candidate in candidates:
            schedule=check_schedule(candidate,before_basis['brief'])
            since=schedule['last_checked_date'] or schedule['search_since']
            query=candidate['label']
            search=await self.search.search_and_analyze_time_bounded(query=query,context=project.context,
                language=infer_output_language(init.brief.question),time_window_start=since,
                time_window_end=(date.fromisoformat(window['end'])+timedelta(days=1)).isoformat(),max_results=self.parameters.search_results)
            if not search.success:
                self.record('S','Candidate search failed',dict(candidate_id=candidate['id'],query=query),dict(error=search.error),status='failed')
                raise ValueError('Watcher search failed: '+str(search.error))
            dated=[r for r in search.search_results if SearchService._published_in_window(r.published_date,start_date=since,
                end_date=(date.fromisoformat(window['end'])+timedelta(days=1)).isoformat())]
            selected=select_initialization_sources(dated,date.fromisoformat(window['end']),self.parameters.selected_sources)
            sources=[]
            for row in selected:
                key=(source_key(row.url),row.published_date)
                if key not in source_registry:
                    source_registry[key]=Evidence(id=f'W:{run_id}:{len(source_registry)+1}',kind='search',label=row.title,
                        content=row.snippet,url=row.url,published_date=row.published_date,retrieved_at=datetime.now(timezone.utc))
                sources.append(source_registry[key].model_copy(deep=True))
            entry=dict(node_id=candidate['id'],query=query,search_window=dict(start=since,end=window['end']),
                       source_ids=[e.id for e in sources],search_results=[vars(r) for r in search.search_results])
            searches.append(entry)
            self.record('S','Search this candidate',dict(candidate_id=candidate['id'],query=query,search_window=entry['search_window'],max_results=self.parameters.search_results),
                dict(searches=[entry],selected=[e.model_dump(mode='json') for e in sources]),candidate_id=candidate['id'])
            if sources:
                bodies=await cached_read([source.url for source in sources])
                source_id_maps=reuse_saved_sources(sources,bodies,old)
                cache_hits.clear()
                pipeline=InitializationPipeline(cached_generate,cached_read)
                pipeline.parameters=self.parameters
                reused_ids={e.id for e in sources if e.id in reviewed_sources}
                try: incoming=await pipeline.run(brief,sources)
                finally:
                    ids={'read':'B','extract':'E','judge':'J','accepted':'K','merge':'M','source_error':'B'}
                    titles={'read':'Read the sources for this candidate','extract':'Extract knowledge from the current passage','judge':'Review the current passage',
                            'accepted':'Keep accepted items and rejection reasons','merge':'Merge accepted knowledge for this candidate','source_error':'Record the failed source read'}
                    for e in pipeline.events:
                        if e['stage']=='read': e['input']['source_id_maps']=source_id_maps
                        reused=(e['source_id'] in reused_ids and e['stage'] in ('extract','judge')) or (e['stage']=='merge' and 'merge' in cache_hits)
                        self.record(ids[e['stage']],titles[e['stage']],e['input'],e['output'],source_id=e['source_id'],candidate_id=candidate['id'],reused=reused)
                reviewed_sources.update(e.id for e in incoming.evidence if e.content)
                local_graph,_,_=merge_knowledge(old,incoming)
                local_basis=build_reasoning_basis(project.linear_input,local_graph.model_dump(mode='json'))
                local_basis['uncertainties']=copy.deepcopy(before_basis['uncertainties'])
                payload=dict(brief=before_basis['brief'],step_window=window,candidates=[candidate],
                    fact_kg=local_basis['fact_kg'],uncertainties=local_basis['uncertainties'],
                    sources=quoted_evidence([e for e in incoming.evidence if e.content], incoming.nodes))
                raw=await self.generate('validate',VALIDATE+json.dumps(payload,ensure_ascii=False),
                    response_schema=reality_review_schema([candidate],local_basis,incoming.evidence))
                self.record('V','Validate the selected candidate and its inquiries',payload,raw,candidate_id=candidate['id'])
                result=validate_reality(raw,[candidate],local_basis,incoming.evidence,window)
                candidate_results.append(dict(node_id=candidate['id'],graph=local_graph,incoming=incoming,validation=result))
            else:
                result=RealityValidation(reason='No usable new sources. The candidate stays unverified.',events=[EventValidation(node_id=candidate['id'],
                    outcome='unknown',reason='No usable new evidence',actual_outcome=None,actual_time=None,fact_ids=[],quotes=[])],uncertainty_updates=[])
                self.record('V','Record that the candidate remains unverified',dict(candidates=[candidate]),result.model_dump(mode='json'),candidate_id=candidate['id'])
                candidate_results.append(dict(node_id=candidate['id'],graph=None,incoming=None,validation=result))
        updated=old;added=[];basis=copy.deepcopy(before_basis);events=[];question_updates={};reference_maps=[]
        for item in candidate_results:
            result=item['validation'].model_copy(deep=True)
            if item['graph'] is not None:
                updated,new_ids,remap=merge_knowledge(updated,item['graph'])
                added.extend(new_ids)
                used={f:remap[f] for event in result.events for f in event.fact_ids}
                for event in result.events:event.fact_ids=[used[f] for f in event.fact_ids]
                reference_maps.append(dict(node_id=item['node_id'],fact_ids=used))
                for question in item['incoming'].uncertainties:
                    if question.question not in {g['question'] for g in basis['uncertainties']}:
                        next_id=max((int(g['id'][1:]) for g in basis['uncertainties'] if g['id'].startswith('g') and g['id'][1:].isdigit()),default=0)+1
                        basis['uncertainties'].append(dict(id=f'g{next_id}',question=question.question,status='open'))
            events.extend(result.events)
            for update in result.uncertainty_updates:question_updates.setdefault(update.uncertainty_id,[]).append(update)
        conflicts=[];updates=[]
        for identifier,items in question_updates.items():
            if len({u.reason for u in items})>1:
                conflicts.append(dict(uncertainty_id=identifier,reason='The candidates supply different answers. The inquiry stays open.',updates=[u.model_dump(mode='json') for u in items]))
            else:
                update=items[0].model_copy(deep=True)
                update.quotes=list({(q.source_id,q.text):q for u in items for q in u.quotes}.values())
                updates.append(update)
        questions=copy.deepcopy(basis['uncertainties'])
        basis=build_reasoning_basis(project.linear_input,updated.model_dump(mode='json'))
        basis['uncertainties']=questions
        validation=RealityValidation(reason='Each selected candidate was checked against its own evidence.' if candidates else 'No candidates were selected for this check.',events=events,uncertainty_updates=updates)
        current_sources={e.id:e for item in candidate_results if item['incoming'] for e in item['incoming'].evidence if e.content}
        validate_reality(validation.model_dump(mode='json'),candidates,basis,list(current_sources.values()),window)
        self.record('U','Combine the reviewed knowledge after all checks',dict(candidate_ids=[n['id'] for n in candidates]),
            dict(knowledge_graph=updated.model_dump(mode='json'),reasoning_basis=basis,added_ids=added,
                 fact_id_maps=reference_maps,validation=validation.model_dump(mode='json'),uncertainty_conflicts=conflicts))
        important=bool(added or len(basis['uncertainties'])>len(before_basis['uncertainties']) or validation.uncertainty_updates or any(e.outcome!='unknown' for e in validation.events))
        if not important:
            updated=old;basis=before_basis
        by_id={n['id']:n for n in snapshot['nodes']}
        for event in validation.events:
            node=by_id[event.node_id]
            node['extra_data']['watcher_validation']=event.model_dump(mode='json')
            node['extra_data'].update(last_checked_date=window['end'],
                next_check_date=(date.fromisoformat(window['end'])+timedelta(days=interval_days(basis['brief']['step_scale']))).isoformat() if event.outcome=='unknown' else None)
            if event.outcome!='unknown':
                node['reality_status']='excluded' if event.outcome=='rejected' else 'happened'
                node['actual_outcome']=event.actual_outcome
                node['actual_time']=event.actual_time.isoformat() if event.actual_time else None
            node['is_frontier']=False
        for update in validation.uncertainty_updates:
            item=next(g for g in basis['uncertainties'] if g['id']==update.uncertainty_id)
            item.update(status='resolved',resolution=update.model_dump(mode='json'))
        snapshot['knowledge_graph']=updated.model_dump(mode='json')
        snapshot['uncertainties']=copy.deepcopy(basis['uncertainties'])
        for node in snapshot['nodes']:
            details=metadata(node.get('extra_data'))
            if kg_node(node) and 'uncertainties' in details:
                details['uncertainties']=copy.deepcopy(basis['uncertainties'])
                node['extra_data']=details
        stored['checked_through']=window['end']
        stored['reasoning_basis']=basis
        stored['uncertainties']=copy.deepcopy(basis['uncertainties'])
        root['extra_data']=stored
        # Known actual events form the next basis. Unknown predictions never become facts.
        confirmed=[e.node_id for e in validation.events if e.outcome in ('confirmed','modified')]
        # A late decision on an older event must not roll the current basis back.
        current_nodes=[by_id[i] for i in snapshot['frontier_node_ids'] if i in by_id]
        prior=list(dict.fromkeys(i for n in current_nodes for i in metadata(n['extra_data']).get('basis_ids',[])))
        known=[n['id'] for n in current_nodes if n.get('reality_status')=='happened']
        if not known:
            known=[i for i in prior if by_id.get(i,{}).get('reality_status')=='happened' and by_id[i].get('node_type')!='initial']
        known+=confirmed
        frontier=list(dict.fromkeys(known)) or [root['id']]
        snapshot['frontier_node_ids']=frontier
        for node in snapshot['nodes']:node['is_frontier']=node['id'] in frontier
        check=dict(run_id=run_id,base_version_id=base_version_id,step=config.current_step,step_window=window,
                   candidate_counts=candidate_counts,search_budget=budget,searches=searches,uncertainty_conflicts=conflicts,deferred_ids=[n['id'] for n in deferred],
                   action='validated' if important else 'no_important_update',validation=validation.model_dump(mode='json'))
        snapshot['watcher_check']=check
        # Abort if another operation changed the project while external calls were running.
        db.refresh(project)
        if project.current_version_id!=base_version_id: raise ValueError('Graph changed during the check; no updates applied')
        child=crud.create_graph_version_no_commit(db=db,project_id=project.id,tree_id=version.tree_id,
            tree_number=version.tree_number,version_number=crud.get_next_version_number(db,project.id,version.tree_id),
            source='watcher_validation',snapshot_data=json.dumps(snapshot,ensure_ascii=False),parent_version_id=version.id,
            label=f'Watcher check: round {config.current_step}',version_metadata=json.dumps(check,ensure_ascii=False))
        project.current_version_id=child.id;config.current_frontier=json.dumps(frontier)
        db.commit()
        self.record('F','Save both graphs and the validation record',dict(validation=validation.model_dump(mode='json')),
            dict(version_id=child.id,action=check['action']),graph_state={**snapshot,'current_step':config.current_step},knowledge_graph=updated.model_dump(mode='json'))
        from app.routers.simulation import _auto_advance_after_mark
        next_input=prepare_step_input(snapshot['nodes'],config.current_step,config.max_branches_per_step) if window['end']<basis['brief']['horizon'] and config.current_step<config.max_total_steps else {}
        if window['end']>=basis['brief']['horizon']:
            advance=dict(success=False,status='horizon_reached')
        else:
            advance=await _auto_advance_after_mark(db,project,frontier[0])
        self.calls.extend(advance.get('llm_calls', []))
        current=db.get(models.GraphVersion,project.current_version_id)
        final=json.loads(current.snapshot_data)
        self.record('N','Advance or finish from the updated basis',next_input,advance,
            graph_state={**final,'current_step':config.current_step},knowledge_graph=updated.model_dump(mode='json'),
            status='completed' if advance['status'] in ('advanced','max_steps_reached','horizon_reached') else 'failed')
        return dict(action=check['action'],reason=validation.reason,advance=advance,base_version_id=base_version_id,
                    candidate_counts=candidate_counts,searches=searches,
                    marked_count=sum(e.outcome!='unknown' for e in validation.events),
                    step=check['step'],step_window=window,events=self.events,model_calls=self.calls)
