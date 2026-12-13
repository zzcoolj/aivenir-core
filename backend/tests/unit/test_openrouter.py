"""Offline transport/adapter checks. Every model request uses MockTransport."""

import asyncio
import json

import httpx
import pytest

from app.config import get_llm_api_key, get_llm_model, settings, validate_settings
from app.config_llm import OpenRouterLimits
from app.services.llm_service import (
    LLMService,
    get_demo_llm_service,
    get_judgment_llm_service,
    get_llm_service,
    reset_llm_service,
    use_llm_service,
)
from app.services.openrouter_transport import OpenRouterTransport, RequestGuard
from app.services import runtime_settings
from app.services.search_service import SearchService


def completion(content='{"ok":true}', finish="stop", cost=0.01):
    return {
        "id": "mock-id",
        "model": "mock/resolved",
        "choices": [{"message": {"content": content}, "finish_reason": finish}],
        "usage": {
            "prompt_tokens": 10,
            "completion_tokens": 3,
            "total_tokens": 13,
            "cost": cost,
        },
    }


def service_for(handler, guard=None):
    service = LLMService(
        provider="openrouter",
        model="mock/generator",
        api_key="test-only",
        max_retries=3,
    )
    service._openrouter = OpenRouterTransport(
        "test-only", guard or RequestGuard(), httpx.MockTransport(handler)
    )
    return service


@pytest.mark.asyncio
async def test_generation_contract_and_cost():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        assert request.url.path == "/api/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-only"
        return httpx.Response(200, json=completion())

    service = service_for(handler)
    response = await service.generate(
        "Return JSON", expect_json=True, max_tokens=999999
    )
    assert response.success and response.parsed_json == {"ok": True}
    assert response.model == "mock/resolved" and response.request_id == "mock-id"
    assert service.get_metrics(response).estimated_cost_usd == 0.01
    assert response.total_tokens == 13
    assert seen[0]["max_tokens"] == OpenRouterLimits.MAX_OUTPUT_TOKENS
    assert seen[0]["response_format"] == {"type": "json_object"}
    assert seen[0]["provider"] == {"allow_fallbacks": True, "require_parameters": True}
    assert len(seen) == 1


@pytest.mark.asyncio
async def test_reasoning_configuration_is_opt_in():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=completion())

    service = service_for(handler)
    assert (await service.generate("JSON", expect_json=True)).success
    assert "reasoning" not in seen[0]

    assert (
        await service.generate(
            "JSON", expect_json=True, reasoning={"enabled": False}
        )
    ).success
    assert seen[1]["reasoning"] == {"enabled": False}


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [400, 401, 402, 429])
async def test_failures_do_not_retry_or_expose_body(status):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(
            status, json={"error": {"message": "secret prompt test-only"}}
        )

    response = await service_for(handler).generate("private input")
    assert not response.success and str(status) in response.error
    assert "secret" not in response.error and "test-only" not in response.error
    assert len(seen) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "content,finish",
    [
        ("[]", "stop"),
        ("not-json", "stop"),
        ('{"ok":true}', "length"),
        ("", "stop"),
        ("{}", "content_filter"),
    ],
)
async def test_invalid_or_incomplete_json_fails(content, finish):
    response = await service_for(
        lambda _: httpx.Response(200, json=completion(content, finish))
    ).generate("JSON", expect_json=True)
    assert not response.success
    assert response.reported_cost_usd == 0.01


@pytest.mark.asyncio
async def test_upstream_finish_error_retries_once(monkeypatch):
    monkeypatch.setattr(OpenRouterLimits, "TRANSIENT_RETRY_DELAY_SECONDS", 0)
    seen = []

    def handler(request):
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(200, json=completion("", "error"))
        return httpx.Response(200, json=completion())

    response = await service_for(handler).generate("test", expect_json=True)

    assert response.success
    assert len(seen) == 2


@pytest.mark.asyncio
async def test_timeout_retries_once_then_blocks_future_calls_as_cost_unknown(monkeypatch):
    monkeypatch.setattr(OpenRouterLimits, "TRANSIENT_RETRY_DELAY_SECONDS", 0)
    guard = RequestGuard()
    seen = []

    async def slow(request):
        seen.append(request)
        await asyncio.sleep(0.2)
        return httpx.Response(200, json=completion())

    service = service_for(slow, guard)
    first = await service.generate("test", timeout=0.01)
    second = await service.generate("test")
    assert not first.success and not second.success
    assert guard.cost_unknown and len(seen) == 2
    assert "timed out" in first.error


