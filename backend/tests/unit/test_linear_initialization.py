"""Offline contracts: mandatory search, ontology/evidence validation and persistence."""
from types import SimpleNamespace
from unittest.mock import AsyncMock
import copy
import pytest
from app.routers import linear_inputs as route
from app.services.llm_service import LLMResponse

BASE = '/api/inputs/linear'
BRIEF = {'question':'项目能否按期发布？','scope':{'include':'发布流程','exclude':''}, 'as_of':'2026-10-07',
         'horizon':'2026-11-07', 'step_scale':'一周'}
BACKGROUND = '维护者有发布权限，发布前必须通过审查。'
CONTENT = {'name':'发布进展', 'nodes':[
  {'id':'a','type':'Actor','label':'维护者','description':'负责发布','evidence_ids':['U1']},
  {'id':'c','type':'Capability','label':'发布权限','description':'能够发布','evidence_ids':['U1']},
  {'id':'r','type':'Constraint','label':'审查要求','description':'须先审查','evidence_ids':['E1']},
  {'id':'f','type':'Fact','label':'材料称版本已提交审查','evidence_ids':['E1'],'valid_date':None}],
 'edges':[{'source':'a','type':'has_capability','target':'c','evidence_ids':['U1']},
          {'source':'a','type':'constrained_by','target':'r','evidence_ids':['E1']},
          {'source':'f','type':'about','target':'a','evidence_ids':['E1']}],
 'uncertainties':['审查日期未知']}

@pytest.fixture
def services(monkeypatch):
    generate=AsyncMock(return_value=LLMResponse(content='',parsed_json=copy.deepcopy(CONTENT),success=True))
    search=AsyncMock(return_value=SimpleNamespace(success=True,search_results=[SimpleNamespace(
        title='发布规则',snippet='等待审查 '+ 'x'*2000,url='https://example.test/rule',published_date='2026-10-01')]))
    monkeypatch.setattr(route,'get_llm_service',lambda:SimpleNamespace(generate=generate))
    monkeypatch.setattr(route,'get_search_service',lambda:SimpleNamespace(search_and_analyze_time_bounded=search))
    monkeypatch.setattr(route,'get_initialization_judge',lambda:SimpleNamespace(model='unit-reviewer',generate=AsyncMock()))
    # Route/persistence contracts isolate the pipeline; source audits are tested separately.
    class FakePipeline:
        def __init__(self, generate, read): self.generate=generate
        async def run(self, brief, evidence):
            from app.services.linear_initialization_pipeline import PipelineOutput
            content=await self.generate('extract',str(brief.model_dump())+str([e.model_dump() for e in evidence]))
            return PipelineOutput(**content,evidence=evidence)
    monkeypatch.setattr(route,'InitializationPipeline',FakePipeline)
    return SimpleNamespace(generate=generate,search=search)


def initialize(client):
    return client.post(BASE+'/initialize',json={'background':BACKGROUND, 'brief':BRIEF})


@pytest.mark.parametrize('exclude', ['', '用户增长'])
def test_form_accepts_included_scope_and_optional_exclusions(client,services,exclude):
    brief=copy.deepcopy(BRIEF);brief['scope']['exclude']=exclude
    response=client.post(BASE+'/initialize',json={'background':BACKGROUND,'brief':brief})
    assert response.status_code==200 and response.json()['initialization']['brief']['scope']==brief['scope']


@pytest.mark.parametrize('scope', [{'include':'','exclude':''}, {'include':'发布流程'}, {'exclude':''}, '发布流程'])
def test_form_rejects_incomplete_scope_before_calls(client,services,scope):
    brief=copy.deepcopy(BRIEF);brief['scope']=scope
    response=client.post(BASE+'/initialize',json={'background':BACKGROUND,'brief':brief})
    assert response.status_code==422
    services.search.assert_not_awaited();services.generate.assert_not_awaited()


