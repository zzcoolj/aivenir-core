"""KG-backed application flow: no provider calls; preserve both legacy modes."""
import copy
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from app.db import models
from app.services import linear_kg_service as kg
from app.services.llm_service import LLMResponse

INIT={'brief':{'question':'项目能否按期发布？','scope':{'include':'版本发布','exclude':''},'as_of':'2026-10-07','horizon':'未来一个月','step_scale':'一周'},
 'knowledge_graph':{'nodes':[{'id':'a','type':'Actor','label':'维护者','description':'负责发布','evidence_ids':['E1']},
                              {'id':'c','type':'Capability','label':'发布版本','description':'可发布','evidence_ids':['E1']},
                              {'id':'f1','type':'Fact','label':'材料称此前有审查要求','evidence_ids':['E1']},
                              {'id':'E1','type':'Evidence','kind':'search','label':'发布规则','content':'维护者拥有发布权限。','published_date':'2026-10-01','url':'https://example.test'}],
 'edges':[{'source':'a','type':'has_capability','target':'c','evidence_ids':['E1']}]},
 'uncertainties':['审查进展未知']}


def generation():
    initial={'id':'initial','summary':'材料称有发布权限，进展未知','observations':[{'text':'材料称可发布版本','fact_ids':['kg:r1']}],'gap_ids':['g1']}
    c={'event':'发布版本','conditions':['审查通过'],'state_changes':['版本成为可下载'], 'fact_ids':['kg:r1'],
       'assumptions':['本周通过审查'],'gap_ids':['g1'],'window_start':'2026-10-07','window_end':'2026-10-14','indicators':['发布记录']}
    step={'candidates':[{'id':'c1',**c},{'id':'c2',**{**c,'event':'公布发布计划'}}],
          'coexistence':[{'first':'c1','second':'c2','relation':'can_cooccur','reason':'发布和公告可以共存'}],'limitation':'审查未知'}
    return initial, step

@pytest.fixture
def providers(monkeypatch):
    initial, step=generation()
    generate=AsyncMock(side_effect=[LLMResponse(content='',parsed_json=x,success=True,model='mock') for x in [initial,step,step]])
    monkeypatch.setattr(kg,'get_llm_service',lambda:SimpleNamespace(generate=generate))
    result=SimpleNamespace(success=True,answer={'choice':'accept'},model='mock-judge',input_tokens=0,output_tokens=0,reported_cost_usd=0,latency_ms=0)
    evaluate=AsyncMock(return_value={'primary':result,'shadow':None})
    monkeypatch.setattr(kg,'get_judgment_service',lambda:SimpleNamespace(evaluate=evaluate))
    monkeypatch.setattr(kg,'wait_for_rate_limit',AsyncMock())
    return generate


def start(client, providers):
    saved=client.post('/api/inputs/linear/projects',json={'name':'KG测试','initialization':INIT})
    assert saved.status_code==201
    pid=saved.json()['id']
    response=client.post(f'/api/projects/{pid}/linear/start',json={'config':{'max_total_steps':2,'merge_frequency':0}})
    assert response.status_code==200, response.text
    return pid,response.json()


def test_adapter_keeps_facts_and_normalizes_relative_horizon():
    p=kg.build_reasoning_basis(INIT)
    assert p['brief']['horizon']=='2026-11-07'
    assert {a['id'] for a in p['fact_kg']['assertions']}=={'kg:r1','f1'}
    # The generation boundary exposes assertions rather than a second full KG.
    assert set(p['fact_kg'])=={'actors','assertions'}
    assert 'a' not in {a['id'] for a in p['fact_kg']['assertions']}
    assert '明天必定发布' not in json.dumps(p['fact_kg'],ensure_ascii=False)
    assert INIT['brief']['horizon']=='未来一个月'


def test_step_preparation_requires_saved_basis_and_preserves_it():
    basis=kg.build_reasoning_basis(INIT)
    before=copy.deepcopy(basis)
    initial,_=generation()
    root={'id':'root','node_type':'initial','extra_data':{'initial_state':initial,'reasoning_basis':basis}}
    payload=kg.prepare_step_input([root],1,5)
    assert payload['step_window']=={'start':'2026-10-14','end':'2026-10-21'}
    assert payload['max_candidates']==3
    assert basis==before
    assert 'step_window' not in basis
    del root['extra_data']['reasoning_basis']
    with pytest.raises(ValueError,match='Restart linear reasoning'):
        kg.prepare_step_input([root],1,3)


