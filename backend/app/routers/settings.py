"""Local runtime settings API. It never accepts or returns credentials."""

from fastapi import APIRouter, HTTPException, Request

from app.config import settings
from app.config_llm import OpenRouterLimits
from app.services.runtime_settings import (
    RuntimeModelSettingsUpdate,
    get_runtime_model_settings,
    is_openrouter_key_configured,
    save_runtime_model_settings,
)
from app.services.llm_service import reset_llm_service
from app.services.search_service import reset_search_service

router = APIRouter()
_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient", "testserver"}


def _can_write_locally(request: Request) -> bool:
    client = request.client
    return bool(settings.DEBUG) and client is not None and client.host in _LOOPBACK_HOSTS


def _serialize(model_settings, request: Request):
    return {
        "models": model_settings.model_dump(exclude={"linear", "search_provider"}),
        "search": {"provider": model_settings.search_provider, "choices": ["tavily", "exa"], "api_key_configured": bool(settings.TAVILY_API_KEY if model_settings.search_provider == "tavily" else settings.EXA_API_KEY)},
        "linear": {"values": model_settings.linear.model_dump(), "definitions": model_settings.linear.definitions()},
        "connection": {
            "provider": "openrouter",
            "api_key_configured": is_openrouter_key_configured(),
            "generation_model_configured": bool(model_settings.generation_model),
        },
        "judgment": {
            "mode": model_settings.judgment_mode,
            "mode_is_active_in_project_workflows": True,
        },
        "safeguards": {
            "max_requests_per_process": OpenRouterLimits.MAX_REQUESTS,
            "max_reported_cost_usd_per_process": OpenRouterLimits.MAX_REPORTED_COST_USD,
            "max_concurrency": OpenRouterLimits.MAX_CONCURRENCY,
            "max_input_chars": OpenRouterLimits.MAX_INPUT_CHARS,
            "max_output_tokens": OpenRouterLimits.MAX_OUTPUT_TOKENS,
            "automatic_retries": OpenRouterLimits.TRANSIENT_RETRY_ATTEMPTS > 0,
            "transient_retry_attempts": OpenRouterLimits.TRANSIENT_RETRY_ATTEMPTS,
            "transient_retry_delay_seconds": OpenRouterLimits.TRANSIENT_RETRY_DELAY_SECONDS,
            "max_uncertain_charge_events_per_process": OpenRouterLimits.MAX_UNCERTAIN_CHARGE_EVENTS,
        },
        "write_access": _can_write_locally(request),
    }


@router.get("/settings/runtime")
async def get_runtime_settings(request: Request):
    return _serialize(get_runtime_model_settings(), request)


@router.put("/settings/runtime")
async def update_runtime_settings(payload: RuntimeModelSettingsUpdate, request: Request):
    if not _can_write_locally(request):
        raise HTTPException(
            status_code=403,
            detail="Runtime model settings can only be changed from the local Aivenir app.",
        )
    try:
        updated = save_runtime_model_settings(payload)
        reset_llm_service()
        reset_search_service()
        return _serialize(updated, request)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