def test_excluded_scope_is_not_a_positive_search_term(client,services):
    brief=copy.deepcopy(BRIEF);brief['scope']['exclude']='用户增长'
    response=client.post(BASE+'/initialize',json={'background':BACKGROUND,'brief':brief})
    assert response.status_code==200 and response.json()['initialization']['brief']['scope']==brief['scope']
    assert '用户增长' not in services.search.await_args.kwargs['query']
    assert '用户增长' in services.generate.await_args.args[0]


def test_confirmed_brief_searches_once_and_saves_sources_inside_kg(client,services):
    r=initialize(client)
    assert r.status_code==200
    draft=r.json(); data=draft['initialization']
    services.search.assert_awaited_once();services.generate.assert_awaited_once()
    assert '{' not in services.search.await_args.kwargs['query']
    assert data['brief']==BRIEF
    assert len(data['knowledge_graph']['nodes'][-1]['content'])>1000
    assert data['knowledge_graph']['nodes'][-1]['published_date']=='2026-10-01'
    assert data['knowledge_graph']['edges'][0]['target']=='c'
    assert 'E1' in services.generate.await_args.args[0]
    saved=client.post(BASE+'/projects',json=draft)
    assert saved.status_code==201
    detail=client.get('/api/projects/'+saved.json()['id']).json()
    assert detail['linear_input']==data and detail['stakeholders']==[]
    assert 'https://example.test/rule' not in detail['context']
    assert 'x'*100 not in detail['context'] and '审查日期未知' in detail['context']
    assert '发布权限' in detail['context']
    assert set(data)=={'brief','knowledge_graph','uncertainties'}
    assert data['uncertainties'][0]['id']=='g1' and data['uncertainties'][0]['question']=='审查日期未知'
    assert data['uncertainties'][0]['status']=='open'
    assert any(n['type']=='Fact' for n in data['knowledge_graph']['nodes'])


def test_sources_are_deduplicated_before_first_five_are_selected(client,services):
    urls=['https://www.bbc.com/zhongwen/articles/example/simp',
          'https://www.bbc.com/zhongwen/articles/example/trad',
          'https://example.test/story?id=1&utm_source=test',
          'https://example.test/story?id=1#section',
          'https://example.test/story?id=2', 'https://example.test/third',
          'https://example.test/fourth', 'https://example.test/fifth']
    services.search.return_value=SimpleNamespace(success=True,search_results=[
        SimpleNamespace(title=f'材料{i}',url=url,snippet=f'内容{i}',published_date='2026-10-01')
        for i,url in enumerate(urls)])
    response=initialize(client)
    assert response.status_code==200
    evidence=[n for n in response.json()['initialization']['knowledge_graph']['nodes']
              if n['type']=='Evidence' and n['kind']=='search']
    assert [n['url'] for n in evidence]==[urls[i] for i in [0,2,4,5,6]]
    assert [n['id'] for n in evidence]==['E1','E2','E3','E4','E5']
    services.search.assert_awaited_once()


def test_date_filter_does_not_let_future_duplicate_hide_eligible_source():
    from datetime import date
    from app.services.linear_input_sources import select_initialization_sources
    results=[SimpleNamespace(url='https://example.test/a',published_date=day)
             for day in ['2026-10-08','2026-10-01','2026-10-01']]
    assert select_initialization_sources(results,date(2026,10,7))==[results[1]]


@pytest.mark.parametrize('bad', ['reference','edge','duplicate','score'])
def test_invalid_ontology_or_invented_reference_stops_draft(client,services,bad):
    data=copy.deepcopy(CONTENT)
    if bad=='reference': data['nodes'][-1]['evidence_ids']=['E99']
    if bad=='edge': data['edges'][0]['target']='a'
    if bad=='duplicate': data['nodes'][1]['id']='a'
    if bad=='score': data['nodes'][0]['leverage']=5
    services.generate.return_value=LLMResponse(content='',parsed_json=data,success=True)
    assert initialize(client).status_code==502


def test_search_failure_stops_before_model(client,services):
    services.search.return_value=SimpleNamespace(success=False)
    assert initialize(client).status_code==503
    services.generate.assert_not_awaited()


