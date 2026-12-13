"""Recorder controls: actual routes, mock providers, nesting and unmodified input."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from app.models.linear_initialization import Initialization
from app.services.llm_service import LLMService, LLMResponse
from scripts.validate_linear_reasoning import run
from tests.unit.test_kg_linear_flow import INIT, generation


def test_recorder_runs_routes_preserves_input_and_records_nested_calls(tmp_path,monkeypatch):
    initial,first=generation()
    outputs=[initial,first,{'choice':'accept'},{'choice':'accept'},{'choice':'accept'}]
    mock=AsyncMock(side_effect=[LLMResponse(content=json.dumps(o),parsed_json=o,success=True,model='mock',reported_cost_usd=None) for o in outputs])
    monkeypatch.setattr(LLMService,'generate',mock)
    initialization=Initialization.model_validate(INIT).model_dump(mode='json')
    seed=tmp_path/'seed.json'
    seed.write_text(json.dumps(dict(recorded_at='2026-10-07',prompt_version='fixture',steps=[dict(path='/initialize',status=200,output={'initialization':initialization})])))
    trace=run(SimpleNamespace(seed=seed,output=tmp_path/'trace.json'))
    assert trace['status']=='completed'
    assert trace['initialization_unchanged'] is True
    assert trace['initialization']==initialization
    assert trace['snapshots'][-1]['current_step']==1
    basis_events=[e for e in trace['events'] if e['node_id']=='A']
    step_inputs=[e for e in trace['events'] if e['node_id']=='I']
    assert len(basis_events)==1
    assert len(step_inputs)==1
    starting=next(e for e in trace['events'] if e['node_id']=='V')
    assert starting['graph_state_saved'] is False
    assert len(starting['graph_state']['nodes'])==1
    assert starting['graph_state']['edges']==[]
    assert starting['graph_state']['nodes'][0]['id']==trace['snapshots'][0]['nodes'][0]['id']
    for e in step_inputs:
        for field,value in basis_events[0]['output'].items():
            assert e['output'][field]==value
        assert {'initial_node','confirmed_events','resolved_events','step_window','max_candidates'} <= e['output'].keys()
        following=trace['events'][trace['events'].index(e)+1]
        assert following['node_id']=='D'
        assert following['input']['payload']==e['output']
    assert step_inputs[0]['output']['confirmed_events']==[]
    for snapshot in trace['snapshots']:
        root=next(n for n in snapshot['nodes'] if n['node_type']=='initial')
        assert root['extra_data']['reasoning_basis']==basis_events[0]['output']
    assert len(trace['model_calls'])==5
    assert all(c['output']['reported_cost_usd'] is None for c in trace['model_calls'])
    events={e['id']:e for e in trace['events']}
    for e in events.values():
        assert e['started_at']<=e['finished_at']
        if e['parent_id']:
            parent=events[e['parent_id']]
            assert parent['started_at']<=e['started_at']<=e['finished_at']<=parent['finished_at']
    assert not any(e['node_id'] in ('G','R','H') for e in events.values())
    # Old snapshots preserve unresolved predictions; no retroactive overwrite.
    assert all(n['reality_status']=='pending' for n in trace['versions'][0]['snapshot']['nodes'][1:])
