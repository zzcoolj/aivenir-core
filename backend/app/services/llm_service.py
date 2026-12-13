"""
LLM Service - Unified LLM call interface
Supports Google Gemini and OpenRouter; the direct connection branch for OpenAI/Anthropic is not yet implemented.

Characteristics:
- Google automatic retry (index avoidance); OpenRouter does not automatically retry.
- Error handling
- Response parsing (JSON extraction)
- Call log
"""

import json
import re
import time
import asyncio
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Optional, Any
from dataclasses import dataclass
from enum import Enum

from google import genai
from google.genai import types

from app.config import settings, get_llm_api_key, get_llm_model
from app.config_llm import OpenRouterLimits
from app.services.openrouter_transport import OpenRouterTransport
from app.services.runtime_settings import get_runtime_model_settings

logger = logging.getLogger(__name__)


class LLMProvider(str, Enum):
    """Supported LLM providers"""
    GOOGLE = "google"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    OPENROUTER = "openrouter"


@dataclass
class LLMResponse:
    """LLM Response packaging"""
    content: str  # Original response text
    parsed_json: Optional[dict] = None  # Parsed JSON (if any)
    model: str = ""
    provider: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    latency_ms: int = 0
    success: bool = True
    error: Optional[str] = None
    finish_reason: Optional[str] = None  # Reason for completion (STOP, MAX_TOKENS, etc.)
    reported_cost_usd: Optional[float] = None  # None means unknown, not free
    request_id: Optional[str] = None
    raw_response: Optional[dict] = None  # In memory only; do not log/store Demo content


@dataclass
class LLMCallMetrics:
    """LLM Call indicators (used for cost tracking)"""
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    latency_ms: int
    estimated_cost_usd: Optional[float]


