"""Isolated due-time checks; mocked sources/models, actual routes and snapshots."""
import copy
import json
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from app.db import models
from app.services.linear_watcher_service import LinearWatcherService, current_state, check_due_at
from app.services.linear_kg_service import prepare_step_input
from tests.unit.test_kg_linear_flow import INIT, start, providers, next_fixture


def make_run(db,pid):
    config=models.RealityWatcherConfig(project_id=pid)
    db.add(config);db.flush()
    run=models.RealityWatcherRun(id='run-test',config_id=config.id,project_id=pid,status='running')
    db.add(run);db.commit()
    return run


def search_response(rows=None,success=True):
    return SimpleNamespace(success=success,error='search unavailable',search_results=rows or [])


@pytest.mark.asyncio
async def test_empty_window_preserves_unknown_nodes_and_kg_then_advances(client,test_db,providers):
    pid,graph=start(client,providers);next_fixture(providers)
    run=make_run(test_db,pid);project=test_db.get(models.Project,pid)
    original=copy.deepcopy(project.linear_input)
    worker=LinearWatcherService(search=SimpleNamespace(search_and_analyze_time_bounded=AsyncMock(return_value=search_response())))
    result=await worker.run(project,test_db,run.id,now=datetime(2026,10,15))
    assert result['action']=='no_important_update' and result['advance']['success']
    after=client.get(f'/api/projects/{pid}/linear/graph').json()
    assert after['current_step']==2
    old_ids=graph['frontier_node_ids']
    assert all(n['reality_status']=='pending' for n in after['nodes'] if n['id'] in old_ids)
    root=next(n for n in after['nodes'] if n['node_type']=='initial')
    assert after['knowledge_graph']==original['knowledge_graph']
    payload=prepare_step_input(after['nodes'],1,3)
    assert {n['id'] for n in payload['unverified_events']}=={n['id'] for n in after['nodes'] if n['reality_status']=='pending'}
    assert payload['confirmed_events']==[]
    assert project.linear_input==original
    assert providers.await_count==3
    parents=test_db.query(models.GraphVersion).filter_by(project_id=pid).all()
    assert len(parents)==3 and 'watcher_check' not in json.loads(parents[0].snapshot_data)


def incoming_model(stage,prompt):
    source='W:run-test:1';quote='维护者已发布正式版。'
    if stage=='extract':return dict(nodes=[
        dict(id='a',type='Actor',label='维护者',description='负责发布',evidence_ids=[source],valid_date=None,quote=quote),
        dict(id='f',type='Fact',label='正式版已经发布',description='',evidence_ids=[source],valid_date='2026-10-10',quote=quote)],
        edges=[dict(source='f',type='about',target='a',evidence_ids=[source],quote=quote)])
    if stage=='judge':return dict(decisions=[dict(id=i,decision='accept',reason='原文支持') for i in ('a','f','edge:0')])
    if stage=='merge':return dict(name='版本发布',node_groups=[[source+':a'],[source+':f']],uncertainties=[])
    assert stage=='validate'
    payload=json.loads(prompt.split('Input:\n')[1])
    fact=next(f['id'] for f in payload['fact_kg']['assertions'] if f['text']=='正式版已经发布')
    return dict(reason='有发布公告',events=[dict(node_id=n['id'],outcome='modified' if n['label']=='发布版本' else 'unknown',
        reason='实际已发布' if n['label']=='发布版本' else '公告没有说明计划',actual_outcome='正式版已发布' if n['label']=='发布版本' else None,
        actual_time='2026-10-10' if n['label']=='发布版本' else None,fact_ids=[fact] if n['label']=='发布版本' else [],
        quotes=[dict(source_id=source,text=quote)] if n['label']=='发布版本' else []) for i,n in enumerate(payload['candidates'])],uncertainty_updates=[])


@pytest.mark.asyncio
async def test_same_article_across_checks_preserves_source_and_fact_references(client,test_db,providers):
    pid,_=start(client,providers);next_fixture(providers)
    project=test_db.get(models.Project,pid);run=make_run(test_db,pid)
    row=SimpleNamespace(url='https://example.test/announcement',title='发布公告',snippet='摘要',published_date='2026-10-14')
    def worker():
        return LinearWatcherService(search=SimpleNamespace(search_and_analyze_time_bounded=AsyncMock(return_value=search_response([row]))),
            generate=AsyncMock(side_effect=incoming_model),read=AsyncMock(return_value={row.url:'维护者已发布正式版。'}))
    await worker().run(project,test_db,run.id,now=datetime(2026,10,15))
    second=worker()
    await second.run(project,test_db,'run-again',now=datetime(2026,10,22))
    after=client.get(f'/api/projects/{pid}/linear/graph').json()
    evidence=[n for n in after['knowledge_graph']['nodes'] if n['type']=='Evidence' and n.get('url')==row.url]
    assert len(evidence)==1 and evidence[0]['id']=='W:run-test:1'
    read_event=next(e for e in second.events if e['node_id']=='B')
    assert read_event['input']['source_id_maps']==[dict(selected_id='W:run-again:1',source_id='W:run-test:1')]
    for event in second.events:
        if event['node_id']=='V' and 'sources' in event['input']:
            assert event['input']['sources'][0]['id']=='W:run-test:1'


