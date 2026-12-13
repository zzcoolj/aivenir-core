"""OpenRouter HTTP transport and shared, process-local spending safeguards.

No implicit model routing, SDK retries, or request-body logging. This is not an
account-wide dollar ceiling: concurrent/in-flight charges can cross the limit.
"""

import asyncio
import json
import math
import logging
from typing import Any, Optional

import httpx

from app.config_llm import OpenRouterLimits

logger = logging.getLogger(__name__)


class OpenRouterError(RuntimeError):
    pass


class OpenRouterTransientError(OpenRouterError):
    """A request may not have reached OpenRouter, or its charge is unknown."""


class OpenRouterRetryableResponseError(OpenRouterError):
    """OpenRouter returned a complete, non-billable or already-accounted response that may succeed on retry."""


class RequestGuard:
    def __init__(self):
        if any(
            value <= 0
            for value in (
                OpenRouterLimits.MAX_REQUESTS,
                OpenRouterLimits.MAX_REPORTED_COST_USD,
                OpenRouterLimits.MAX_CONCURRENCY,
                OpenRouterLimits.MAX_INPUT_CHARS,
                OpenRouterLimits.MAX_OUTPUT_TOKENS,
            )
        ) or any(
            value < 0
            for value in (
                OpenRouterLimits.TRANSIENT_RETRY_ATTEMPTS,
                OpenRouterLimits.TRANSIENT_RETRY_DELAY_SECONDS,
            )
        ) or OpenRouterLimits.MAX_UNCERTAIN_CHARGE_EVENTS <= 0:
            raise ValueError("OpenRouter limits must be positive")
        self.requests = 0
        self.reported_cost = 0.0
        self.cost_unknown = False
        self.uncertain_charge_events = 0
        self.semaphore = asyncio.Semaphore(OpenRouterLimits.MAX_CONCURRENCY)

    def reserve(self):
        if self.cost_unknown:
            raise OpenRouterError(
                "Previous OpenRouter charge is unknown. Check platform usage before restarting the process."
            )
        if self.requests >= OpenRouterLimits.MAX_REQUESTS:
            raise OpenRouterError("OpenRouter per-process request limit reached")
        if self.reported_cost >= OpenRouterLimits.MAX_REPORTED_COST_USD:
            raise OpenRouterError("OpenRouter per-process reported cost limit reached")
        self.requests += 1

    def record_uncertain_charge(self) -> bool:
        """Record a transport failure whose upstream charge cannot be known.

        One such event is an explicit, bounded allowance for a single retry.
        A second event returns to the original fail-closed behavior.
        """
        self.uncertain_charge_events += 1
        if self.uncertain_charge_events > OpenRouterLimits.MAX_UNCERTAIN_CHARGE_EVENTS:
            self.cost_unknown = True
            return False
        return True

    def record(self, data: dict):
        cost = (data.get("usage") or {}).get("cost")
        if (
            isinstance(cost, (int, float))
            and not isinstance(cost, bool)
            and math.isfinite(cost)
            and cost >= 0
        ):
            self.reported_cost += cost
        else:
            self.cost_unknown = True


_guard: Optional[RequestGuard] = None


def get_request_guard() -> RequestGuard:
    global _guard
    if _guard is None:
        _guard = RequestGuard()
    return _guard