class LLMService:
    """
    Unified LLM service

    Usage example:
        service = LLMService()
        response = await service.generate(prompt, expect_json=True)
        if response.success:
            data = response.parsed_json
    """

    # Price Table (1M tokens per USD) - 2024 Price
    PRICING = {
        "google": {
            "gemini-2.0-flash": {"input": 0.10, "output": 0.40},
            "gemini-2.5-flash": {"input": 0.15, "output": 0.60},
            "gemini-1.5-pro": {"input": 1.25, "output": 5.00},
        },
        "openai": {
            "gpt-4-turbo-preview": {"input": 10.00, "output": 30.00},
            "gpt-4o": {"input": 2.50, "output": 10.00},
            "gpt-4o-mini": {"input": 0.15, "output": 0.60},
        },
        "anthropic": {
            "claude-3-5-sonnet-20241022": {"input": 3.00, "output": 15.00},
            "claude-3-haiku-20240307": {"input": 0.25, "output": 1.25},
        }
    }

    def __init__(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        max_retries: int = 3,
        retry_delay: float = 1.0,
    ):
        """
        Initialize LLM service

        Args:
            provider: LLM Provider (defaultly read from configuration)
            model: Model name (defaultly read from configuration)
            api_key: API Key (read from configuration by default)
            max_retries: Maximum number of attempts for the Google branch (OpenRouter always tries only once)
            retry_delay: Retry initial delay (seconds)
        """
        runtime_settings = get_runtime_model_settings()
        self.provider = provider or runtime_settings.provider
        self.model = (
            model
            if model is not None
            else runtime_settings.generation_model
            if self.provider == LLMProvider.OPENROUTER
            else get_llm_model(self.provider)
        )
        self.api_key = api_key if api_key is not None else get_llm_api_key(self.provider)
        self.max_retries = max_retries
        self.retry_delay = retry_delay

        # Initialize client
        self._init_client()

    def _init_client(self):
        """Initialize LLM client"""
        if self.provider == LLMProvider.GOOGLE:
            if not self.api_key:
                raise ValueError("GOOGLE_API_KEY is required for Google provider")
            self._google_client = genai.Client(api_key=self.api_key)
            logger.info(f"Initialized Google Gemini client with model: {self.model}")

        elif self.provider == LLMProvider.OPENROUTER:
            if not self.model.strip():
                raise ValueError("OPENROUTER_MODEL is required; select a model explicitly")
            if self.model.startswith("typesafe/"):
                raise ValueError("Jev requires the judgment Decisions adapter, not text generation")
            self._openrouter = OpenRouterTransport(self.api_key)

        elif self.provider == LLMProvider.OPENAI:
            # TODO: Implement OpenAI client initialization
            raise NotImplementedError("OpenAI provider not yet implemented")

        elif self.provider == LLMProvider.ANTHROPIC:
            # TODO: Implement Anthropic client initialization
            raise NotImplementedError("Anthropic provider not yet implemented")

        else:
            raise ValueError(f"Unknown provider: {self.provider}")

    async def generate(
        self,
        prompt: str,
        expect_json: bool = False,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        timeout: float = 60.0,
        reasoning: Optional[dict[str, Any]] = None,
        response_schema: Optional[dict[str, Any]] = None,
    ) -> LLMResponse:
        """
        Generate LLM response

        Args:
            prompt: Enter the prompt
            expect_json: Do you expect JSON to respond?
            temperature: Temperature parameters (0-1)
            max_tokens: Maximum number of output tokens
            timeout: Timeout time (seconds)
            reasoning: OpenRouter reasoning token strategy; only write requests when provided.
            response_schema: Optional JSON Schema; only OpenRouter, requires a supplier that supports this parameter.

        Returns:
            LLMResponse object
        """
        start_time = time.time()

        if self.provider == LLMProvider.OPENROUTER:
            return await self._generate_openrouter(
                prompt, expect_json, temperature, max_tokens, timeout, reasoning, response_schema
            )

        if response_schema is not None:
            raise ValueError("Schema-constrained output requires the OpenRouter adapter")

        for attempt in range(self.max_retries):
            try:
                if self.provider == LLMProvider.GOOGLE:
                    response = await asyncio.wait_for(
                        self._generate_google(prompt, temperature, max_tokens),
                        timeout=timeout
                    )
                else:
                    raise NotImplementedError(f"Provider {self.provider} not implemented")

                # Calculate delay
                latency_ms = int((time.time() - start_time) * 1000)
                response.latency_ms = latency_ms

                # Analyze JSON (if needed)
                if expect_json and response.success:
                    response.parsed_json = self._extract_json(response.content)
                    if response.parsed_json is None:
                        response.success = False
                        # Check whether it is cut off due to max_tokens.
                        if response.finish_reason and "MAX_TOKENS" in response.finish_reason:
                            response.error = f"Response truncated (max_tokens reached). Output tokens: {response.output_tokens}. Try increasing max_tokens."
                            logger.error(f"JSON parsing failed due to truncation! finish_reason: {response.finish_reason}")
                        else:
                            response.error = "Failed to parse JSON from response"
                            logger.error(f"JSON parsing failed!")
                        logger.error(f"Content length: {len(response.content)} chars")
                        logger.error(f"First 500 chars: {response.content[:500]}")
                        logger.error(f"Last 500 chars: {response.content[-500:]}")
                    else:
                        logger.info("JSON parsed successfully")

                return response

            except asyncio.TimeoutError:
                logger.warning(f"LLM call attempt {attempt + 1} timed out after {timeout}s")
                if attempt < self.max_retries - 1:
                    delay = self.retry_delay * (2 ** attempt)  # Index retreat
                    logger.info(f"Retrying in {delay:.1f}s...")
                    await asyncio.sleep(delay)
                else:
                    return LLMResponse(
                        content="",
                        success=False,
                        error=f"LLM call timed out after {timeout}s (tried {self.max_retries} times)",
                        model=self.model,
                        provider=self.provider,
                        latency_ms=int((time.time() - start_time) * 1000),
                    )
            except Exception as e:
                logger.warning(f"LLM call attempt {attempt + 1} failed: {e}")
                if attempt < self.max_retries - 1:
                    delay = self.retry_delay * (2 ** attempt)  # Index retreat
                    logger.info(f"Retrying in {delay:.1f}s...")
                    await asyncio.sleep(delay)
                else:
                    return LLMResponse(
                        content="",
                        success=False,
                        error=str(e),
                        model=self.model,
                        provider=self.provider,
                        latency_ms=int((time.time() - start_time) * 1000),
                    )

        # Should not reach here
        return LLMResponse(content="", success=False, error="Unknown error")

    async def _generate_openrouter(
        self, prompt, expect_json, temperature, max_tokens, timeout, reasoning, response_schema
    ):
        start = time.monotonic()
        response = LLMResponse(content="", model=self.model, provider=self.provider)
        try:
            if max_tokens <= 0:
                raise ValueError("max_tokens must be positive")
            payload = {
                "model": self.model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": temperature,
                "max_tokens": min(max_tokens, OpenRouterLimits.MAX_OUTPUT_TOKENS),
                "stream": False,
                # Keep the model ID exact, but let OpenRouter try another host of
                # that same model when the initially selected provider is rate-limited.
                "provider": {"allow_fallbacks": True},
            }
            if response_schema is not None:
                payload["response_format"] = {"type": "json_schema", "json_schema": {
                    "name": "response", "strict": True, "schema": response_schema}}
                payload["provider"]["require_parameters"] = True
            elif expect_json:
                payload["response_format"] = {"type": "json_object"}
                payload["provider"]["require_parameters"] = True
            if reasoning is not None:
                if not isinstance(reasoning, dict):
                    raise ValueError("reasoning must be an object")
                payload["reasoning"] = reasoning
            data = await self._openrouter.post("/api/v1/chat/completions", payload, timeout)
            response.raw_response = data
            response.model = data.get("model") or self.model
            response.request_id = data.get("id")
            usage = data.get("usage") or {}
            response.reported_cost_usd = usage.get("cost")
            response.input_tokens = usage.get("prompt_tokens") or 0
            response.output_tokens = usage.get("completion_tokens") or 0
            response.total_tokens = usage.get("total_tokens") or response.input_tokens + response.output_tokens
            choice = data["choices"][0]
            response.finish_reason = choice.get("finish_reason")
            response.content = choice.get("message", {}).get("content") or ""
            if choice.get("error") or response.finish_reason != "stop":
                raise ValueError(f"OpenRouter response incomplete: {response.finish_reason}")
            if not isinstance(response.content, str) or not response.content.strip():
                raise ValueError("OpenRouter returned no text")
            if expect_json:
                response.parsed_json = self._extract_json(response.content)
                if not isinstance(response.parsed_json, dict):
                    raise ValueError("Expected a JSON object from OpenRouter")
        except Exception as exc:
            response.success = False
            # Transport errors are sanitized; parsing errors must not echo upstream data.
            response.error = str(exc) if isinstance(exc, (ValueError, RuntimeError)) else "Invalid OpenRouter response"
        response.latency_ms = int((time.monotonic() - start) * 1000)
        return response

    async def _generate_google(
        self,
        prompt: str,
        temperature: float,
        max_tokens: int,
    ) -> LLMResponse:
        """Generated by Google Gemini (using the new google.genai package)"""
        config = types.GenerateContentConfig(
            temperature=temperature,
            max_output_tokens=max_tokens,
            # Note: removed response_mime_type to avoid truncation issues
            # Gemini sometimes truncates JSON when using this setting
        )

        # Using asyncio to run synchronous calls (google.genai is currently mainly synchronous API)
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: self._google_client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=config,
            )
        )

        # Token extraction usage
        usage = response.usage_metadata
        input_tokens = getattr(usage, 'prompt_token_count', 0) if usage else 0
        output_tokens = getattr(usage, 'candidates_token_count', 0) if usage else 0

        # Ensure it is an integer.
        input_tokens = input_tokens or 0
        output_tokens = output_tokens or 0

        # Extract finish_reason
        finish_reason = None
        if response.candidates and len(response.candidates) > 0:
            candidate = response.candidates[0]
            finish_reason = str(candidate.finish_reason) if candidate.finish_reason else None
            if finish_reason and "MAX_TOKENS" in finish_reason:
                logger.warning(f"Response truncated due to max_tokens limit. Output tokens: {output_tokens}")

        return LLMResponse(
            content=response.text,
            model=self.model,
            provider=self.provider,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            success=True,
            finish_reason=finish_reason,
        )

    def _extract_json(self, text: str) -> Optional[dict]:
        """
        Extract JSON from the text.

        Supported:
        - Pure JSON text
        - JSON wrapped in a Markdown code block.
        - JSON in mixed text
        """
        # Try direct parsing
        try:
            result = json.loads(text)
            logger.debug("JSON parsed directly (no wrapping)")
            return result
        except json.JSONDecodeError as e:
            logger.debug(f"Direct JSON parse failed: {e}")

        # Try to extract from Markdown code blocks
        json_pattern = r'```(?:json)?\s*([\s\S]*?)\s*```'
        matches = re.findall(json_pattern, text)
        logger.debug(f"Found {len(matches)} markdown code blocks")
        for i, match in enumerate(matches):
            try:
                result = json.loads(match)
                logger.debug(f"JSON parsed from markdown block {i+1}")
                return result
            except json.JSONDecodeError as e:
                logger.debug(f"Markdown block {i+1} parse failed at pos {e.pos}: {e.msg}")
                continue

        # Try to find the contents of the package { }.
        brace_pattern = r'\{[\s\S]*\}'
        matches = re.findall(brace_pattern, text)
        logger.debug(f"Found {len(matches)} brace-wrapped blocks")
        for i, match in enumerate(matches):
            try:
                result = json.loads(match)
                logger.debug(f"JSON parsed from brace block {i+1}")
                return result
            except json.JSONDecodeError as e:
                logger.debug(f"Brace block {i+1} parse failed: {e}")
                continue

        logger.error("All JSON extraction methods failed")
        return None

    def estimate_cost(
        self,
        input_tokens: int,
        output_tokens: int,
    ) -> float:
        """
        Estimated call cost (USD)

        Args:
            input_tokens: Enter the number of tokens
            output_tokens: Number of tokens output

        Returns:
            Estimated cost (USD)
        """
        pricing = self.PRICING.get(self.provider, {}).get(self.model)
        if not pricing:
            logger.warning(f"No pricing info for {self.provider}/{self.model}")
            return 0.0

        input_cost = (input_tokens / 1_000_000) * pricing["input"]
        output_cost = (output_tokens / 1_000_000) * pricing["output"]

        return input_cost + output_cost

    def get_metrics(self, response: LLMResponse) -> LLMCallMetrics:
        """Extract call metrics from the response"""
        return LLMCallMetrics(
            provider=response.provider,
            model=response.model,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            total_tokens=response.total_tokens,
            latency_ms=response.latency_ms,
            estimated_cost_usd=response.reported_cost_usd if response.provider == "openrouter" else self.estimate_cost(
                response.input_tokens, response.output_tokens
            ),
        )