def test_source_reuse_requires_matching_date_and_body():
    from app.models.linear_initialization import KnowledgeGraph, Evidence
    from app.services.linear_watcher_service import reuse_saved_sources
    old=KnowledgeGraph.model_validate(INIT['knowledge_graph'])
    source=Evidence(id='new',kind='search',label='规则',url='https://www.example.test/?utm_source=test',
        content='摘要',published_date='2026-10-01')
    assert reuse_saved_sources([source],{source.url:'维护者拥有发布权限。'},old)==[dict(selected_id='new',source_id='E1')]
    for body,published in [('正文已修改','2026-10-01'),('维护者拥有发布权限。','2026-10-02'),('','2026-10-01')]:
        other=source.model_copy(update={'id':'new','published_date':published})
        assert reuse_saved_sources([other],{other.url:body},old)==[]
        assert other.id=='new'


@pytest.mark.asyncio
async def test_updates_both_graphs_before_next_generation_preserves_ids_and_original(client,test_db,providers):
    pid,graph=start(client,providers);next_fixture(providers)
    run=make_run(test_db,pid);project=test_db.get(models.Project,pid)
    original=copy.deepcopy(project.linear_input)
    row=SimpleNamespace(url='https://example.test/announcement',title='发布公告',snippet='摘要',published_date='2026-10-10')
    worker=LinearWatcherService(search=SimpleNamespace(search_and_analyze_time_bounded=AsyncMock(return_value=search_response([row]))),
        generate=AsyncMock(side_effect=incoming_model),read=AsyncMock(return_value={row.url:'维护者已发布正式版。'}))
    result=await worker.run(project,test_db,run.id,now=datetime(2026,10,15))
    assert result['advance']['success'] and result['action']=='validated'
    after=client.get(f'/api/projects/{pid}/linear/graph').json()
    root=next(n for n in after['nodes'] if n['node_type']=='initial')
    kg=after['knowledge_graph']
    assert {n['id'] for n in INIT['knowledge_graph']['nodes']} <= {n['id'] for n in kg['nodes']}
    assert len([n for n in kg['nodes'] if n['type']=='Actor'])==1
    assert '正式版已经发布' in providers.await_args.args[0]  # Next LLM saw the new fact.
    assert '正式版已发布' in providers.await_args.args[0]
    assert next(n for n in after['nodes'] if n['id']==graph['frontier_node_ids'][0])['actual_outcome']=='正式版已发布'
    assert worker.read.await_count==1
    stages=[call.args[0] for call in worker.external_generate.await_args_list]
    assert stages.count('extract')==stages.count('judge')==stages.count('merge')==1
    assert stages.count('validate')==2
    assert root['extra_data']['initial_state']['summary']== '材料称有发布权限，进展未知'
    assert project.linear_input==original
    assert after['knowledge_graph']==kg
    versions=test_db.query(models.GraphVersion).filter_by(project_id=pid).order_by(models.GraphVersion.version_number).all()
    first=client.get(f'/api/projects/{pid}/paths?version_id={versions[0].id}').json()
    latest=client.get(f'/api/projects/{pid}/paths?version_id={versions[-1].id}').json()
    assert first['knowledge_graph']==original['knowledge_graph']
    assert latest['knowledge_graph']==kg
    assert root['extra_data']['reasoning_basis']['fact_kg']['assertions'][0]['id']=='kg:r1'


@pytest.mark.asyncio
async def test_search_failure_writes_neither_graph_and_early_check_makes_no_calls(client,test_db,providers):
    pid,_=start(client,providers);run=make_run(test_db,pid);project=test_db.get(models.Project,pid)
    before=project.current_version_id
    search=SimpleNamespace(search_and_analyze_time_bounded=AsyncMock(return_value=search_response(success=False)))
    worker=LinearWatcherService(search=search)
    with pytest.raises(ValueError,match='not ended'):await worker.run(project,test_db,run.id,now=datetime(2026,10,13))
    assert search.search_and_analyze_time_bounded.await_count==0
    with pytest.raises(ValueError,match='search failed'):await worker.run(project,test_db,run.id,now=datetime(2026,10,15))
    assert project.current_version_id==before


