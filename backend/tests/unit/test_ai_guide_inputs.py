"""The extraction interface is maintained by the same name as the project input; all external models use test responses."""

from copy import deepcopy
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.routers import ai_guide, demo
from app.services.llm_service import LLMResponse


@pytest.fixture
def raw_extraction():
    return {
        "project_name": {"value": "发布准备", "english": "Launch Readiness"},
        "project_background": {
            "current_status": "准备发布",
            "core_conflict": "时间有限",
            "technical_analysis": "只有一位维护者",
            "objectives": ["完成发布", "收集反馈"],
            "region": {"value": "France", "inferred": True, "confidence": 0.8},
            "core_dynamics": "公开发布",
            "key_metrics": ["下载量"],
            "time_horizon": "一个月",
        },
        "stakeholders": [{
            "name": "维护者",
            "leverage": {"value": 7, "explanation": "负责发布"},
            "resistance": {"value": 2, "explanation": "时间限制"},
            "relationship": {"value": 10, "explanation": "本人"},
            "hidden_agenda": "希望获得反馈",
            "role": "维护者",
        }],
        "extraction_confidence": 0.8,
        "warnings": ["尚未核实"],
        "data_sources": ["用户描述"],
    }


ENDPOINTS = [
    ("/api/ai-guide/extract", {"messages": [{"role": "user", "content": "准备发布开源项目，希望收集反馈"}], "force_extract": True}),
    ("/api/ai-guide/public-extract", {"topic": "开源项目发布", "collected_info": {}, "search_results": []}),
]


def mock_extraction(monkeypatch, raw):
    generate = AsyncMock(return_value=LLMResponse(content="mock", parsed_json=deepcopy(raw)))
    monkeypatch.setattr(ai_guide, "get_llm_service", lambda: SimpleNamespace(generate=generate))
    return generate


@pytest.mark.parametrize("endpoint,payload", ENDPOINTS)
def test_extract_returns_canonical_text_fields_and_preserves_raw_result(
    client, monkeypatch, raw_extraction, endpoint, payload,
):
    generate = mock_extraction(monkeypatch, raw_extraction)
    response = client.post(endpoint, json=payload)
    assert response.status_code == 200
    result = response.json()
    assert result["success"] is True
    assert result["name"] == "发布准备"
    assert result["name_english"] == "Launch Readiness"
    expected = (
        "**Current status**: 准备发布\n\n**Core conflict**: 时间有限\n\n"
        "**Analysis**: 只有一位维护者\n\n**Objectives**: 完成发布, 收集反馈"
        if endpoint.endswith("/extract") else
        "**Current status**: 准备发布\n\n**Core dynamics**: 公开发布\n\n"
        "**Key metrics**: 下载量\n\n**Tracking period**: 一个月\n\n**Outcomes to track**: 完成发布, 收集反馈"
    )
    assert result["context"] == expected
    assert result["raw_extraction"] == raw_extraction
    assert result["stakeholders"][0]["leverage"] == 7
    assert result["stakeholders"][0]["leverage_explanation"] == "负责发布"
    assert result["warnings"] == ["尚未核实"]
    assert {"project_name", "project_name_english", "project_background"}.isdisjoint(result)
    generate.assert_awaited_once()


@pytest.mark.parametrize("endpoint,payload", ENDPOINTS)
def test_scalar_name_remains_supported(client, monkeypatch, raw_extraction, endpoint, payload):
    raw_extraction["project_name"] = "直接名称"
    mock_extraction(monkeypatch, raw_extraction)
    result = client.post(endpoint, json=payload).json()
    assert result["name"] == "直接名称"
    assert result["name_english"] is None


@pytest.mark.parametrize("endpoint,payload", ENDPOINTS)
def test_failed_extraction_uses_the_same_response_contract(client, monkeypatch, endpoint, payload):
    generate = AsyncMock(return_value=LLMResponse(content="", success=False, error="mock failure"))
    monkeypatch.setattr(ai_guide, "get_llm_service", lambda: SimpleNamespace(generate=generate))
    response = client.post(endpoint, json=payload)
    assert response.status_code == 200
    result = response.json()
    assert result["success"] is False
    assert result["name"] == result["context"] == ""
    assert result["raw_extraction"] is None
    assert "mock failure" in result["warnings"][0]
    assert {"project_name", "project_background"}.isdisjoint(result)


