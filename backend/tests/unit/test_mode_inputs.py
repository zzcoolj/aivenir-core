"""Both inputs are performed independently, and all models and search calls are replaced by test responses."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from app.routers import end_state_inputs
from app.services.llm_service import LLMResponse

MODES = [(end_state_inputs, '/api/inputs/end-state')]


def mock_model(monkeypatch, module, data, success=True):
    generate = AsyncMock(return_value=LLMResponse(content='mock', parsed_json=data, success=success))
    monkeypatch.setattr(module, 'get_llm_service', lambda: SimpleNamespace(generate=generate))
    return generate


@pytest.mark.parametrize('module,base', MODES)
def test_mode_chat_preserves_history_and_llm_progress(client, monkeypatch, module, base):
    generate = mock_model(monkeypatch, module, {
        'ai_message': '请补充', 'completeness_score': 0.4, 'missing_info': ['参与方'],
        'ready_for_extraction': False,
    })
    response = client.post(base+'/chat', json={'message': '后者', 'conversation_history': [
        {'role': 'user', 'content': '发布'}, {'role': 'assistant', 'content': '企业还是个人？'},
    ]})
    assert response.status_code == 200
    assert response.json() == {'ai_message': '请补充', 'completeness_score': 0.4,
                               'missing_info': ['参与方'], 'ready_for_extraction': False}
    prompt = generate.await_args.args[0]
    assert '**User**: 发布' in prompt and '**AI**: 企业还是个人？' in prompt and '后者' in prompt
    assert 'collected_info' not in prompt


@pytest.mark.parametrize('module,base', MODES)
def test_mode_extraction_preserves_messages_and_normalizes_input(client, monkeypatch, module, base):
    raw = {'project_name': {'value': '发布', 'english': 'Launch'},
           'project_background': {'current_status': '准备', 'objectives': ['反馈']},
           'stakeholders': [{'name': '我', 'leverage': {'value': 7},
                             'resistance': {'value': 2}, 'relationship': {'value': 10}}]}
    generate = mock_model(monkeypatch, module, raw)
    messages = [{'role': 'user', 'content': '发布'}, {'role': 'assistant', 'content': '哪个？'},
                {'role': 'user', 'content': '后者'}]
    response = client.post(base+'/extract', json={'messages': messages, 'force_extract': True})
    assert response.status_code == 200
    data = response.json()
    assert data['name'] == '发布' and data['name_english'] == 'Launch'
    assert data['context'] == '**Current status**: 准备\n\n**Objectives**: 反馈'
    assert data['stakeholders'][0]['leverage'] == 7 and data['raw_extraction'] == raw
    prompt = generate.await_args.args[0]
    start = prompt.index('# Ordered conversation\n')+len('# Ordered conversation\n')
    assert json.JSONDecoder().raw_decode(prompt[start:].lstrip())[0] == messages


@pytest.mark.parametrize('module,base', MODES)
@pytest.mark.parametrize('messages', [[], [{'role':'assistant','content':'hello'}],
                                      [{'role':'user','content':'   '}], [{'role':'system','content':'hello'}]])
def test_mode_invalid_input_never_calls_model(client, monkeypatch, module, base, messages):
    generate = mock_model(monkeypatch, module, {})
    assert client.post(base+'/extract', json={'messages':messages}).status_code == 422
    generate.assert_not_awaited()


@pytest.mark.parametrize('module,base', MODES)
@pytest.mark.parametrize('path', ['/chat', '/extract'])
def test_mode_model_failure_has_no_summary_or_draft(client, monkeypatch, module, base, path):
    mock_model(monkeypatch, module, None, success=False)
    payload = {'message':'发布'} if path=='/chat' else {'messages':[{'role':'user','content':'发布'}]}
    response = client.post(base+path,json=payload)
    assert response.status_code == 200
    data=response.json()
    assert 'collected_info' not in data
    if path=='/extract': assert data['success'] is False and data['name']==''
    else: assert data['ready_for_extraction'] is False and data['missing_info']