def test_empty_search_success_preserves_unknowns_without_fabricated_graph(client,services):
    services.search.return_value=SimpleNamespace(success=True,search_results=[])
    services.generate.return_value=LLMResponse(content='',parsed_json={'name':'待核实','nodes':[], 'edges':[],'uncertainties':['没有找到材料']},success=True)
    r=initialize(client)
    assert r.status_code==200 and len(r.json()['initialization']['knowledge_graph']['nodes'])==1
    assert all(n['type']=='Evidence' for n in r.json()['initialization']['knowledge_graph']['nodes'])


@pytest.mark.parametrize('payload', [
    {'brief':dict(BRIEF,as_of='invalid')},
    {'brief':dict(BRIEF,step_scale='')},
    {'brief':dict(BRIEF,step_scale='每小时')},
    {'brief':dict(BRIEF,horizon='2026-10-06')},
    {'brief':dict(BRIEF,horizon='2026-10-07')},
    {'brief':dict(BRIEF,horizon='未来一个月')},
    {'brief':dict(BRIEF,question=' ')},
    {'brief':BRIEF,'messages':[]},
])
def test_invalid_inputs_never_call_external_services(client,services,payload):
    assert client.post(BASE+'/initialize',json=payload).status_code==422
    services.search.assert_not_awaited();services.generate.assert_not_awaited()


def test_linear_input_contract_has_only_initialize_and_save(client):
    paths=client.get('/openapi.json').json()['paths']
    assert {path for path in paths if path.startswith('/api/inputs/linear/')}=={BASE+'/initialize',BASE+'/projects'}


def test_search_respects_start_date_and_excludes_future_or_undated_material(client,services):
    services.search.return_value=SimpleNamespace(success=True,search_results=[
        SimpleNamespace(title='未来',snippet='之后才发生',url='https://example.test/future',published_date='2026-10-08'),
        SimpleNamespace(title='未知日期',snippet='无法定时',url='https://example.test/unknown',published_date=None)])
    services.generate.return_value=LLMResponse(content='',parsed_json={'name':'待核实','nodes':[], 'edges':[],'uncertainties':['缺少起点前资料']},success=True)
    r=initialize(client)
    assert r.status_code==200 and all(e['kind']=='user' for e in r.json()['initialization']['knowledge_graph']['nodes'])
    assert services.search.await_args.kwargs['time_window_end']=='2026-10-08'


def test_forecast_uses_actor_names_without_scores_or_capability_nodes(client,services,test_db,monkeypatch):
    import json
    from app.db import models
    from app.routers import forecast
    r=initialize(client);saved=client.post(BASE+'/projects',json=r.json())
    project=test_db.query(models.Project).filter_by(id=saved.json()['id']).one()
    version=models.GraphVersion(project_id=project.id,tree_id='t',tree_number=1,version_number=1,
        source='simulation',snapshot_data=json.dumps({'nodes':[{'id':'n','label':'起点'}],'edges':[]}))
    test_db.add(version);test_db.add(models.LinearSimulationConfig(project_id=project.id,current_frontier='[]'))
    test_db.flush();project.current_version_id=version.id;test_db.commit()
    generate=AsyncMock(return_value=SimpleNamespace(success=True,scenarios=[],analysis_summary='summary',
        tokens_used=0,forecast_id='f',methodology_note='test',cost_usd=0.0))
    monkeypatch.setattr(forecast,'get_forecast_service',lambda:SimpleNamespace(generate_forecast=generate))
    response=client.post(f'/api/projects/{project.id}/linear/forecast',json={})
    assert response.status_code==200
    assert generate.await_args.kwargs['stakeholders']==[{'name':'维护者'}]


