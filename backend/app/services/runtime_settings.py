"""Safe, local-only model preferences used by the Aivenir settings screen.

Credentials remain environment variables. This module persists only model IDs
and an evaluation policy outside Git so the UI never receives or writes a key.
"""

import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import settings
from app.services.linear_parameters import LinearParameters

_RUNTIME_SETTINGS_PATH = Path(__file__).resolve().parents[2] / ".runtime-settings.json"
_WRITE_LOCK = threading.Lock()
_MODEL_ID = re.compile(r"^[A-Za-z0-9._/-]{1,160}$")


def _validate_model_id(value: str) -> str:
    value = value.strip()
    if value and not _MODEL_ID.fullmatch(value):
        raise ValueError("Model ID must be 1-160 characters using letters, digits, ., _, /, or -")
    return value


class RuntimeModelSettings(BaseModel):
    """The non-secret, user-selectable part of the OpenRouter configuration."""

    model_config = ConfigDict(extra="forbid")

    provider: Literal["openrouter"] = "openrouter"
    search_provider: Literal["tavily", "exa"] = settings.WEB_SEARCH_PROVIDER
    generation_model: str = ""
    judgment_model: str = ""
    jev_model: str = ""
    judgment_mode: Literal["llm", "jev", "compare"] = "llm"
    linear: LinearParameters = Field(default_factory=LinearParameters.defaults)
    updated_at: str | None = None

    @field_validator("generation_model", "judgment_model", "jev_model")
    @classmethod
    def validate_model_id(cls, value: str) -> str:
        return _validate_model_id(value)


class RuntimeModelSettingsUpdate(BaseModel):
    """Explicit whitelist for browser-originated configuration updates."""

    model_config = ConfigDict(extra="forbid")

    generation_model: str = Field(default="")
    judgment_model: str = Field(default="")
    jev_model: str = Field(default="")
    judgment_mode: Literal["llm", "jev", "compare"] = "llm"

    @field_validator("generation_model", "judgment_model", "jev_model")
    @classmethod
    def validate_model_id(cls, value: str) -> str:
        return _validate_model_id(value)

    search_provider: Literal["tavily", "exa"] | None = None
    linear: LinearParameters | None = None

    def to_settings(self) -> RuntimeModelSettings:
        if self.generation_model.startswith("typesafe/"):
            raise ValueError("Jev is a judgment model and cannot be used for text generation")
        if self.judgment_model.startswith("typesafe/"):
            raise ValueError("Use the Jev field for System One judgment models")
        if self.jev_model and not self.jev_model.startswith("typesafe/"):
            raise ValueError("Jev model IDs must use the typesafe/ prefix")
        if self.judgment_mode in {"jev", "compare"} and not self.jev_model:
            raise ValueError("Choose a Jev model before enabling Jev or compare mode")
        return RuntimeModelSettings(
            generation_model=self.generation_model,
            judgment_model=self.judgment_model,
            jev_model=self.jev_model,
            judgment_mode=self.judgment_mode,
            linear=self.linear or get_runtime_model_settings().linear,
            search_provider=self.search_provider or get_runtime_model_settings().search_provider,
            updated_at=datetime.now(timezone.utc).isoformat(),
        )


def _defaults() -> RuntimeModelSettings:
    return RuntimeModelSettings(
        generation_model=settings.OPENROUTER_MODEL,
        judgment_model=settings.OPENROUTER_JUDGMENT_MODEL,
        jev_model=settings.OPENROUTER_JEV_MODEL,
    )


def get_runtime_model_settings() -> RuntimeModelSettings:
    """Load local preferences; invalid or unavailable files fall back safely."""
    try:
        if _RUNTIME_SETTINGS_PATH.exists():
            return RuntimeModelSettings.model_validate_json(_RUNTIME_SETTINGS_PATH.read_text("utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        pass
    return _defaults()


def save_runtime_model_settings(update: RuntimeModelSettingsUpdate) -> RuntimeModelSettings:
    """Atomically persist only validated, non-secret preferences."""
    configured = update.to_settings()
    temporary_path = _RUNTIME_SETTINGS_PATH.with_suffix(".tmp")
    with _WRITE_LOCK:
        try:
            temporary_path.write_text(configured.model_dump_json(indent=2), encoding="utf-8")
            os.replace(temporary_path, _RUNTIME_SETTINGS_PATH)
        finally:
            if temporary_path.exists():
                temporary_path.unlink(missing_ok=True)
    return configured


def is_openrouter_key_configured() -> bool:
    return bool(settings.OPENROUTER_API_KEY.strip())
