"""
Rate Limiter - Token bucket algorithm implementation
Used to limit the calling frequency of LLM API.

Characteristics:
- Token bucket algorithm (smooth throttling)
- Asynchronous support
- Configurable rate limit
"""

import asyncio
import time
import logging
from typing import Optional
from dataclasses import dataclass

from app.config import settings
from app.config_llm import GenerationConfig

logger = logging.getLogger(__name__)


@dataclass
class RateLimitStatus:
    """Rate restriction status"""
    tokens_available: float
    max_tokens: int
    refill_rate: float  # tokens per second
    next_available_in: float  # seconds until next token available
    is_limited: bool


class TokenBucketRateLimiter:
    """
    Token Bucket Rate Limiter

    Algorithm Principle:
    - The bucket has a fixed capacity (max_tokens)
    - Add tokens (tokens_per_second) to the bucket at a fixed rate.
    - Each request consumes one token.
    - If there is no token, wait until a token is available.

    Usage example:
        limiter = TokenBucketRateLimiter(calls_per_minute=15)
        await limiter.acquire() # Wait until it can be called
        # Execute API call
    """

    def __init__(
        self,
        calls_per_minute: Optional[int] = None,
        max_burst: Optional[int] = None,
    ):
        """
        Initialization speed limiter

        Args:
            calls_per_minute: Maximum number of calls allowed per minute (default is read from configuration)
            max_burst: Maximum sudden call count (default is equal to calls_per_minute)
        """
        self.calls_per_minute = calls_per_minute or GenerationConfig.RATE_LIMIT_PER_MINUTE
        self.max_tokens = max_burst or self.calls_per_minute
        self.tokens_per_second = self.calls_per_minute / 60.0

        # Current status
        self._tokens = float(self.max_tokens)  # The bucket was full at the beginning.
        self._last_update = time.monotonic()
        self._lock = asyncio.Lock()

        logger.info(
            f"Rate limiter initialized: {self.calls_per_minute} calls/min, "
            f"max burst: {self.max_tokens}"
        )

    def _refill(self) -> None:
        """Supplementary token"""
        now = time.monotonic()
        elapsed = now - self._last_update
        self._tokens = min(
            self.max_tokens,
            self._tokens + elapsed * self.tokens_per_second
        )
        self._last_update = now

    async def acquire(self, timeout: Optional[float] = None) -> bool:
        """
        Get a token (asynchronous waiting)

        Args:
            timeout: Maximum waiting time (seconds), None indicates indefinite waiting.

        Returns:
            True if successfully obtained, False if timeout.

        Raises:
            asyncio.TimeoutError: If a timeout is specified and it expires.

        Note:
            Supports concurrent calls: The lock is held temporarily only when checking/modifying the token,
            Release the lock during waiting to allow other requests to compete fairly.
        """
        start_time = time.monotonic()

        while True:
            # Temporarily obtain a lock to check and modify tokens
            async with self._lock:
                self._refill()

                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return True

                # Calculate waiting time
                wait_time = (1.0 - self._tokens) / self.tokens_per_second

            # Waiting outside the lock, allowing other requests to be concurrent.
            if timeout is not None:
                elapsed = time.monotonic() - start_time
                remaining = timeout - elapsed
                if remaining <= 0:
                    return False
                wait_time = min(wait_time, remaining)

            logger.debug(f"Rate limited, waiting {wait_time:.2f}s")
            await asyncio.sleep(wait_time)

    def try_acquire(self) -> bool:
        """
        Try to get a token immediately (non-blocking)

        Returns:
            True if successfully obtained, False if no available token.
        """
        self._refill()

        if self._tokens >= 1.0:
            self._tokens -= 1.0
            return True
        return False

    def get_status(self) -> RateLimitStatus:
        """Get current status"""
        self._refill()

        if self._tokens >= 1.0:
            next_available = 0.0
        else:
            next_available = (1.0 - self._tokens) / self.tokens_per_second

        return RateLimitStatus(
            tokens_available=self._tokens,
            max_tokens=self.max_tokens,
            refill_rate=self.tokens_per_second,
            next_available_in=next_available,
            is_limited=self._tokens < 1.0,
        )

    def reset(self) -> None:
        """Reset limiter (bucket to be refilled)"""
        self._tokens = float(self.max_tokens)
        self._last_update = time.monotonic()
        logger.info("Rate limiter reset")


class SlidingWindowRateLimiter:
    """
    Slider window speed limiter

    Algorithm Principle:
    - Record all request timestamps within the last window_size seconds.
    - If the number of requests within the window exceeds the limit, new requests will be refused.

    Suitable for scenarios that require precise control.
    """

    def __init__(
        self,
        calls_per_minute: Optional[int] = None,
        window_size: float = 60.0,
    ):
        """
        Initialize sliding window limiter

        Args:
            calls_per_minute: Maximum number of calls allowed per minute.
            window_size: Window size (seconds)
        """
        self.max_calls = calls_per_minute or GenerationConfig.RATE_LIMIT_PER_MINUTE
        self.window_size = window_size
        self._timestamps: list[float] = []
        self._lock = asyncio.Lock()

    def _cleanup(self) -> None:
        """Clean up expired timestamps"""
        cutoff = time.monotonic() - self.window_size
        self._timestamps = [ts for ts in self._timestamps if ts > cutoff]

    async def acquire(self, timeout: Optional[float] = None) -> bool:
        """Obtain authorization (asynchronous waiting)"""
        start_time = time.monotonic()

        async with self._lock:
            while True:
                self._cleanup()

                if len(self._timestamps) < self.max_calls:
                    self._timestamps.append(time.monotonic())
                    return True

                # Calculate waiting time (wait until the earliest request expires)
                oldest = min(self._timestamps)
                wait_time = oldest + self.window_size - time.monotonic()

                if wait_time <= 0:
                    continue  # Recheck

                # Check timeout
                if timeout is not None:
                    elapsed = time.monotonic() - start_time
                    remaining = timeout - elapsed
                    if remaining <= 0:
                        return False
                    wait_time = min(wait_time, remaining)

                await asyncio.sleep(wait_time)

    def try_acquire(self) -> bool:
        """Try to obtain authorization immediately (non-blocking)"""
        self._cleanup()

        if len(self._timestamps) < self.max_calls:
            self._timestamps.append(time.monotonic())
            return True
        return False

    def get_status(self) -> RateLimitStatus:
        """Get current status"""
        self._cleanup()
        current_calls = len(self._timestamps)

        if current_calls < self.max_calls:
            next_available = 0.0
        else:
            oldest = min(self._timestamps)
            next_available = oldest + self.window_size - time.monotonic()

        return RateLimitStatus(
            tokens_available=float(self.max_calls - current_calls),
            max_tokens=self.max_calls,
            refill_rate=self.max_calls / self.window_size,
            next_available_in=max(0.0, next_available),
            is_limited=current_calls >= self.max_calls,
        )

    def reset(self) -> None:
        """Reset limiter"""
        self._timestamps.clear()


# ============================================================================
# Global instance
# ============================================================================

_default_limiter: Optional[TokenBucketRateLimiter] = None


def get_rate_limiter() -> TokenBucketRateLimiter:
    """Get default speed limiter (single instance)"""
    global _default_limiter
    if _default_limiter is None:
        _default_limiter = TokenBucketRateLimiter()
    return _default_limiter


async def wait_for_rate_limit() -> None:
    """Waiting rate limit (convenient function)"""
    limiter = get_rate_limiter()
    await limiter.acquire()