@pytest.mark.asyncio
async def test_next_generation_failure_keeps_validation_checkpoint(client,test_db,providers):
    from app.services.llm_service import LLMResponse
    pid,_=start(client,providers)
    providers.side_effect=[LLMResponse(content='',success=False,error='offline',model='mock')]
    run=make_run(test_db,pid);project=test_db.get(models.Project,pid);parent=project.current_version_id
    worker=LinearWatcherService(search=SimpleNamespace(search_and_analyze_time_bounded=AsyncMock(return_value=search_response())))
    result=await worker.run(project,test_db,run.id,now=datetime(2026,10,15))
    assert not result['advance']['success'] and project.current_version_id!=parent
    state=json.loads(test_db.get(models.GraphVersion,project.current_version_id).snapshot_data)
    assert state['watcher_check']['action']=='no_important_update'
    with pytest.raises(ValueError,match='already checked'):await worker.run(project,test_db,run.id,now=datetime(2026,10,15))


def test_due_time_and_manual_trigger_are_bounded(client,test_db,providers,monkeypatch):
    from app.routers import reality_watcher
    class Clock(datetime):
        @classmethod
        def utcnow(cls): return datetime(2026,10,13)
    monkeypatch.setattr(reality_watcher, 'datetime', Clock)
    pid,_=start(client,providers)
    assert client.post(f'/api/projects/{pid}/watcher/trigger').status_code==409
    project=test_db.get(models.Project,pid)
    _,_,_,_,window=current_state(project,test_db)
    assert check_due_at(window)==datetime(2026,10,15)
    assert client.post(f'/api/projects/{pid}/watcher/enable').status_code==200
    cfg=test_db.query(models.RealityWatcherConfig).filter_by(project_id=pid).one()
    assert cfg.next_run_at==datetime(2026,10,15)


@pytest.mark.asyncio
async def test_scheduler_uses_window_not_interval_and_no_automatic_retry(client,test_db,providers,monkeypatch):
    from app.services import linear_watcher_scheduler as scheduler
    from app.routers import reality_watcher as router
    pid,_=start(client,providers);cfg=models.RealityWatcherConfig(project_id=pid,is_enabled=True,interval_hours=1)
    test_db.add(cfg);test_db.commit()
    monkeypatch.setattr(scheduler,'SessionLocal',lambda:test_db)
    execute=AsyncMock();monkeypatch.setattr(router,'execute_watcher_run',execute)
    await scheduler.check_due_projects(datetime(2026,10,14))
    assert execute.await_count==0
    await scheduler.check_due_projects(datetime(2026,10,15))
    assert execute.await_count==1
    await scheduler.check_due_projects(datetime(2026,10,15,0,1))
    assert execute.await_count==1  # Pending blocks duplicate work.
    run=test_db.query(models.RealityWatcherRun).filter_by(project_id=pid).one()
    run.status='failed';test_db.commit()
    await scheduler.check_due_projects(datetime(2026,10,15,0,2))
    assert execute.await_count==1  # Failures are not a paid-call retry loop.


@pytest.mark.parametrize('change,error',[
    ('quote','quote is not'),('missing','every candidate'),('date','after this check'),('fact','Unknown Watcher fact'),('unknown_result','Unknown event')])
def test_validation_rejects_unsupported_and_incomplete_results(change,error):
    from app.services.linear_watcher_contract import validate_reality
    from app.models.linear_initialization import Evidence
    raw=dict(reason='检查',events=[dict(node_id='n',outcome='confirmed',reason='公告支持',actual_outcome='已发布',
        actual_time='2026-10-10',fact_ids=['f'],quotes=[dict(source_id='s',text='已发布')])],uncertainty_updates=[])
    if change=='quote':raw['events'][0]['quotes'][0]['text']='没有这句话'
    if change=='missing':raw['events']=[]
    if change=='date':raw['events'][0]['actual_time']='2026-10-20'
    if change=='fact':raw['events'][0]['fact_ids']=['made-up']
    if change=='unknown_result':raw['events'][0]['outcome']='unknown'
    with pytest.raises(ValueError,match=error):validate_reality(raw,[{'id':'n'}],dict(fact_kg={'assertions':[{'id':'f','evidence_ids':['s']}]},uncertainties=[]),
        [Evidence(id='s',kind='search',label='公告',content='版本已发布',published_date='2026-10-10')],dict(start='2026-10-07',end='2026-10-14'))


def test_manual_writes_wait_while_watcher_validates(client,test_db,providers):
    pid,graph=start(client,providers);make_run(test_db,pid)
    before=client.get(f'/api/projects/{pid}/linear/graph').json()
    assert client.post(f'/api/projects/{pid}/nodes/{graph["frontier_node_ids"][0]}/mark-reality',json={'outcome_type':'confirmed'}).status_code==403
    assert client.post(f'/api/projects/{pid}/linear/advance').status_code==409
    assert client.get(f'/api/projects/{pid}/linear/graph').json()==before


