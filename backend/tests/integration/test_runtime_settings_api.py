"""Runtime settings endpoints must remain local-only and never expose keys."""

from fastapi.testclient import TestClient

from app.routers import settings as settings_router
from app.services import runtime_settings


def test_runtime_settings_api_is_non_secret_and_updates_locally(client: TestClient, tmp_path, monkeypatch):
    monkeypatch.setattr(runtime_settings, "_RUNTIME_SETTINGS_PATH", tmp_path / ".runtime-settings.json")
    monkeypatch.setattr(settings_router.settings, "DEBUG", True)
    monkeypatch.setattr(settings_router, "_can_write_locally", lambda request: True)

    initial = client.get("/api/settings/runtime")
    assert initial.status_code == 200
    assert "OPENROUTER_API_KEY" not in initial.text
    assert initial.json()["connection"]["provider"] == "openrouter"

    response = client.put(
        "/api/settings/runtime",
        json={
            "generation_model": "openai/gpt-5",
            "judgment_model": "",
            "jev_model": "typesafe/jev-1",
            "judgment_mode": "compare",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["models"]["generation_model"] == "openai/gpt-5"
    assert body["models"]["judgment_mode"] == "compare"
    assert body["write_access"] is True


def test_runtime_settings_rejects_jev_mode_without_jev_model(client: TestClient, monkeypatch):
    monkeypatch.setattr(settings_router.settings, "DEBUG", True)
    monkeypatch.setattr(settings_router, "_can_write_locally", lambda request: True)
    response = client.put(
        "/api/settings/runtime",
        json={
            "generation_model": "openai/gpt-5",
            "judgment_model": "",
            "jev_model": "",
            "judgment_mode": "jev",
        },
    )

    assert response.status_code == 422
    assert "Choose a Jev model" in response.json()["detail"]