@pytest.mark.parametrize('change', ['fact_future', 'source_future', 'source_unknown', 'source_collision', 'source_spoof', 'duplicate_edge'])
def test_new_kg_contract_rejects_invalid_data(client, services, change):
    draft = initialize(client).json()
    graph = draft['initialization']['knowledge_graph']
    if change == 'fact_future': graph['nodes'][3]['valid_date'] = '2026-10-08'
    if change == 'source_future': graph['nodes'][-1]['published_date'] = '2026-10-08'
    if change == 'source_unknown': graph['nodes'][-1]['published_date'] = None
    if change == 'source_collision': graph['nodes'][0]['id'] = 'E1'
    if change == 'source_spoof': graph['nodes'][0]['evidence_ids'] = ['a']
    if change == 'duplicate_edge': graph['edges'].append(graph['edges'][0])
    assert client.post(BASE + '/projects', json=draft).status_code == 422


def test_model_cannot_replace_evidence_nodes(client, services):
    content = copy.deepcopy(CONTENT)
    content['nodes'].append({'id': 'E1', 'type': 'Evidence', 'label': 'made up', 'kind': 'search', 'content': 'fake'})
    services.generate.return_value = LLMResponse(content='', parsed_json=content, success=True)
    assert initialize(client).status_code == 502


def test_uncertainty_ids_and_resolutions_survive_normalization():
    from app.models.linear_initialization import normalize_uncertainties
    from app.services.linear_kg_service import metadata
    items=[dict(id='g7',question='审批是否通过？',status='resolved',resolution={'reason':'公告支持','quotes':[]})]
    assert normalize_uncertainties(items)==items
    stored={'uncertainties':items,'reasoning_basis':{'uncertainties':items}}
    current=metadata(stored)
    assert current['uncertainties']==items and current['reasoning_basis']['uncertainties']==items
    assert current==stored and current is not stored
    with pytest.raises(ValueError,match='Duplicate uncertainty'):
        normalize_uncertainties(items*2)


def test_initialization_uses_effective_settings(client,services,monkeypatch):
    from app.services.runtime_settings import RuntimeModelSettings
    from app.services.linear_parameters import LinearParameters
    params=LinearParameters.defaults().model_copy(update={'search_results':7,'selected_sources':2,'pipeline_max_tokens':2048,'pipeline_timeout':30,'extraction_temperature':0.1})
    monkeypatch.setattr(route,'get_runtime_model_settings',lambda:RuntimeModelSettings(linear=params))
    services.search.return_value.search_results=[SimpleNamespace(title=f'Source{i}',snippet='等待审查',url=f'https://example.test/{i}',published_date='2026-10-01') for i in range(4)]
    result=initialize(client)
    assert result.status_code==200,result.text
    assert services.search.await_args.kwargs['max_results']==7
    assert len([n for n in result.json()['initialization']['knowledge_graph']['nodes'] if n['type']=='Evidence' and n['kind']=='search'])==2
    kwargs=services.generate.await_args.kwargs
    assert kwargs['timeout']==30 and kwargs['max_tokens']==2048 and kwargs['temperature']==0.1


def test_optional_background_is_not_an_empty_evidence_source(client,services):
    services.generate.return_value=LLMResponse(content='',parsed_json={'name':'待核实','nodes':[], 'edges':[], 'uncertainties':[]},success=True)
    for payload in [{'brief':BRIEF}, {'brief':BRIEF,'background':'  '}]:
        response=client.post(BASE+'/initialize',json=payload)
        assert response.status_code==200,response.text
        nodes=response.json()['initialization']['knowledge_graph']['nodes']
        assert [n['id'] for n in nodes]==['E1']
    assert 'U1' not in services.generate.await_args.args[0]


def test_no_sources_and_no_background_can_keep_only_explicit_gaps(client,services):
    services.search.return_value=SimpleNamespace(success=True,search_results=[])
    services.generate.return_value=LLMResponse(content='',parsed_json={'name':'缺少材料','nodes':[], 'edges':[], 'uncertainties':['缺少起点事实']},success=True)
    response=client.post(BASE+'/initialize',json={'brief':BRIEF})
    assert response.status_code==200,response.text
    assert response.json()['initialization']['knowledge_graph']=={'nodes':[],'edges':[]}