def test_kg_judgment_failure_does_not_save_start_graph(client,providers,monkeypatch,test_db):
    async def failed(*a,**kw):raise ValueError('judge unavailable')
    monkeypatch.setattr(kg.KGLinearService,'judge_item',failed)
    saved=client.post('/api/inputs/linear/projects',json={'name':'fail','initialization':INIT})
    pid=saved.json()['id']
    r=client.post(f'/api/projects/{pid}/linear/start',json={})
    assert r.status_code==500
    assert test_db.query(models.GraphVersion).filter_by(project_id=pid).count()==0


def next_fixture(providers):
    _,step=generation()
    for c in step['candidates']:c.update(window_start='2026-10-14',window_end='2026-10-21')
    providers.side_effect=[LLMResponse(content='',parsed_json=step,success=True,model='mock')]


def test_legacy_linear_still_prunes_and_advances(client,monkeypatch):
    from app.routers import linear,simulation
    from tests.unit.test_linear_reality_driven_flow import FakeLinearService
    class Legacy(FakeLinearService):
        async def advance_one_step(self,**kwargs):
            result=await super().advance_one_step(**kwargs)
            if self.advance_calls==1:
                result.new_nodes.append({**result.new_nodes[0],'id':'legacy-peer'})
                result.new_edges.append({**result.new_edges[0],'id':'legacy-edge','target_id':'legacy-peer'})
                result.new_frontier.append('legacy-peer')
            return result
    service=Legacy();monkeypatch.setattr(linear,'get_linear_reasoning_service',lambda:service)
    monkeypatch.setattr(simulation,'get_linear_reasoning_service',lambda:service)
    pid=client.post('/api/projects',json={'name':'legacy','context':'旧线性背景','reasoning_mode':'linear'}).json()['id']
    started=client.post(f'/api/projects/{pid}/linear/start',json={'config':{'merge_frequency':0}})
    assert started.status_code==200
    r=client.post(f'/api/projects/{pid}/nodes/candidate-1/mark-reality',json={'outcome_type':'confirmed'})
    assert r.json()['auto_advanced'] and r.json()['excluded_nodes_count']==1,r.text


def test_end_state_reality_keeps_existing_pruning(client,test_db):
    import uuid
    pid=client.post('/api/projects',json={'name':'end-state','context':'终局背景','reasoning_mode':'end_state_first'}).json()['id']
    root={'id':'end-root','label':'起点','node_type':'initial','probability':1,'reality_status':'happened'}
    a={'id':'end-a','label':'路径A','node_type':'step','probability':0.5,'reality_status':'pending'}
    b={**a,'id':'end-b','label':'路径B'}
    snap={'nodes':[root,a,b],'edges':[{'id':'end-ea','source_id':'end-root','target_id':'end-a'},
                                  {'id':'end-eb','source_id':'end-root','target_id':'end-b'}],
          'end_states':[],'stakeholders':[],'reasoning_mode':'end_state_first'}
    version=models.GraphVersion(project_id=pid,tree_id=str(uuid.uuid4()),tree_number=1,version_number=1,
        source='test',snapshot_data=json.dumps(snap))
    test_db.add(version);test_db.flush();project=test_db.get(models.Project,pid);project.current_version_id=version.id;test_db.commit()
    r=client.post(f'/api/projects/{pid}/nodes/end-a/mark-reality',json={'outcome_type':'expected'})
    assert r.status_code==200,r.text
    assert r.json()['excluded_nodes_count']==1 and not r.json()['auto_advanced']


def test_user_or_watcher_added_candidate_keeps_kg_semantics(client,providers):
    pid,g=start(client,providers)
    added=client.post(f'/api/projects/{pid}/linear/add-branch',json={'label':'补充观察事件','description':'待确认的补充','source':'watcher'})
    assert added.status_code==200,added.text
    graph=client.get(f'/api/projects/{pid}/linear/graph').json()
    node=next(n for n in graph['nodes'] if n['label']=='补充观察事件')
    assert node['extra_data']['event_semantics']==kg.SEMANTICS
    marked=client.post(f'/api/projects/{pid}/nodes/{node["id"]}/mark-reality',json={'outcome_type':'confirmed'})
    assert marked.status_code==403,marked.text