@pytest.mark.asyncio
async def test_bad_validation_cannot_change_either_graph(client,test_db,providers):
    pid,_=start(client,providers);run=make_run(test_db,pid);project=test_db.get(models.Project,pid)
    before=client.get(f'/api/projects/{pid}/linear/graph').json()
    row=SimpleNamespace(url='https://example.test/announcement',title='发布公告',snippet='摘要',published_date='2026-10-10')
    def bad(stage,prompt):
        data=incoming_model(stage,prompt)
        if stage=='validate':
            for event in data['events']:
                if event['quotes']:event['quotes'][0]['text']='原文没有这句话'
        return data
    worker=LinearWatcherService(search=SimpleNamespace(search_and_analyze_time_bounded=AsyncMock(return_value=search_response([row]))),
        generate=AsyncMock(side_effect=bad),read=AsyncMock(return_value={row.url:'维护者已发布正式版。'}))
    with pytest.raises(ValueError,match='quote'):await worker.run(project,test_db,run.id,now=datetime(2026,10,15))
    assert client.get(f'/api/projects/{pid}/linear/graph').json()==before


def test_resolved_question_requires_current_quote_and_keeps_id():
    from app.services.linear_watcher_contract import validate_reality
    from app.models.linear_initialization import Evidence
    payload=dict(reason='审查公告',events=[],uncertainty_updates=[dict(uncertainty_id='g1',reason='公告说明审查通过',quotes=[dict(source_id='s',text='审查通过')])])
    result=validate_reality(payload,[],dict(fact_kg={'assertions':[]},uncertainties=[dict(id='g1',status='open')]),
        [Evidence(id='s',kind='search',label='公告',content='审查通过',published_date='2026-10-10')],dict(start='2026-10-07',end='2026-10-14'))
    assert result.uncertainty_updates[0].uncertainty_id=='g1'


def test_due_trigger_runs_executor_and_exposes_saved_trace(client,test_db,providers,monkeypatch):
    from app.db import base
    from app.routers import reality_watcher as router
    from app.services import linear_watcher_service as worker_module
    class DueClock(datetime):
        @classmethod
        def utcnow(cls):return datetime(2026,10,15)
        @classmethod
        def now(cls,tz=None):return datetime(2026,10,15,tzinfo=tz)
    pid,_=start(client,providers);next_fixture(providers)
    monkeypatch.setattr(router,'datetime',DueClock)
    monkeypatch.setattr(worker_module,'datetime',DueClock)
    monkeypatch.setattr(base,'SessionLocal',lambda:test_db)
    monkeypatch.setattr(worker_module,'get_search_service',lambda:SimpleNamespace(search_and_analyze_time_bounded=AsyncMock(return_value=search_response())))
    response=client.post(f'/api/projects/{pid}/watcher/trigger')
    assert response.status_code==200,response.text
    run=client.get(f'/api/projects/{pid}/watcher/runs/{response.json()["run_id"]}').json()
    assert run['status']=='completed' and run['action']=='no_important_update'
    assert run['auto_advance_status']=='advanced'
    assert run['run_data']['events'][-1]['graph_state']['current_step']==2
    assert client.get(f'/api/projects/{pid}/linear/graph').json()['current_step']==2


@pytest.mark.asyncio
async def test_rejected_candidates_are_retained_and_question_resolution_is_saved(client,test_db,providers):
    pid,graph=start(client,providers);next_fixture(providers)
    run=make_run(test_db,pid);project=test_db.get(models.Project,pid)
    text='审查未通过，维护者取消了本轮发布与公布发布计划。'
    row=SimpleNamespace(url='https://example.test/cancellation',title='审查公告',snippet=text,published_date='2026-10-10')
    def cancel(stage,prompt):
        if stage=='validate':
            payload=json.loads(prompt.split('Input:\n')[1]);sid='W:run-test:1'
            fact=next(f['id'] for f in payload['fact_kg']['assertions'] if f['text']=='本轮发布与公布计划已取消')
            return dict(reason='公告明确取消',events=[dict(node_id=n['id'],outcome='rejected',reason='原计划明确取消',
                actual_outcome='本轮计划已取消',actual_time='2026-10-10',fact_ids=[fact],quotes=[dict(source_id=sid,text=text)]) for n in payload['candidates']],
                uncertainty_updates=[dict(uncertainty_id='g1',reason='审查未通过',quotes=[dict(source_id=sid,text='审查未通过')])])
        data=incoming_model(stage,prompt)
        if stage=='extract':
            for n in data['nodes']:n['quote']=text
            data['nodes'][1]['label']='本轮发布与公布计划已取消'
            for e in data['edges']:e['quote']=text
        if stage=='merge': data['uncertainties']=['发布日期是否明确？']
        return data
    worker=LinearWatcherService(search=SimpleNamespace(search_and_analyze_time_bounded=AsyncMock(return_value=search_response([row]))),
        generate=AsyncMock(side_effect=cancel),read=AsyncMock(return_value={row.url:text}))
    result=await worker.run(project,test_db,run.id,now=datetime(2026,10,15))
    after=client.get(f'/api/projects/{pid}/linear/graph').json()
    assert result['advance']['success'] and result['marked_count']==2
    for node in after['nodes']:
        if node['id'] in graph['frontier_node_ids']:
            assert node['reality_status']=='excluded'
            assert node['extra_data']['watcher_validation']['reason']=='原计划明确取消'
    assert after['uncertainties'][0]['id']=='g1' and after['uncertainties'][0]['status']=='resolved'
    assert after['uncertainties'][0]['resolution']['quotes'][0]['text']=='审查未通过'
    assert [(q['id'],q['status']) for q in after['uncertainties']]==[('g1','resolved'),('g2','open')]
    assert 'uncertainties' in providers.await_args.args[0]
    for node in after['nodes']:
        assert node['extra_data']['uncertainties']==after['uncertainties']


