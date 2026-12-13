"""Daily interval shares the exact KG/Watcher pipeline used by weekly projects."""
import copy
import json
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from app.db import models
from app.services.linear_time import interval_days
from app.services.linear_kg_service import step_window
from app.services.linear_kg_contract import prepare_brief
from app.services.linear_watcher_service import LinearWatcherService, check_due_at
from app.services.public_linear import watcher_state
from tests.unit.test_kg_linear_flow import INIT, providers, generation
from tests.unit.test_linear_watcher import make_run, search_response, incoming_model


@pytest.mark.parametrize('value,days',[('每天',1),('daily',1),('quotidien',1),('一周',7),('weekly',7)])
def test_interval(value,days):
    assert interval_days(value)==days


def test_daily_windows_clip_horizon_and_keep_prediction_dates_separate():
    brief={**INIT['brief'],'horizon':'2026-10-10','step_scale':'每天'}
    assert prepare_brief(brief)['step_scale']=='每天'
    assert step_window(brief,0)==dict(start='2026-10-07',end='2026-10-08')
    assert step_window(brief,2)==dict(start='2026-10-09',end='2026-10-10')
    assert check_due_at(step_window(brief,0))==datetime(2026,10,9)
    with pytest.raises(ValueError):step_window(brief,3)
    with pytest.raises(ValueError):interval_days('每小时')


@pytest.mark.asyncio
async def test_daily_reality_updates_both_graphs_then_rotates_unknowns(client,test_db,providers):
    init=copy.deepcopy(INIT);init['brief'].update(step_scale='每天',horizon='2026-10-10')
    pid=client.post('/api/inputs/linear/projects',json={'name':'每日检查','initialization':init}).json()['id']
    response=client.post(f'/api/projects/{pid}/linear/start',json={'config':{'max_total_steps':2,'merge_frequency':0}})
    assert response.status_code==200,response.text
    original=response.json();project=test_db.get(models.Project,pid);run=make_run(test_db,pid)
    _,next_step=generation()
    for c in next_step['candidates']:c.update(window_start='2026-10-08',window_end='2026-10-09')
    from app.services.llm_service import LLMResponse
    providers.side_effect=[LLMResponse(content='',parsed_json=next_step,success=True,model='mock')]
    row=SimpleNamespace(url='https://example.test/announcement',title='公告',snippet='摘要',published_date='2026-10-08')
    async def generate(stage,prompt):
        return json.loads(json.dumps(incoming_model(stage,prompt)).replace('2026-10-10','2026-10-08'))
    worker=LinearWatcherService(search=SimpleNamespace(search_and_analyze_time_bounded=AsyncMock(return_value=search_response([row]))),
        generate=generate,read=AsyncMock(return_value={row.url:'维护者已发布正式版。'}))
    result=await worker.run(project,test_db,run.id,now=datetime(2026,10,9))
    assert result['advance']['status']=='advanced'
    current=client.get(f'/api/projects/{pid}/linear/graph').json()
    assert any(n['label']=='正式版已经发布' for n in current['knowledge_graph']['nodes'])
    pending=next(n for n in current['nodes'] if n['id'] in original['frontier_node_ids'] and n['reality_status']=='pending')
    assert pending['extra_data']['next_check_date']=='2026-10-09'
    run.status='completed';test_db.commit()
    # Final prediction round still gets checked before the configured stop.
    empty=LinearWatcherService(search=SimpleNamespace(search_and_analyze_time_bounded=AsyncMock(return_value=search_response())))
    stopped=await empty.run(project,test_db,'last-check',now=datetime(2026,10,10))
    assert stopped['advance']['status']=='max_steps_reached'
    state=watcher_state(test_db,project,now=datetime(2026,10,11))
    assert state.state=='stopped' and state.stop_reason=='max_steps_reached'