class OpenRouterTransport:
    BASE_URL = "https://openrouter.ai"

    def __init__(
        self,
        api_key: str,
        guard: Optional[RequestGuard] = None,
        http_transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        if not api_key.strip():
            raise ValueError("OPENROUTER_API_KEY is required")
        self.api_key = api_key
        self.guard = guard if guard is not None else get_request_guard()
        self.http_transport = http_transport

    async def post(self, path: str, payload: dict[str, Any], timeout: float) -> dict:
        if path not in ("/api/v1/chat/completions", "/api/alpha/decisions"):
            raise ValueError("Unsupported OpenRouter endpoint")
        if not isinstance(payload.get("model"), str) or not payload["model"].strip():
            raise ValueError("An explicit OpenRouter model ID is required")
        if (
            len(json.dumps(payload, ensure_ascii=False))
            > OpenRouterLimits.MAX_INPUT_CHARS
        ):
            raise OpenRouterError("OpenRouter input exceeds configured character limit")
        if timeout <= 0:
            raise ValueError("timeout must be positive")

        async def send():
            async with self.guard.semaphore:
                self.guard.reserve()
                try:
                    async with httpx.AsyncClient(
                        transport=self.http_transport,
                        timeout=timeout,
                        follow_redirects=False,
                    ) as client:
                        response = await client.post(
                            self.BASE_URL + path,
                            headers={
                                "Authorization": f"Bearer {self.api_key}",
                                "X-OpenRouter-Title": "Aivenir",
                            },
                            json=payload,
                        )
                    # Do not expose upstream bodies: they may echo prompts or credentials.
                    if response.status_code != 200:
                        if response.status_code >= 500:
                            raise OpenRouterTransientError(
                                f"OpenRouter HTTP {response.status_code}; charge may be unknown"
                            )
                        raise OpenRouterError(
                            f"OpenRouter HTTP {response.status_code}; not retried"
                        )
                    data = response.json()
                    if not isinstance(data, dict):
                        raise ValueError("Expected an object response")
                    self.guard.record(data)
                    if "error" in data:
                        raise OpenRouterError(
                            "OpenRouter returned an error; not retried"
                        )
                    if path == "/api/v1/chat/completions":
                        choices = data.get("choices")
                        if (
                            not isinstance(choices, list)
                            or not choices
                            or not isinstance(choices[0], dict)
                        ):
                            raise OpenRouterRetryableResponseError(
                                "OpenRouter returned no valid choice"
                            )
                        first_choice = choices[0]
                        if first_choice.get("error") or first_choice.get("finish_reason") == "error":
                            raise OpenRouterRetryableResponseError(
                                "OpenRouter generation ended with an upstream error"
                            )
                    else:
                        answers = data.get("answers")
                        if not isinstance(answers, dict) or not answers:
                            raise OpenRouterRetryableResponseError(
                                "OpenRouter returned no valid decision answer"
                            )
                    return data
                except OpenRouterError:
                    raise
                except asyncio.CancelledError:
                    raise
                except httpx.TransportError as exc:
                    raise OpenRouterTransientError(
                        "OpenRouter transport failed; charge may be unknown"
                    ) from exc
                except Exception:
                    self.guard.cost_unknown = True
                    raise OpenRouterError(
                        "OpenRouter response could not be validated; "
                        "charge is unknown and later calls are blocked."
                    ) from None

        for attempt in range(OpenRouterLimits.TRANSIENT_RETRY_ATTEMPTS + 1):
            try:
                return await asyncio.wait_for(send(), timeout=timeout)
            except asyncio.TimeoutError as exc:
                transient_error = OpenRouterTransientError(
                    "OpenRouter request timed out; charge may be unknown"
                )
            except OpenRouterTransientError as exc:
                transient_error = exc
            except OpenRouterRetryableResponseError as exc:
                if attempt >= OpenRouterLimits.TRANSIENT_RETRY_ATTEMPTS:
                    raise OpenRouterError(
                        f"{exc}; failed after the allowed retry"
                    ) from exc

                delay = OpenRouterLimits.TRANSIENT_RETRY_DELAY_SECONDS
                logger.warning(
                    "OpenRouter returned a retryable response (%s); retrying once in %.1fs "
                    "(attempt %s/%s)",
                    exc,
                    delay,
                    attempt + 1,
                    OpenRouterLimits.TRANSIENT_RETRY_ATTEMPTS + 1,
                )
                await asyncio.sleep(delay)
                continue
            except OpenRouterError:
                raise

            if not self.guard.record_uncertain_charge():
                raise OpenRouterError(
                    f"{transient_error}; another transport failure made the charge unknown; "
                    "check platform usage before restarting the process."
                ) from transient_error

            if attempt >= OpenRouterLimits.TRANSIENT_RETRY_ATTEMPTS:
                self.guard.cost_unknown = True
                raise OpenRouterError(
                    f"{transient_error}; failed after the allowed retry; "
                    "charge is unknown and later calls are blocked."
                ) from transient_error

            delay = OpenRouterLimits.TRANSIENT_RETRY_DELAY_SECONDS
            logger.warning(
                "OpenRouter transient failure (%s); retrying once in %.1fs "
                "(attempt %s/%s, uncertain_charge_events=%s)",
                transient_error,
                delay,
                attempt + 1,
                OpenRouterLimits.TRANSIENT_RETRY_ATTEMPTS + 1,
                self.guard.uncertain_charge_events,
            )
            await asyncio.sleep(delay)