@pytest.mark.asyncio
async def test_rechecks_older_unknowns_with_later_reporting_and_skips_resolved(client,test_db,providers):
    from app.services.linear_watcher_service import due_candidates
    from tests.unit.test_kg_linear_flow import generation
    from app.services.llm_service import LLMResponse
    pid,first=start(client,providers);next_fixture(providers)
    first_run=make_run(test_db,pid);project=test_db.get(models.Project,pid)
    original=copy.deepcopy(project.linear_input)
    empty=LinearWatcherService(search=SimpleNamespace(search_and_analyze_time_bounded=AsyncMock(return_value=search_response())))
    await empty.run(project,test_db,first_run.id,now=datetime(2026,10,15))
    cfg=test_db.query(models.LinearSimulationConfig).filter_by(project_id=pid).one()
    cfg.max_total_steps=3;test_db.commit()
    second=client.get(f'/api/projects/{pid}/linear/graph').json()
    run=models.RealityWatcherRun(id='run-later',config_id=first_run.config_id,project_id=pid,status='running')
    test_db.add(run);test_db.commit()
    row=SimpleNamespace(url='https://example.test/later-report',title='后续公告',snippet='维护者已发布正式版。',published_date='2026-10-20')
    seen=[]
    def later_model(stage,prompt):
        if stage!='validate':
            # Adapt only the mocked provider's source reference to this run.
            data=incoming_model(stage,prompt)
            return json.loads(json.dumps(data,ensure_ascii=False).replace('W:run-test:1','W:run-later:1'))
        payload=json.loads(prompt.split('Input:\n')[1]);seen.extend(payload['candidates'])
        fact=next(f['id'] for f in payload['fact_kg']['assertions'] if f['text']=='正式版已经发布')
        target=first['frontier_node_ids'][0]
        return dict(reason='后续公告核实往轮动作',events=[dict(node_id=n['id'],outcome='confirmed' if n['id']==target else 'unknown',
            reason='公告支持' if n['id']==target else '证据不足',actual_outcome='正式版已发布' if n['id']==target else None,
            actual_time='2026-10-10' if n['id']==target else None,fact_ids=[fact] if n['id']==target else [],
            quotes=[dict(source_id='W:run-later:1',text='维护者已发布正式版。')] if n['id']==target else []) for n in payload['candidates']],uncertainty_updates=[])
    _,third=generation()
    for c in third['candidates']:c.update(window_start='2026-10-21',window_end='2026-10-28')
    providers.side_effect=[LLMResponse(content='',parsed_json=third,success=True,model='mock')]
    search=SimpleNamespace(search_and_analyze_time_bounded=AsyncMock(return_value=search_response([row])))
    worker=LinearWatcherService(search=search,generate=AsyncMock(side_effect=later_model),read=AsyncMock(return_value={row.url:'维护者已发布正式版。'}))
    result=await worker.run(project,test_db,run.id,now=datetime(2026,10,22))
    assert {n['id'] for n in seen}==set(first['frontier_node_ids']+second['frontier_node_ids'])
    assert result['candidate_counts']==dict(current=2,previous=2)
    assert search.search_and_analyze_time_bounded.await_count==4
    assert all(c.kwargs['time_window_start']=='2026-10-14' for c in search.search_and_analyze_time_bounded.await_args_list)
    after=client.get(f'/api/projects/{pid}/linear/graph').json()
    old=next(n for n in after['nodes'] if n['id']==first['frontier_node_ids'][0])
    assert old['reality_status']=='happened' and old['actual_time']=='2026-10-10'
    assert first['frontier_node_ids'][1] in {e['id'] for e in prepare_step_input(after['nodes'],2,3)['unverified_events']}
    assert '正式版已发布' in providers.await_args.args[0]
    _,snapshot,_,_,window=current_state(project,test_db)
    remaining={n['id'] for n in due_candidates(snapshot,prepare_step_input(after['nodes'],2,3)['brief'],window)}
    assert old['id'] not in remaining
    assert project.linear_input==original


