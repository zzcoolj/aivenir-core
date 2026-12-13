"""Tests for non-secret local model preferences."""

import json

import pytest
from starlette.requests import Request

from app.routers import settings as settings_router
from app.services import runtime_settings


def _request(host: str) -> Request:
    return Request({"type": "http", "client": (host, 8000), "headers": []})


def test_runtime_write_access_requires_debug_loopback(monkeypatch):
    monkeypatch.setattr(settings_router.settings, "DEBUG", True)
    assert settings_router._can_write_locally(_request("127.0.0.1")) is True
    assert settings_router._can_write_locally(_request("198.51.100.10")) is False

    monkeypatch.setattr(settings_router.settings, "DEBUG", False)
    assert settings_router._can_write_locally(_request("127.0.0.1")) is False


def test_saves_only_validated_non_secret_preferences(tmp_path, monkeypatch):
    settings_path = tmp_path / ".runtime-settings.json"
    monkeypatch.setattr(runtime_settings, "_RUNTIME_SETTINGS_PATH", settings_path)

    updated = runtime_settings.save_runtime_model_settings(
        runtime_settings.RuntimeModelSettingsUpdate(
            generation_model="openai/gpt-5",
            judgment_model="anthropic/claude-sonnet-4",
            jev_model="typesafe/jev-1",
            judgment_mode="compare",
        )
    )

    assert updated.generation_model == "openai/gpt-5"
    stored = json.loads(settings_path.read_text())
    assert stored["provider"] == "openrouter"
    assert "api_key" not in stored
    assert not (tmp_path / ".runtime-settings.tmp").exists()
    assert runtime_settings.get_runtime_model_settings().judgment_mode == "compare"


@pytest.mark.parametrize(
    "payload",
    [
        {"generation_model": "typesafe/jev-1"},
        {"judgment_model": "typesafe/jev-1"},
        {"generation_model": "openai/gpt-5", "judgment_mode": "jev"},
    ],
)
def test_rejects_invalid_model_roles(payload):
    update = runtime_settings.RuntimeModelSettingsUpdate(**payload)
    with pytest.raises(ValueError):
        update.to_settings()


def test_rejects_model_id_with_unsafe_characters():
    with pytest.raises(ValueError):
        runtime_settings.RuntimeModelSettingsUpdate(generation_model="openai/gpt 5")


def test_linear_parameters_persistence_and_rejection(client,tmp_path,monkeypatch):
    from app.services.linear_parameters import LinearParameters
    monkeypatch.setattr(runtime_settings,'_RUNTIME_SETTINGS_PATH',tmp_path/'runtime.json')
    monkeypatch.setattr(settings_router.settings,'DEBUG',True)
    monkeypatch.setattr(settings_router,'_can_write_locally',lambda request:True)
    payload={'generation_model':'example/gen','search_provider':'exa','linear':{**LinearParameters.defaults().model_dump(),'search_results':8,'selected_sources':2}}
    result=client.put('/api/settings/runtime',json=payload)
    assert result.status_code==200,result.text
    data=client.get('/api/settings/runtime').json()
    assert data['linear']['values']['selected_sources']==2 and data['search']['provider']=='exa'
    result=client.put('/api/settings/runtime',json={'generation_model':'example/gen'})
    assert result.json()['linear']['values']['search_results']==8
    result=client.put('/api/settings/runtime',json={'generation_model':'example/changed','linear':{'search_results':1,'selected_sources':5}})
    assert result.status_code==422
    assert runtime_settings.get_runtime_model_settings().generation_model=='example/gen'
    with pytest.raises(ValueError): LinearParameters(generation_timeout=0)
