import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from app.services.judgment_service import (
    JudgmentRequest,
    JudgmentResult,
    JudgmentService,
    JevJudgmentAdapter,
    LLMJudgmentAdapter,
    validate_answer,
)
from app.services.llm_service import LLMResponse
from app.services.openrouter_transport import OpenRouterTransport, RequestGuard


@pytest.fixture
def request_data():
    return JudgmentRequest(
        task="node_similarity",
        state={"a": "许可已获批", "b": "获得许可"},
        question="是否同一个事件？",
        options={"same": "相同事件", "different": "不同事件"},
    )


@pytest.mark.asyncio
async def test_jev_wire_contract_and_metadata(request_data):
    def handler(request):
        payload = json.loads(request.content)
        assert request.url.path == "/api/alpha/decisions"
        assert payload["state"]["state"] == request_data.state
        assert payload["questions"]["judgment"] == {
            "type": "choice",
            "instructions": request_data.question,
            "criteria": request_data.options,
        }
        return httpx.Response(
            200,
            json={
                "id": "mock-jev-id",
                "model": "mock/resolved-jev",
                "provider": "TypeSafe",
                "answers": {
                    "judgment": {
                        "type": "choice",
                        "choice": "same",
                        "confidence": 0.75,
                        "probabilities": {"same": 0.84, "different": 0.16},
                    }
                },
                "usage": {"input_tokens": 30, "output_tokens": 5, "cost": 0.0001},
            },
        )

    adapter = JevJudgmentAdapter(
        "mock/jev",
        OpenRouterTransport("test", RequestGuard(), httpx.MockTransport(handler)),
    )
    result = await adapter.judge(request_data)
    assert result.success and result.answer["choice"] == "same"
    # Confidence and selected-option probability are distinct values.
    assert result.answer["confidence"] == 0.75
    assert result.answer["probabilities"]["same"] == 0.84
    assert result.model == "mock/resolved-jev" and result.reported_cost_usd == 0.0001
    assert result.prompt_version is None and result.input_id == request_data.input_id()


@pytest.mark.asyncio
async def test_llm_baseline_uses_same_evidence_and_validates(request_data):
    service = SimpleNamespace(
        model="mock/llm",
        generate=AsyncMock(
            return_value=LLMResponse(
                content='{"choice":"same"}',
                parsed_json={"choice": "same"},
                model="mock/llm",
            )
        ),
    )
    result = await LLMJudgmentAdapter(service).judge(request_data)
    prompt = service.generate.call_args.args[0]
    assert json.dumps(request_data.model_dump(), ensure_ascii=False) in prompt
    assert service.generate.call_args.kwargs["reasoning"] == {"enabled": False}
    assert result.success and result.answer["confidence"] is None
    assert result.reported_cost_usd is None
    assert result.confidence_semantics == "llm_self_reported_not_calibrated"
    assert result.prompt_version


@pytest.mark.parametrize(
    "answer",
    [
        {"choice": "unknown"},
        {"choice": "same", "confidence": 2},
        {"choice": "same", "confidence": float("nan")},
        {"choice": "same", "probabilities": {"same": 1}},
        {"choice": "same", "probabilities": {"same": 0.8, "different": 0.8}},
        {"choice": "same", "probabilities": {"same": float("nan"), "different": 0}},
        {"choice": "same", "extra": "invented"},
    ],
)
def test_invalid_answers_rejected(request_data, answer):
    with pytest.raises(ValueError):
        validate_answer(answer, request_data)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "primary_success,shadow_success", [(True, True), (True, False), (False, True)]
)
async def test_comparison_never_promotes_shadow(
    request_data, primary_success, shadow_success
):
    async def primary_fn(request, timeout):
        assert request.state == request_data.state
        request.state["a"] = "changed by adapter"
        return JudgmentResult(
            "llm",
            "mock/a",
            "mock/a",
            request_data.input_id(),
            success=primary_success,
            answer={"choice": "same"} if primary_success else None,
        )

    async def shadow_fn(request, timeout):
        assert request.state == request_data.state
        return JudgmentResult(
            "jev",
            "mock/b",
            "mock/b",
            request_data.input_id(),
            success=shadow_success,
            answer={"choice": "different"} if shadow_success else None,
        )

    primary = SimpleNamespace(judge=AsyncMock(side_effect=primary_fn))
    shadow = SimpleNamespace(judge=AsyncMock(side_effect=shadow_fn))
    result = await JudgmentService(primary, shadow).evaluate(request_data)
    assert result["effective_answer"] == (
        {"choice": "same"} if primary_success else None
    )
    assert result["choices_agree"] is (
        False if primary_success and shadow_success else None
    )
    assert request_data.state["a"] == "许可已获批"
    assert primary.judge.await_count == shadow.judge.await_count == 1


@pytest.mark.asyncio
async def test_jev_bad_answer_preserves_cost_and_raw_result(request_data):
    transport = SimpleNamespace(
        post=AsyncMock(
            return_value={
                "answers": {"judgment": {"type": "score", "score": 2}},
                "usage": {"cost": 0.2},
            }
        )
    )
    result = await JevJudgmentAdapter("mock/jev", transport).judge(request_data)
    assert not result.success and result.reported_cost_usd == 0.2
    assert result.raw_response["answers"]