def test_due_candidates_excludes_not_due_non_kg_and_resolved():
    from app.services.linear_watcher_service import due_candidates
    from app.services.linear_kg_service import SEMANTICS
    base=dict(node_type='step',reality_status='pending',reasoning_step=1,
              extra_data=dict(event_semantics=SEMANTICS,window_start='2026-10-07',window_end='2026-10-14'))
    nodes=[dict(base,id='old'),dict(base,id='confirmed',reality_status='happened'),dict(base,id='rejected',reality_status='excluded'),
           dict(base,id='future',reasoning_step=3,extra_data=dict(event_semantics=SEMANTICS,window_start='2026-10-21',window_end='2026-10-28')),
           dict(base,id='legacy',extra_data={}),dict(base,id='root',node_type='initial'),
           dict(base,id='manual',reasoning_step=2,extra_data=dict(event_semantics=SEMANTICS))]
    assert {n['id'] for n in due_candidates(dict(nodes=nodes),dict(as_of='2026-10-07',horizon='2026-11-07',step_scale='一周'),dict(start='2026-10-14',end='2026-10-21'))}=={'old','manual','future'}


def test_prediction_dates_can_span_rounds_or_be_unknown():
    from app.services.linear_kg_contract import validate_step
    from tests.unit.test_kg_linear_flow import generation
    _,data=generation()
    payload=dict(step_window={'start':'2026-10-07','end':'2026-10-14'},fact_kg={'assertions':[{'id':'kg:r1'}]},uncertainties=[{'id':'g1'}])
    data['candidates'][0].update(window_start='2026-11-01',window_end='2026-11-07')
    data['candidates'][1].update(window_start=None,window_end=None)
    result=validate_step(data,payload)
    assert result.candidates[0].window_end.isoformat()=='2026-11-07'
    assert result.candidates[1].window_end is None
    data['candidates'][1]['window_end']='2026-10-14'
    with pytest.raises(ValueError,match='both'):validate_step(data,payload)


@pytest.mark.asyncio
async def test_budget_defers_candidates_and_later_search_covers_missed_days(client,test_db,providers,monkeypatch):
    pid,first=start(client,providers);next_fixture(providers)
    test_db.query(models.LinearSimulationConfig).filter_by(project_id=pid).first().search_budget = 1
    test_db.commit()
    run=make_run(test_db,pid);project=test_db.get(models.Project,pid)
    search=SimpleNamespace(search_and_analyze_time_bounded=AsyncMock(return_value=search_response()))
    worker=LinearWatcherService(search=search)
    await worker.run(project,test_db,run.id,now=datetime(2026,10,15))
    state=json.loads(test_db.get(models.GraphVersion,project.current_version_id).snapshot_data)
    deferred=state['watcher_check']['deferred_ids']
    assert len(deferred)==1 and search.search_and_analyze_time_bounded.await_count==1
    by_id={n['id']:n for n in state['nodes']}
    checked=state['watcher_check']['validation']['events'][0]['node_id']
    assert by_id[checked]['extra_data']['last_checked_date']=='2026-10-14'
    assert by_id[checked]['extra_data']['next_check_date']=='2026-10-21'
    assert by_id[deferred[0]]['extra_data']['last_checked_date'] is None
    # Next tick: deferred old candidate is ahead of already checked/new ones.
    from app.services.linear_watcher_service import due_candidates, check_schedule
    window=dict(start='2026-10-14',end='2026-10-21')
    brief=prepare_step_input(state['nodes'],1,3)['brief']
    selected=due_candidates(state,brief,window)[0]
    assert selected['id']==deferred[0]
    assert check_schedule(selected,brief)['search_since']=='2026-10-07'
    assert search.search_and_analyze_time_bounded.await_args.kwargs['query']==by_id[checked]['label']


def test_confirmation_distinguishes_early_late_and_unknown_prediction_times():
    from app.services.linear_watcher_contract import validate_reality
    from app.models.linear_initialization import Evidence
    basis=dict(fact_kg={'assertions':[{'id':'f','evidence_ids':['s']}]},uncertainties=[])
    source=Evidence(id='s',kind='search',label='公告',content='已发布',published_date='2026-10-20')
    raw=dict(reason='有公告',events=[dict(node_id='n',outcome='confirmed',reason='发生',actual_outcome='已发布',actual_time='2026-10-18',fact_ids=['f'],quotes=[dict(source_id='s',text='已发布')])],uncertainty_updates=[])
    node=dict(id='n',extra_data=dict(window_start='2026-10-07',window_end='2026-10-14'))
    window=dict(start='2026-10-14',end='2026-10-21')
    with pytest.raises(ValueError,match='modified'):validate_reality(raw,[node],basis,[source],window)
    raw['events'][0]['outcome']='modified'
    assert validate_reality(raw,[node],basis,[source],window).events[0].outcome=='modified'
    node['extra_data'].update(window_start=None,window_end=None)
    raw['events'][0]['outcome']='confirmed'
    assert validate_reality(raw,[node],basis,[source],window).events[0].outcome=='confirmed'