def test_linear_response_keeps_actual_outcome_in_database_fallback():
    from app.routers.linear import _node_to_dict, _node_to_response, _dict_to_linear_node
    node=models.Node(id='n',project_id='p',label='预测发布',node_type='step',
                     actual_outcome='只发布了测试版',reality_status='happened')
    assert _node_to_response(node).actual_outcome=='只发布了测试版'
    assert _dict_to_linear_node(_node_to_dict(node)).actual_outcome=='只发布了测试版'
    assert _dict_to_linear_node({'id':'pending','label':'未确认'}).actual_outcome is None


@pytest.mark.parametrize('outcome', ['confirmed','modified','rejected'])
def test_kg_manual_reality_is_blocked_without_writes(client,test_db,providers,outcome):
    pid,graph=start(client,providers)
    before=client.get(f'/api/projects/{pid}/linear/graph').json()
    versions=test_db.query(models.GraphVersion).filter_by(project_id=pid).count()
    response=client.post(f'/api/projects/{pid}/nodes/{graph["frontier_node_ids"][0]}/mark-reality',
        json={'outcome_type':outcome,'actual_outcome':'用户声称的结果'})
    assert response.status_code==403 and 'Watcher' in response.text
    assert client.get(f'/api/projects/{pid}/linear/graph').json()==before
    assert test_db.query(models.GraphVersion).filter_by(project_id=pid).count()==versions
    assert test_db.query(models.RealityCheckpoint).filter_by(project_id=pid).count()==0
    assert providers.await_count==2


def test_kg_project_settings_persist_and_reject_before_write(client,providers,test_db):
    pid,_=start(client,providers)
    schema=client.get(f'/api/projects/{pid}/linear/parameter-definitions').json()
    assert schema['fields']['max_branches_per_step']['maximum']==3
    result=client.put(f'/api/projects/{pid}/linear/config',json={'search_budget':2,'max_branches_per_step':1,'max_total_steps':4})
    assert result.status_code==200,result.text
    assert result.json()['search_budget']==2
    assert client.get(f'/api/projects/{pid}/linear/status').json()['config']['max_branches_per_step']==1
    rejected=client.put(f'/api/projects/{pid}/linear/config',json={'search_budget':8,'max_branches_per_step':4})
    assert rejected.status_code==422
    assert test_db.query(models.LinearSimulationConfig).filter_by(project_id=pid).first().search_budget==2
    watcher=models.RealityWatcherConfig(project_id=pid)
    test_db.add(watcher);test_db.flush()
    test_db.add(models.RealityWatcherRun(config_id=watcher.id,project_id=pid,status='running'));test_db.commit()
    assert client.put(f'/api/projects/{pid}/linear/config',json={'search_budget':3}).status_code==409


@pytest.mark.asyncio
async def test_generation_uses_captured_settings(providers,monkeypatch):
    from app.services.runtime_settings import RuntimeModelSettings
    from app.services.linear_parameters import LinearParameters
    params=LinearParameters.defaults().model_copy(update={'generation_temperature':0.3,'generation_max_tokens':2048,'generation_timeout':75})
    monkeypatch.setattr(kg,'get_runtime_model_settings',lambda:RuntimeModelSettings(linear=params))
    service=kg.KGLinearService()
    monkeypatch.setattr(kg,'get_runtime_model_settings',lambda:RuntimeModelSettings())
    await service.initial(INIT)
    kwargs=providers.await_args.kwargs
    assert kwargs['temperature']==0.3 and kwargs['max_tokens']==2048 and kwargs['timeout']==75
    assert service.calls[0]['effective_settings']['generation_timeout']==75


def test_project_can_configure_before_start_without_becoming_initialized(client,providers):
    saved=client.post('/api/inputs/linear/projects',json={'name':'运行设置','initialization':INIT})
    pid=saved.json()['id']
    result=client.put(f'/api/projects/{pid}/linear/config',json={'max_branches_per_step':1,'search_budget':2,'max_total_steps':2})
    assert result.status_code==200,result.text
    status=client.get(f'/api/projects/{pid}/linear/status').json()
    assert not status['is_initialized'] and status['config']['search_budget']==2
    result=client.post(f'/api/projects/{pid}/linear/start')
    assert result.status_code==200,result.text
    status=client.get(f'/api/projects/{pid}/linear/status').json()
    assert status['is_initialized'] and status['config']['max_branches_per_step']==1