def test_restart_marks_interrupted_checks_failed_without_retries(client,test_db,providers,monkeypatch):
    from tests.unit.test_kg_linear_flow import start
    from app.services import linear_watcher_scheduler as scheduler
    pid,_=start(client,providers);run=make_run(test_db,pid)
    run_id=run.id
    monkeypatch.setattr(scheduler,'SessionLocal',lambda:test_db)
    scheduler.recover_interrupted_runs()
    run=test_db.get(models.RealityWatcherRun,run_id)
    assert run.status=='failed' and json.loads(run.run_data)['interrupted']
    state=watcher_state(test_db,test_db.get(models.Project,pid))
    assert state.state=='failed'


@pytest.mark.asyncio
async def test_creation_command_uses_actual_save_start_and_enable_routes(client,test_db,providers,monkeypatch,tmp_path):
    from scripts.create_tracked_linear_case import create
    from app.db import base
    from app.routers import linear_inputs
    init=copy.deepcopy(INIT);init['brief'].update(step_scale='每天',horizon='2026-11-07')
    async def initialize(_):
        return linear_inputs.Draft(name='model title',initialization=init)
    monkeypatch.setattr(linear_inputs,'initialize',initialize)
    monkeypatch.setattr(base,'SessionLocal',lambda:test_db)
    form=tmp_path/'form.json';output=tmp_path/'result.json'
    form.write_text(json.dumps({'brief':init['brief'],'background':''}))
    await create(SimpleNamespace(form=form,output=output,name='command-created',max_steps=30,enable_watcher=True))
    result=json.loads(output.read_text())
    project=test_db.get(models.Project,result['project_id'])
    assert project.current_version_id==result['version_id']
    assert project.name=='command-created'
    assert test_db.query(models.RealityWatcherConfig).filter_by(project_id=project.id).one().is_enabled
    assert test_db.query(models.LinearSimulationConfig).filter_by(project_id=project.id).one().max_total_steps==30


@pytest.mark.asyncio
async def test_explicit_catchup_preserves_rounds_and_starts_next_prediction_at_checked_date(client,test_db,providers):
    from tests.unit.test_kg_linear_flow import start, next_fixture
    from app.services.linear_watcher_service import current_state
    from app.services.linear_kg_service import prepare_step_input
    pid,original=start(client,providers)
    _,step=generation()
    for c in step['candidates']: c.update(window_start='2026-10-25',window_end='2026-11-01')
    from app.services.llm_service import LLMResponse
    providers.side_effect=[LLMResponse(content='',parsed_json=step,success=True,model='mock')]
    project=test_db.get(models.Project,pid)
    run=make_run(test_db,pid)
    run.run_data=json.dumps({'through_date':'2026-10-25'})
    test_db.commit()
    search=AsyncMock(return_value=search_response())
    worker=LinearWatcherService(search=SimpleNamespace(search_and_analyze_time_bounded=search))
    result=await worker.run(project,test_db,run.id,now=datetime(2026,10,25,18))
    assert result['step_window']=={'start':'2026-10-07','end':'2026-10-25'}
    assert result['step']==1 and result['advance']['status']=='advanced'
    version,snapshot,root,config,window=current_state(project,test_db)
    assert config.current_step==2
    assert window=={'start':'2026-10-25','end':'2026-11-01'}
    assert root['extra_data']['checked_through']=='2026-10-25'
    assert {n['id'] for n in snapshot['nodes'] if n['reasoning_step']==1}==set(original['frontier_node_ids'])
    old={n['id']:n for n in original['nodes']}
    for n in snapshot['nodes']:
        if n['id'] in old and n['node_type']!='initial':
            assert n['extra_data']['window_end']==old[n['id']]['extra_data']['window_end']
    assert all(c.kwargs['time_window_end']=='2026-10-26' for c in search.await_args_list)
    assert prepare_step_input(snapshot['nodes'],2,3)['step_window']==window


def test_catchup_endpoint_rejects_future_or_earlier_date_without_creating_run(client,test_db,providers):
    from tests.unit.test_kg_linear_flow import start
    pid,_=start(client,providers)
    for value in ('2099-01-01','2026-10-01'):
        r=client.post(f'/api/projects/{pid}/watcher/trigger?through_date={value}')
        assert r.status_code==422,r.text
    assert test_db.query(models.RealityWatcherRun).filter_by(project_id=pid).count()==0