def test_unknown_and_future_times_survive_actual_graph_save(client,providers):
    from tests.unit.test_kg_linear_flow import generation
    from app.services.llm_service import LLMResponse
    initial,step=generation()
    step['candidates'][0].update(window_start=None,window_end=None)
    step['candidates'][1].update(window_start='2026-11-01',window_end='2026-11-07')
    providers.side_effect=[LLMResponse(content='',parsed_json=x,success=True,model='mock') for x in (initial,step)]
    _,graph=start(client,providers)
    events={n['label']:n for n in graph['nodes'] if n['node_type']=='step'}
    assert events['发布版本']['predicted_time'] is None
    assert events['发布版本']['extra_data']['next_check_date']=='2026-10-14'
    assert events['公布发布计划']['predicted_time']=='2026-11-07'
    assert events['公布发布计划']['extra_data']['next_check_date']=='2026-11-01'


@pytest.mark.parametrize('fault',['unknown_id','already_resolved','duplicate','unsupported_quote'])
def test_uncertainty_updates_only_answer_existing_open_questions(fault):
    from app.services.linear_watcher_contract import validate_reality
    from app.models.linear_initialization import Evidence
    basis=dict(fact_kg={'assertions':[]},uncertainties=[dict(id='g1',status='open')])
    update=dict(uncertainty_id='g1',reason='公告回答',quotes=[dict(source_id='s',text='审查通过')])
    raw=dict(reason='审查公告',events=[],uncertainty_updates=[update])
    if fault=='unknown_id':update['uncertainty_id']='g2'
    if fault=='already_resolved':basis['uncertainties'][0]['status']='resolved'
    if fault=='duplicate':raw['uncertainty_updates'].append(copy.deepcopy(update))
    if fault=='unsupported_quote':update['quotes'][0]['text']='无此原文'
    with pytest.raises(ValueError):validate_reality(raw,[],basis,
        [Evidence(id='s',kind='search',label='公告',content='审查通过',published_date='2026-10-10')],dict(start='2026-10-07',end='2026-10-14'))


@pytest.mark.asyncio
@pytest.mark.parametrize('foreign_quote',[False,True])
async def test_candidate_material_isolation_and_final_relation_references(client,test_db,providers,foreign_quote):
    import re
    pid,first=start(client,providers);next_fixture(providers)
    run=make_run(test_db,pid);project=test_db.get(models.Project,pid);parent=project.current_version_id
    texts={'发布版本':'维护者发布版本，取得渠道A发布权限，公告说明审查通过。',
           '公布发布计划':'维护者公布发布计划，取得渠道B发布权限，公告说明审查仍待处理。'}
    async def search(**kwargs):
        label=kwargs['query'];url='https://example.test/'+('a' if label=='发布版本' else 'b')
        return search_response([SimpleNamespace(url=url,title=label,snippet=texts[label],published_date='2026-10-10')])
    observed=[]
    def model(stage,prompt):
        if stage=='validate':
            payload=json.loads(prompt.split('Input:\n')[1]);assert len(payload['candidates'])==1
            node=payload['candidates'][0];label=node['label'];text=texts[label];source=payload['sources'][0]['id']
            channel='渠道A' if label=='发布版本' else '渠道B';other='渠道B' if channel=='渠道A' else '渠道A'
            facts=payload['fact_kg']['assertions'];assert not any(other in f['text'] for f in facts)
            fact=next(f['id'] for f in facts if channel in f['text']);observed.append((node['id'],source,fact))
            quote_source=observed[0][1] if foreign_quote and len(observed)==2 else source
            return dict(reason='当前来源支持',events=[dict(node_id=node['id'],outcome='confirmed',reason='当前公告支持动作',
                actual_outcome=label,actual_time='2026-10-10',fact_ids=[fact],quotes=[dict(source_id=quote_source,text=text)])],
                uncertainty_updates=[dict(uncertainty_id='g1',reason=text,quotes=[dict(source_id=source,text=text)])])
        source=re.search(r'W:run-test:\d+',prompt).group();channel='渠道A' if '渠道A' in prompt else '渠道B'
        text=next(t for t in texts.values() if channel in t)
        if stage=='extract':return dict(nodes=[dict(id='a',type='Actor',label='维护者',description='',evidence_ids=[source],valid_date=None,quote=text),
            dict(id='c',type='Capability',label='扩展发布权限',description=channel,evidence_ids=[source],valid_date=None,quote=text)],
            edges=[dict(source='a',type='has_capability',target='c',evidence_ids=[source],quote=text)])
        if stage=='judge':return dict(decisions=[dict(id=i,decision='accept',reason='原文支持') for i in ('a','c','edge:0')])
        return dict(name='当前候选的知识',node_groups=[[source+':a'],[source+':c']],uncertainties=[])
    worker=LinearWatcherService(search=SimpleNamespace(search_and_analyze_time_bounded=AsyncMock(side_effect=search)),
        read=AsyncMock(return_value={'https://example.test/a':texts['发布版本'],'https://example.test/b':texts['公布发布计划']}),generate=AsyncMock(side_effect=model))
    if foreign_quote:
        with pytest.raises(ValueError,match='quote'):await worker.run(project,test_db,run.id,now=datetime(2026,10,15))
        assert project.current_version_id==parent
        return
    result=await worker.run(project,test_db,run.id,now=datetime(2026,10,15))
    after=client.get(f'/api/projects/{pid}/linear/graph').json()
    assert result['advance']['success'] and len(observed)==2
    assert {f for _,_,f in observed}=={'kg:r2'}
    marked=[n for n in after['nodes'] if n['id'] in first['frontier_node_ids']]
    assert {n['extra_data']['watcher_validation']['fact_ids'][0] for n in marked}=={'kg:r2','kg:r3'}
    assert after['uncertainties'][0]['status']=='open'
    checkpoint=next(json.loads(v.snapshot_data) for v in test_db.query(models.GraphVersion).filter_by(project_id=pid) if v.source=='watcher_validation')
    assert len(checkpoint['watcher_check']['uncertainty_conflicts'])==1
    stages=[e['node_id'] for e in result['events']]
    assert stages.index('V')<stages.index('S',stages.index('S')+1)<stages.index('U')
    for node in marked:
        event=node['extra_data']['watcher_validation']
        fact=next(f for f in prepare_step_input(after['nodes'],1,3)['fact_kg']['assertions'] if f['id']==event['fact_ids'][0])
        assert event['quotes'][0]['source_id'] in fact['evidence_ids']