@pytest.mark.parametrize("mode", ["end_state_first", "linear"])
def test_normalized_extraction_can_be_saved_without_renaming_fields(
    client, monkeypatch, raw_extraction, mode,
):
    mock_extraction(monkeypatch, raw_extraction)
    draft = client.post(ENDPOINTS[0][0], json=ENDPOINTS[0][1]).json()
    payload = {key: draft[key] for key in ("name", "context", "stakeholders")}
    payload["reasoning_mode"] = mode
    created = client.post("/api/projects", json=payload)
    assert created.status_code == 201
    project = client.get(f"/api/projects/{created.json()['id']}").json()
    assert project["name"] == draft["name"]
    assert project["context"] == draft["context"]
    assert project["reasoning_mode"] == mode
    actor = project["stakeholders"][0]
    assert actor["name"] == "维护者"
    assert (actor["leverage"], actor["resistance"], actor["relationship"]) == (7, 2, 10)
    assert actor["hidden_agenda"] == "希望获得反馈"


def test_demo_keeps_its_separate_extraction_contract(client, monkeypatch, raw_extraction, test_db):
    generate = mock_extraction(monkeypatch, raw_extraction)
    monkeypatch.setattr(demo, "get_demo_llm_service", lambda: SimpleNamespace(generate=generate))
    response = client.post("/api/demo/extract", json={"user_context": "准备发布开源项目，希望收集反馈", "force_extract": True})
    assert response.status_code == 200
    result = response.json()
    assert result["project_name"] == "发布准备"
    assert result["project_name_english"] == "Launch Readiness"
    assert "**Objectives**: 完成发布, 收集反馈" in result["project_background"]
    assert "name" not in result and "context" not in result
    from app.db.models import Project
    assert test_db.query(Project).count() == 0


def test_openapi_documents_new_fields_for_both_main_extraction_endpoints(client):
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    for schema in ("ExtractResponse", "PublicInfoExtractResponse"):
        fields = schemas[schema]["properties"]
        assert fields["name"]["type"] == fields["context"]["type"] == "string"
        assert "name_english" in fields and "raw_extraction" in fields
        assert {"project_name", "project_name_english", "project_background"}.isdisjoint(fields)


def test_extraction_prompt_retains_roles_order_and_short_contextual_answers(
    client, monkeypatch, raw_extraction,
):
    messages = [
        {"role": "assistant", "content": "你指 A 公司还是 B 公司？"},
        {"role": "user", "content": "后者"},
        {"role": "assistant", "content": "假设预算十万元，这只是待确认假设。"},
        {"role": "user", "content": "不对，预算还没确定。"},
    ]
    generate = mock_extraction(monkeypatch, raw_extraction)
    response = client.post("/api/ai-guide/extract", json={"messages": messages, "force_extract": True})
    assert response.status_code == 200
    prompt = generate.await_args.args[0]
    start = prompt.index("# Ordered conversation\n") + len("# Ordered conversation\n")
    assert json.JSONDecoder().raw_decode(prompt[start:].lstrip())[0] == messages
    assert "Keep assistant assumptions separate." in prompt
    assert "Prefer explicit user statements and corrections." in prompt


@pytest.mark.parametrize("messages", [
    [],
    [{"role": "assistant", "content": "尚无用户消息"}],
    [{"role": "user", "content": "   "}],
    [{"role": "system", "content": "不应被当作用户或AI消息"}],
    [{"role": "user", "content": ""}],
])
def test_invalid_extraction_messages_do_not_call_llm(client, monkeypatch, messages):
    generate = mock_extraction(monkeypatch, {})
    response = client.post("/api/ai-guide/extract", json={"messages": messages})
    assert response.status_code == 422
    generate.assert_not_awaited()


@pytest.mark.parametrize("request_topic,model_topic,expected_query,expected_topic", [
    (None, "Company B release", "Track Company B", "Company B release"),
    ("Company A release", "Company B release", "Company A release", "Company B release"),
    (None, None, "Track Company B", "Track Company B"),
    ("Company A release", None, "Company A release", "Company A release"),
])
def test_public_topic_is_used_before_llm_refinement_and_has_a_query_fallback(
    client, monkeypatch, request_topic, model_topic, expected_query, expected_topic,
):
    search = AsyncMock(return_value=SimpleNamespace(search_results=[]))
    monkeypatch.setattr(ai_guide, "get_search_service", lambda: SimpleNamespace(search_and_analyze=search))
    mock_extraction(monkeypatch, {
        "ai_message": "主题已整理",
        "topic": model_topic,
        "completeness_score": 0.8,
    })
    response = client.post("/api/ai-guide/public-chat", json={
        "message": "Track Company B", "topic": request_topic,
    })
    assert response.status_code == 200
    assert search.await_args.kwargs["query"] == expected_query
    assert response.json()["topic"] == expected_topic


