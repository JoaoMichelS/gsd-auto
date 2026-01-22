"""Metrics collection infrastructure for Auto-GSD observability.

Provides per-agent metrics tracking for latency, error rates, and token usage.
Implements OBS-01 requirement for monitoring and debugging agent performance.

This module handles:
- AgentMetrics dataclass for per-agent metrics tracking
- MetricsCollector for aggregating metrics across agents
- track_operation context manager for automatic metrics recording

Pattern based on existing tracing.py and logging.py for consistency.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator
import json

from .logging import get_logger
from .exceptions import TransientError, PermanentError

logger = get_logger(__name__)


@dataclass
class AgentMetrics:
    """Metrics for a single agent instance.

    Tracks latency, errors, and token usage per agent.
    Designed for aggregation by MetricsCollector.

    Attributes:
        agent_type: Type of agent (router, coder, qa, design).
        agent_id: Unique identifier for this agent instance.
        total_latency_ms: Cumulative latency in milliseconds.
        operation_count: Number of operations recorded.
        min_latency_ms: Minimum latency observed.
        max_latency_ms: Maximum latency observed.
        total_errors: Total number of errors.
        transient_errors: Count of transient (retryable) errors.
        permanent_errors: Count of permanent (non-retryable) errors.
        total_input_tokens: Cumulative input tokens used.
        total_output_tokens: Cumulative output tokens used.
        total_cache_read_tokens: Cumulative cache read tokens.
        total_cache_write_tokens: Cumulative cache write tokens.
        first_operation: ISO timestamp of first operation.
        last_operation: ISO timestamp of last operation.
    """

    agent_type: str
    agent_id: str

    # Latency tracking
    total_latency_ms: float = 0.0
    operation_count: int = 0
    min_latency_ms: float = field(default_factory=lambda: float("inf"))
    max_latency_ms: float = 0.0

    # Error tracking
    total_errors: int = 0
    transient_errors: int = 0
    permanent_errors: int = 0

    # Token tracking
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_cache_read_tokens: int = 0
    total_cache_write_tokens: int = 0

    # Timestamps
    first_operation: str | None = None
    last_operation: str | None = None

    def record_latency(self, latency_ms: float) -> None:
        """Record a latency measurement.

        Updates operation count, total latency, min/max latency,
        and timestamps.

        Args:
            latency_ms: Latency in milliseconds for this operation.
        """
        self.operation_count += 1
        self.total_latency_ms += latency_ms
        self.min_latency_ms = min(self.min_latency_ms, latency_ms)
        self.max_latency_ms = max(self.max_latency_ms, latency_ms)

        now = datetime.now(timezone.utc).isoformat()
        if self.first_operation is None:
            self.first_operation = now
        self.last_operation = now

    def record_error(self, is_transient: bool) -> None:
        """Record an error occurrence.

        Args:
            is_transient: True if error is transient (retryable),
                         False if permanent.
        """
        self.total_errors += 1
        if is_transient:
            self.transient_errors += 1
        else:
            self.permanent_errors += 1

    def record_tokens(
        self,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cache_read: int = 0,
        cache_write: int = 0,
    ) -> None:
        """Record token usage.

        Args:
            input_tokens: Input tokens used.
            output_tokens: Output tokens generated.
            cache_read: Tokens read from cache.
            cache_write: Tokens written to cache.
        """
        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens
        self.total_cache_read_tokens += cache_read
        self.total_cache_write_tokens += cache_write

    @property
    def avg_latency_ms(self) -> float:
        """Calculate average latency in milliseconds.

        Returns:
            Average latency, or 0.0 if no operations recorded.
        """
        if self.operation_count == 0:
            return 0.0
        return self.total_latency_ms / self.operation_count

    @property
    def error_rate(self) -> float:
        """Calculate error rate as percentage.

        Returns:
            Error rate percentage (0-100), or 0.0 if no operations.
        """
        if self.operation_count == 0:
            return 0.0
        return (self.total_errors / self.operation_count) * 100

    @property
    def total_tokens(self) -> int:
        """Total tokens used (input + output).

        Returns:
            Sum of input and output tokens.
        """
        return self.total_input_tokens + self.total_output_tokens

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for JSON serialization.

        Returns:
            Dictionary with all metrics in structured format.
        """
        return {
            "agent_type": self.agent_type,
            "agent_id": self.agent_id,
            "latency": {
                "total_ms": self.total_latency_ms,
                "avg_ms": self.avg_latency_ms,
                "min_ms": self.min_latency_ms if self.min_latency_ms != float("inf") else None,
                "max_ms": self.max_latency_ms,
                "operation_count": self.operation_count,
            },
            "errors": {
                "total": self.total_errors,
                "transient": self.transient_errors,
                "permanent": self.permanent_errors,
                "rate_percent": self.error_rate,
            },
            "tokens": {
                "input": self.total_input_tokens,
                "output": self.total_output_tokens,
                "cache_read": self.total_cache_read_tokens,
                "cache_write": self.total_cache_write_tokens,
                "total": self.total_tokens,
            },
            "timestamps": {
                "first_operation": self.first_operation,
                "last_operation": self.last_operation,
            },
        }