# ============================================================================
# Convenient function
# ============================================================================

_default_service: Optional[LLMService] = None
_demo_service: Optional[LLMService] = None
_judgment_service: Optional[LLMService] = None
_request_service: ContextVar[Optional[LLMService]] = ContextVar(
    "request_llm_service", default=None
)


def get_llm_service() -> LLMService:
    """Get the default LLM service instance (singleton)"""
    request_service = _request_service.get()
    if request_service is not None:
        return request_service

    global _default_service
    if _default_service is None:
        _default_service = LLMService()
    return _default_service


def get_judgment_llm_service() -> LLMService:
    """Get a OpenRouter service instance for evidence matching and structured judgment.

    Generating and judging are two separate responsibilities: the current request's generating service or Demo service cannot be allowed to do so.
    Unexpectedly replaced the judgment model here. When the judgment model was not configured separately, the generated model was returned, and it was kept.
    Old configuration is available.
    """
    global _judgment_service
    if _judgment_service is None:
        runtime_settings = get_runtime_model_settings()
        _judgment_service = LLMService(
            provider=LLMProvider.OPENROUTER,
            model=(
                runtime_settings.judgment_model
                or runtime_settings.generation_model
            ),
        )
    return _judgment_service


def get_demo_llm_service() -> LLMService:
    """Get a service instance using the website Demo dedicated OpenRouter Key."""
    global _demo_service
    if _demo_service is None:
        if not settings.DEMO_OPENROUTER_API_KEY.strip():
            raise ValueError(
                "DEMO_OPENROUTER_API_KEY is required for website Demo requests"
            )
        runtime_settings = get_runtime_model_settings()
        _demo_service = LLMService(
            provider=LLMProvider.OPENROUTER,
            model=runtime_settings.generation_model,
            api_key=settings.DEMO_OPENROUTER_API_KEY,
        )
    return _demo_service


@contextmanager
def use_llm_service(service: LLMService):
    """Uniformly use the specified LLM service within nested workflows in current asynchronous requests."""
    token = _request_service.set(service)
    try:
        yield
    finally:
        _request_service.reset(token)


def reset_llm_service() -> None:
    """Use updated non-secret runtime preferences for subsequent requests."""
    global _default_service, _demo_service, _judgment_service
    _default_service = None
    _demo_service = None
    _judgment_service = None


async def quick_generate(
    prompt: str,
    expect_json: bool = False,
    temperature: float = 0.7,
) -> LLMResponse:
    """Quick generation (using default service)"""
    service = get_llm_service()
    return await service.generate(prompt, expect_json=expect_json, temperature=temperature)