@pytest.mark.parametrize("public", [False, True])
def test_main_chat_history_and_progress_without_summary(client, monkeypatch, public):
    if public:
        search = AsyncMock(return_value=SimpleNamespace(search_results=[]))
        monkeypatch.setattr(ai_guide, "get_search_service", lambda: SimpleNamespace(search_and_analyze=search))
    generate = mock_extraction(monkeypatch, {
        "ai_message": "请确认", "completeness_score": 0.4, "missing_info": ["参与方"],
        "ready_for_extraction": False, "topic": "发布",
        "collected_info_update": {"current_status": "旧输出"},
    })
    result = client.post("/api/ai-guide/public-chat" if public else "/api/ai-guide/chat", json={
        "message": "后者", "conversation_history": [
            {"role": "user", "content": "考虑发布"},
            {"role": "assistant", "content": "企业还是个人？"},
        ], "collected_info": {"current_status": "旧摘要标记"},
    })
    assert result.status_code == 200
    assert result.json()["completeness_score"] == 0.4
    assert result.json()["missing_info"] == ["参与方"]
    assert "collected_info" not in result.json()
    prompt = generate.await_args.args[0]
    assert "**User**: 考虑发布" in prompt and "**AI**: 企业还是个人？" in prompt
    assert "后者" in prompt and "旧摘要标记" not in prompt and "collected_info" not in prompt


@pytest.mark.parametrize("is_demo", [False, True])
@pytest.mark.parametrize("failure", [False, True])
def test_demo_chat_keeps_legacy_contract(client, monkeypatch, is_demo, failure):
    generate = AsyncMock(return_value=LLMResponse(content="mock", success=not failure, parsed_json={
        "ai_message": "请补充", "collected_info_update": {"objectives": ["反馈"]},
        "completeness_score": 0.6, "missing_info": ["角色"],
    } if not failure else None))
    monkeypatch.setattr(ai_guide, "get_demo_llm_service", lambda: SimpleNamespace(generate=generate))
    monkeypatch.setattr(ai_guide, "get_llm_service", lambda: SimpleNamespace(generate=generate))
    result = client.post("/api/ai-guide/chat", headers={"X-Aivenir-Demo": "1"} if is_demo else {}, json={
        "message": "发布", "collected_info": {"current_status": "Demo摘要标记"},
        "system_prefix": "Demo前缀标记\n",
    })
    assert result.status_code == 200
    data = result.json()
    prompt = generate.await_args.args[0]
    assert ("Demo摘要标记" in prompt) is is_demo
    assert prompt.startswith("Demo前缀标记") is is_demo
    if is_demo:
        assert data["collected_info"]["current_status"] == "Demo摘要标记"
        if not failure:
            assert data["collected_info"]["objectives"] == ["反馈"]
    else:
        assert "collected_info" not in data
    assert generate.await_args.kwargs["max_tokens"] == (1024 if is_demo else 4096)


def test_main_chat_schemas_have_no_summary(client):
    document = client.get("/openapi.json").json()
    schemas = document["components"]["schemas"]
    for path in ["/api/ai-guide/chat", "/api/ai-guide/public-chat", "/api/inputs/end-state/chat"]:
        operation = document["paths"][path]["post"]
        refs = [operation["requestBody"]["content"]["application/json"]["schema"]["$ref"],
                operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]]
        for ref in refs:
            assert "collected_info" not in schemas[ref.split("/")[-1]]["properties"]


def test_invalid_demo_summary_is_a_validation_error(client, monkeypatch):
    generate = mock_extraction(monkeypatch, {})
    response = client.post("/api/ai-guide/chat", headers={"X-Aivenir-Demo": "1"}, json={
        "message": "发布", "collected_info": "not an object",
    })
    assert response.status_code == 422
    generate.assert_not_awaited()
