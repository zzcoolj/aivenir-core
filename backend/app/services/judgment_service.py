"""Interchangeable choice judgments. No graph/database writes or silent fallback."""

import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any, Optional, Protocol

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictStr,
    field_validator,
    model_validator,
)

from app.config import settings
from app.prompts.templates import PROMPT_CHOICE_JUDGMENT, PROMPT_VERSION, render_prompt
from app.services.llm_service import LLMService
from app.services.openrouter_transport import OpenRouterTransport
from app.services.runtime_settings import get_runtime_model_settings

ADAPTER_VERSION = "choice-v1"


class JudgmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: StrictStr = Field(min_length=1)
    state: dict[str, Any]
    question: StrictStr = Field(min_length=1)
    options: dict[str, StrictStr] = Field(min_length=2)

    @field_validator("options")
    @classmethod
    def valid_options(cls, value):
        if any(not k.strip() or not v.strip() for k, v in value.items()):
            raise ValueError("Option IDs and criteria must not be blank")
        return value

    def input_id(self) -> str:
        canonical = json.dumps(self.model_dump(), ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(canonical.encode()).hexdigest()


class ChoiceAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    choice: StrictStr
    confidence: Optional[float] = Field(default=None, ge=0, le=1)
    probabilities: Optional[dict[str, float]] = None

    @model_validator(mode="after")
    def valid_probabilities(self):
        if self.probabilities is not None:
            if not all(0 <= x <= 1 for x in self.probabilities.values()):
                raise ValueError("Probabilities must be finite values in [0, 1]")
            if abs(sum(self.probabilities.values()) - 1) > 0.02:
                raise ValueError("Probabilities must sum to approximately one")
        return self


@dataclass
class JudgmentResult:
    implementation: str
    requested_model: str
    model: str
    input_id: str
    success: bool = False
    answer: Optional[dict] = None
    error: Optional[str] = None
    raw_response: Optional[dict] = None
    confidence_semantics: str = ""
    latency_ms: int = 0
    reported_cost_usd: Optional[float] = None
    input_tokens: int = 0
    output_tokens: int = 0
    request_id: Optional[str] = None
    adapter_version: str = ADAPTER_VERSION
    prompt_version: Optional[str] = None


def validate_answer(data: dict, request: JudgmentRequest) -> dict:
    answer = ChoiceAnswer.model_validate(data)
    if answer.choice not in request.options:
        raise ValueError("Unknown choice")
    if answer.probabilities is not None and set(answer.probabilities) != set(
        request.options
    ):
        raise ValueError("Probability keys must match all options")
    return answer.model_dump()


class JudgmentAdapter(Protocol):
    async def judge(
        self, request: JudgmentRequest, timeout: float = 60
    ) -> JudgmentResult: ...


class LLMJudgmentAdapter:
    def __init__(self, service: Optional[LLMService] = None):
        runtime_settings = get_runtime_model_settings()
        self.service = (
            service
            if service is not None
            else LLMService(
                provider="openrouter",
                model=runtime_settings.judgment_model or runtime_settings.generation_model,
            )
        )

    async def judge(
        self, request: JudgmentRequest, timeout: float = 60
    ) -> JudgmentResult:
        response = await self.service.generate(
            render_prompt(
                PROMPT_CHOICE_JUDGMENT,
                request_json=json.dumps(request.model_dump(), ensure_ascii=False),
            ),
            expect_json=True,
            temperature=0,
            max_tokens=1024,
            timeout=timeout,
            # Choice judgments need a short JSON result. Avoid allowing a reasoning
            # model to consume this entire output budget before it answers.
            reasoning={"enabled": False},
        )
        result = JudgmentResult(
            implementation="llm",
            requested_model=self.service.model,
            model=response.model,
            input_id=request.input_id(),
            raw_response=response.raw_response or {"content": response.content},
            confidence_semantics="llm_self_reported_not_calibrated",
            latency_ms=response.latency_ms,
            reported_cost_usd=response.reported_cost_usd,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            request_id=response.request_id,
            prompt_version=PROMPT_VERSION,
        )
        if not response.success:
            result.error = response.error
            return result
        try:
            result.answer = validate_answer(response.parsed_json, request)
            result.success = True
        except (ValueError, TypeError):
            result.error = (
                "Invalid LLM judgment: answer does not match the choice contract"
            )
        return result


class JevJudgmentAdapter:
    def __init__(
        self,
        model: Optional[str] = None,
        transport: Optional[OpenRouterTransport] = None,
    ):
        self.model = model if model is not None else get_runtime_model_settings().jev_model
        if not self.model.strip():
            raise ValueError(
                "OPENROUTER_JEV_MODEL is required; select a Jev model explicitly"
            )
        self.transport = (
            transport
            if transport is not None
            else OpenRouterTransport(settings.OPENROUTER_API_KEY)
        )

    async def judge(
        self, request: JudgmentRequest, timeout: float = 60
    ) -> JudgmentResult:
        start = time.monotonic()
        result = JudgmentResult(
            implementation="jev",
            requested_model=self.model,
            model=self.model,
            input_id=request.input_id(),
            confidence_semantics="jev_choice_confidence_not_event_probability",
        )
        try:
            data = await self.transport.post(
                "/api/alpha/decisions",
                {
                    "model": self.model,
                    "state": {"task": request.task, "state": request.state},
                    "questions": {
                        "judgment": {
                            "type": "choice",
                            "instructions": request.question,
                            "criteria": request.options,
                        }
                    },
                    "provider": {"allow_fallbacks": False},
                },
                timeout,
            )
            result.raw_response = data
            result.model = data.get("model") or self.model
            result.request_id = data.get("id")
            usage = data.get("usage") or {}
            result.reported_cost_usd = usage.get("cost")
            result.input_tokens = usage.get("input_tokens") or 0
            result.output_tokens = usage.get("output_tokens") or 0
            answer = dict(data["answers"]["judgment"])
            if answer.pop("type") != "choice":
                raise ValueError("Expected choice answer")
            result.answer = validate_answer(answer, request)
            result.success = True
        except RuntimeError as exc:
            result.error = str(exc)
        except Exception:
            result.error = (
                "Invalid Jev judgment: answer does not match the choice contract"
            )
        result.latency_ms = int((time.monotonic() - start) * 1000)
        return result


class JudgmentService:
    def __init__(
        self, primary: JudgmentAdapter, shadow: Optional[JudgmentAdapter] = None
    ):
        self.primary = primary
        self.shadow = shadow

    async def evaluate(self, request: JudgmentRequest, timeout: float = 60) -> dict:
        snapshot = request.model_copy(deep=True)
        primary = await self.primary.judge(snapshot.model_copy(deep=True), timeout)
        shadow = (
            await self.shadow.judge(snapshot.model_copy(deep=True), timeout)
            if self.shadow
            else None
        )
        return {
            "input_id": snapshot.input_id(),
            "primary": primary,
            "shadow": shadow,
            "effective_answer": primary.answer if primary.success else None,
            "choices_agree": (
                primary.answer["choice"] == shadow.answer["choice"]
                if shadow and primary.success and shadow.success
                else None
            ),
        }


def get_judgment_service(mode: Optional[str] = None) -> JudgmentService:
    mode = mode or get_runtime_model_settings().judgment_mode
    if mode == "llm":
        return JudgmentService(LLMJudgmentAdapter())
    if mode == "jev":
        return JudgmentService(JevJudgmentAdapter())
    if mode == "compare":
        return JudgmentService(LLMJudgmentAdapter(), JevJudgmentAdapter())
    raise ValueError("Unknown judgment mode")