@pytest.mark.asyncio
async def test_timeout_retries_once_and_allows_the_workflow_to_continue(monkeypatch):
    monkeypatch.setattr(OpenRouterLimits, "TRANSIENT_RETRY_DELAY_SECONDS", 0)
    guard = RequestGuard()
    seen = []

    async def timeout_once(request):
        seen.append(request)
        if len(seen) == 1:
            await asyncio.sleep(0.2)
        return httpx.Response(200, json=completion())

    service = service_for(timeout_once, guard)
    response = await service.generate("test", timeout=0.01)
    later_response = await service.generate("next")

    assert response.success and later_response.success
    assert len(seen) == 3
    assert guard.uncertain_charge_events == 1
    assert not guard.cost_unknown


@pytest.mark.asyncio
async def test_transport_and_server_errors_retry_once(monkeypatch):
    monkeypatch.setattr(OpenRouterLimits, "TRANSIENT_RETRY_DELAY_SECONDS", 0)
    guard = RequestGuard()
    seen = []

    def connection_fails_once(request):
        seen.append(request)
        if len(seen) == 1:
            raise httpx.ConnectError("network unavailable", request=request)
        return httpx.Response(200, json=completion())

    assert (await service_for(connection_fails_once, guard).generate("test")).success
    assert len(seen) == 2

    http_seen = []
    response = await service_for(
        lambda request: http_seen.append(request) or httpx.Response(503),
        RequestGuard(),
    ).generate("test")
    assert not response.success and len(http_seen) == 2
    assert "HTTP 503" in response.error


@pytest.mark.asyncio
@pytest.mark.parametrize("cost", [None, -1, float("inf"), True])
async def test_missing_or_invalid_cost_is_never_treated_as_free(cost):
    guard = RequestGuard()
    # Mock JSON cannot encode infinity; transport record validation is checked directly.
    guard.record({"usage": {"cost": cost}})
    assert guard.cost_unknown
    service = service_for(lambda _: pytest.fail("Must not send"), guard)
    assert not (await service.generate("test")).success


@pytest.mark.asyncio
async def test_request_and_cost_limits_shared_across_adapters(monkeypatch):
    monkeypatch.setattr(OpenRouterLimits, "MAX_REQUESTS", 1)
    guard = RequestGuard()

    def handler(_):
        return httpx.Response(200, json=completion())

    assert (await service_for(handler, guard).generate("one")).success
    assert not (await service_for(handler, guard).generate("two")).success
    monkeypatch.setattr(OpenRouterLimits, "MAX_REQUESTS", 50)
    guard.reported_cost = OpenRouterLimits.MAX_REPORTED_COST_USD
    assert not (await service_for(handler, guard).generate("three")).success


@pytest.mark.asyncio
async def test_oversized_input_is_rejected_before_reservation(monkeypatch):
    monkeypatch.setattr(OpenRouterLimits, "MAX_INPUT_CHARS", 10)
    guard = RequestGuard()
    response = await service_for(
        lambda _: pytest.fail("Must not send"), guard
    ).generate("large input")
    assert not response.success and guard.requests == 0


@pytest.mark.asyncio
async def test_concurrency_limit(monkeypatch):
    monkeypatch.setattr(OpenRouterLimits, "MAX_CONCURRENCY", 1)
    guard = RequestGuard()
    active = 0
    peak = 0

    async def handler(request):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1
        return httpx.Response(200, json=completion())

    service = service_for(handler, guard)
    results = await asyncio.gather(*(service.generate("test") for _ in range(3)))
    assert all(r.success for r in results) and peak == 1


def test_explicit_provider_does_not_borrow_other_key(monkeypatch, tmp_path):
    monkeypatch.setattr(
        runtime_settings, "_RUNTIME_SETTINGS_PATH", tmp_path / ".runtime-settings.json"
    )
    monkeypatch.setattr(settings, "LLM_PROVIDER", "google")
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "router-test")
    monkeypatch.setattr(settings, "OPENROUTER_MODEL", "mock/model")
    assert get_llm_api_key("openrouter") == "router-test"
    assert get_llm_model("openrouter") == "mock/model"
    service = LLMService(provider="openrouter")
    assert service.api_key == "router-test" and service.model == "mock/model"