@pytest.mark.asyncio
async def test_no_eligible_candidates_skips_search_and_validation(client,test_db,providers,monkeypatch):
    from tests.unit.test_kg_linear_flow import generation
    from app.services.llm_service import LLMResponse
    initial,step=generation()
    for candidate in step['candidates']:candidate.update(window_start='2026-11-01',window_end='2026-11-07')
    providers.side_effect=[LLMResponse(content='',parsed_json=x,success=True,model='mock') for x in (initial,step)]
    pid,first=start(client,providers);next_fixture(providers)
    run=make_run(test_db,pid);project=test_db.get(models.Project,pid)
    def forbidden():raise AssertionError('no candidate needs a search client')
    monkeypatch.setattr('app.services.linear_watcher_service.get_search_service',forbidden)
    model=AsyncMock(side_effect=AssertionError('no candidate needs validation'))
    worker=LinearWatcherService(generate=model)
    result=await worker.run(project,test_db,run.id,now=datetime(2026,10,15))
    assert result['advance']['success'] and result['searches']==[]
    assert not any(e['node_id'] in ('S','V') for e in result['events'])
    assert model.await_count==0
    after=client.get(f'/api/projects/{pid}/linear/graph').json()
    assert all(n['reality_status']=='pending' for n in after['nodes'] if n['id'] in first['frontier_node_ids'])


def test_reality_schema_preserves_context_but_only_allows_current_source_citations():
    from app.services.linear_watcher_contract import reality_review_schema
    from app.models.linear_initialization import Evidence
    basis={'fact_kg':{'assertions':[{'id':'old','evidence_ids':['E1']},{'id':'current','evidence_ids':['W1']}]},
           'uncertainties':[{'id':'g1','status':'open'},{'id':'g2','status':'resolved'}]}
    source=Evidence(id='W1',kind='user',label='当前来源',content='材料')
    schema=reality_review_schema([{'id':'c1'}],basis,[source])
    fields=schema['$defs']['EventValidation']['properties']
    assert fields['fact_ids']['items']['enum']==['current']
    assert fields['node_id']['enum']==['c1']
    assert schema['$defs']['EvidenceQuote']['properties']['source_id']['enum']==['W1']
    assert schema['$defs']['UncertaintyUpdate']['properties']['uncertainty_id']['enum']==['g1']
    assert len(basis['fact_kg']['assertions'])==2
    empty=reality_review_schema([{'id':'c1'}],{'fact_kg':{'assertions':[]},'uncertainties':[]},[])
    assert empty['$defs']['EventValidation']['properties']['fact_ids']['maxItems']==0
    assert empty['properties']['uncertainty_updates']['maxItems']==0
