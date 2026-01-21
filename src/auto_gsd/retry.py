"""Retry decorator with exponential backoff for transient failures.

This module provides retry functionality for Auto-GSD, implementing RELY-01.
The retry decorator automatically retries functions that raise TransientError
with configurable exponential backoff and jitter.

Key features:
- Catches TransientError and subclasses (TimeoutError, RateLimitError)
- Does NOT catch PermanentError (fails immediately)
- Exponential backoff with configurable jitter
- Respects retry_after hint on TransientError
- Optional on_retry callback for logging/metrics
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass
from functools import wraps
from typing import TYPE_CHECKING, Callable, TypeVar

from auto_gsd.config import get_settings
from auto_gsd.exceptions import TransientError
from auto_gsd.logging import get_logger

if TYPE_CHECKING:
    from typing import ParamSpec

    P = ParamSpec("P")
    R = TypeVar("R")

F = TypeVar("F", bound=Callable[..., object])


@dataclass
class RetryConfig:
    """Configuration for retry behavior.

    Attributes:
        max_retries: Maximum number of retry attempts (not including initial).
        base_delay: Base delay in seconds for exponential backoff.
        max_delay: Maximum delay cap in seconds.
        jitter_factor: Random jitter factor (0.1 = 0-10% random addition).
    """

    max_retries: int = 3
    base_delay: float = 1.0
    max_delay: float = 64.0
    jitter_factor: float = 0.1


def _calculate_delay(
    attempt: int,
    config: RetryConfig,
    retry_after: float | None = None,
) -> float:
    """Calculate delay for a retry attempt.

    Uses exponential backoff formula:
    delay = min(base_delay * (2 ** attempt), max_delay) * (1 + random(0, jitter_factor))

    If retry_after is provided, uses max of calculated delay and retry_after.

    Args:
        attempt: Current attempt number (0-indexed, so first retry is attempt 0).
        config: Retry configuration.
        retry_after: Optional hint from the exception for how long to wait.

    Returns:
        Calculated delay in seconds.
    """
    # Calculate exponential backoff
    exponential_delay = config.base_delay * (2**attempt)

    # Cap at max_delay
    capped_delay = min(exponential_delay, config.max_delay)

    # Add jitter
    jitter = random.uniform(0, config.jitter_factor)
    delay_with_jitter = capped_delay * (1 + jitter)

    # Respect retry_after hint if provided
    if retry_after is not None:
        return max(delay_with_jitter, retry_after)

    return delay_with_jitter


def retry(
    config: RetryConfig | None = None,
    on_retry: Callable[[Exception, int], None] | None = None,
) -> Callable[[F], F]:
    """Decorator that retries a function on TransientError with exponential backoff.

    The decorator catches TransientError and its subclasses (TimeoutError,
    RateLimitError) and retries the function up to max_retries times.

    PermanentError and other exceptions are NOT caught and propagate immediately.

    Args:
        config: Retry configuration. If None, uses default from settings.
        on_retry: Optional callback called after each failed attempt.
            Receives the exception and attempt number (1-indexed).

    Returns:
        Decorated function with retry behavior.

    Example:
        @retry(RetryConfig(max_retries=3, base_delay=1.0))
        def call_api():
            response = api.request()
            if response.status == 429:
                raise RateLimitError("Rate limited", retry_after=60)
            return response

        @retry(on_retry=lambda exc, attempt: log.warning(f"Retry {attempt}: {exc}"))
        def flaky_operation():
            ...
    """
    # Load default config from settings if not provided
    if config is None:
        settings = get_settings()
        config = RetryConfig(
            max_retries=settings.max_retries,
            base_delay=settings.retry_base_delay,
        )

    def decorator(func: F) -> F:
        @wraps(func)
        def wrapper(*args: object, **kwargs: object) -> object:
            logger = get_logger(__name__)
            last_exception: TransientError | None = None

            # Total attempts = 1 initial + max_retries
            for attempt in range(config.max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except TransientError as exc:
                    last_exception = exc

                    # Check if we've exhausted retries
                    if attempt >= config.max_retries:
                        logger.warning(
                            "Max retries exceeded",
                            extra={
                                "function": func.__name__,
                                "attempt": attempt + 1,
                                "max_retries": config.max_retries,
                                "error": str(exc),
                            },
                        )
                        raise

                    # Calculate delay
                    retry_after = getattr(exc, "retry_after", None)
                    delay = _calculate_delay(attempt, config, retry_after)

                    # Log retry
                    logger.info(
                        "Retrying after transient error",
                        extra={
                            "function": func.__name__,
                            "attempt": attempt + 1,
                            "delay_seconds": delay,
                            "error": str(exc),
                            "retry_after_hint": retry_after,
                        },
                    )

                    # Call on_retry callback if provided
                    if on_retry is not None:
                        on_retry(exc, attempt + 1)

                    # Wait before retry
                    time.sleep(delay)

            # This should never be reached due to the raise in the loop,
            # but satisfy type checker
            if last_exception is not None:
                raise last_exception
            raise RuntimeError("Unexpected retry loop exit")

        return wrapper  # type: ignore[return-value]

    return decorator