def test_demo_key_is_distinct_and_request_scoped(monkeypatch, tmp_path):
    monkeypatch.setattr(
        runtime_settings, "_RUNTIME_SETTINGS_PATH", tmp_path / ".runtime-settings.json"
    )
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "main-key")
    monkeypatch.setattr(settings, "DEMO_OPENROUTER_API_KEY", "demo-key")
    monkeypatch.setattr(settings, "OPENROUTER_MODEL", "mock/model")
    reset_llm_service()

    main_service = get_llm_service()
    demo_service = get_demo_llm_service()
    assert main_service.api_key == "main-key"
    assert demo_service.api_key == "demo-key"

    with use_llm_service(demo_service):
        assert get_llm_service() is demo_service
    assert get_llm_service() is main_service
    reset_llm_service()


def test_judgment_service_uses_its_own_runtime_model(monkeypatch):
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "main-key")
    monkeypatch.setattr(
        "app.services.llm_service.get_runtime_model_settings",
        lambda: runtime_settings.RuntimeModelSettings(
            generation_model="deepseek/deepseek-v4.1-flash",
            judgment_model="qwen/qwen3.5-35b-a3b",
        ),
    )
    reset_llm_service()

    generation_service = get_llm_service()
    judgment_service = get_judgment_llm_service()

    assert generation_service.model == "deepseek/deepseek-v4.1-flash"
    assert judgment_service.model == "qwen/qwen3.5-35b-a3b"
    assert generation_service is not judgment_service
    reset_llm_service()


def test_demo_key_must_be_configured(monkeypatch, tmp_path):
    monkeypatch.setattr(
        runtime_settings, "_RUNTIME_SETTINGS_PATH", tmp_path / ".runtime-settings.json"
    )
    monkeypatch.setattr(settings, "DEMO_OPENROUTER_API_KEY", "")
    monkeypatch.setattr(settings, "OPENROUTER_MODEL", "mock/model")
    reset_llm_service()
    with pytest.raises(ValueError, match="DEMO_OPENROUTER_API_KEY"):
        get_demo_llm_service()
    reset_llm_service()


def test_search_does_not_borrow_openrouter_key(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "router-test")
    monkeypatch.setattr(settings, "WEB_SEARCH_PROVIDER", "tavily")
    monkeypatch.setattr(settings, "TAVILY_API_KEY", "")
    with pytest.raises(ValueError, match="TAVILY_API_KEY"):
        SearchService()


def test_empty_configuration_fails_before_network(monkeypatch, tmp_path):
    monkeypatch.setattr(
        runtime_settings, "_RUNTIME_SETTINGS_PATH", tmp_path / ".runtime-settings.json"
    )
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(settings, "OPENROUTER_MODEL", "")
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "")
    assert any("OPENROUTER_MODEL" in x for x in validate_settings())
    with pytest.raises(ValueError, match="OPENROUTER_MODEL"):
        LLMService()
    with pytest.raises(ValueError, match="OPENROUTER_API_KEY"):
        LLMService(model="mock/model")
    with pytest.raises(ValueError, match="Decisions"):
        LLMService(model="typesafe/test-jev")


@pytest.mark.asyncio
async def test_review_schema_is_sent_to_supported_provider_without_changing_other_calls():
    from app.services.linear_initialization_pipeline import source_review_schema
    seen = []
    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=completion('{"decisions":[]}'))
    service = service_for(handler)
    schema = source_review_schema()
    response = await service.generate('Review', expect_json=True, response_schema=schema)
    assert response.success
    assert seen[0]['response_format'] == {'type':'json_schema','json_schema':{
        'name':'response','strict':True,'schema':schema}}
    assert seen[0]['provider']['require_parameters'] is True
    decision = schema['$defs']['Decision']
    assert set(decision['required']) == {'id','decision','reason'}
    assert decision['properties']['decision']['enum'] == ['accept','reject']
    assert decision['additionalProperties'] is False and schema['additionalProperties'] is False
    await service.generate('Ordinary JSON', expect_json=True)
    assert seen[1]['response_format'] == {'type':'json_object'}
