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


class MetricsCollector:
    """Collects and aggregates metrics across all agent instances.

    Central collection point for metrics from router, coder, qa, and design agents.
    Supports export to JSON file for persistence and analysis.

    Usage:
        collector = MetricsCollector()

        # Record metrics during operation
        collector.record_operation(
            agent_type="qa",
            agent_id="qa-123",
            latency_ms=1500.5,
            input_tokens=1000,
            output_tokens=500,
        )

        # Get summary
        summary = collector.get_summary()

        # Export to file
        collector.export_to_file(Path(".planning/metrics.json"))

    Attributes:
        _agents: Internal dictionary mapping "agent_type:agent_id" to AgentMetrics.
    """

    def __init__(self) -> None:
        """Initialize empty metrics collector."""
        self._agents: dict[str, AgentMetrics] = {}

    def _get_or_create(self, agent_type: str, agent_id: str) -> AgentMetrics:
        """Get or create metrics instance for an agent.

        Args:
            agent_type: Type of agent (router, coder, qa, design).
            agent_id: Unique identifier for this agent instance.

        Returns:
            AgentMetrics instance for the specified agent.
        """
        key = f"{agent_type}:{agent_id}"
        if key not in self._agents:
            self._agents[key] = AgentMetrics(agent_type=agent_type, agent_id=agent_id)
        return self._agents[key]

    def record_operation(
        self,
        agent_type: str,
        agent_id: str,
        latency_ms: float,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cache_read_tokens: int = 0,
        cache_write_tokens: int = 0,
        error: bool = False,
        is_transient: bool = False,
    ) -> None:
        """Record a completed operation.

        Updates metrics for the specified agent with operation results.
        Logs structured JSON for queryability.

        Args:
            agent_type: Type of agent (router, coder, qa, design).
            agent_id: Unique identifier for this agent instance.
            latency_ms: Operation latency in milliseconds.
            input_tokens: Input tokens used.
            output_tokens: Output tokens generated.
            cache_read_tokens: Tokens read from cache.
            cache_write_tokens: Tokens written to cache.
            error: Whether the operation resulted in an error.
            is_transient: If error=True, whether the error is transient.
        """
        metrics = self._get_or_create(agent_type, agent_id)
        metrics.record_latency(latency_ms)
        metrics.record_tokens(input_tokens, output_tokens, cache_read_tokens, cache_write_tokens)

        if error:
            metrics.record_error(is_transient)

        # Log as structured JSON for queryability
        logger.info(
            "agent_operation",
            agent_type=agent_type,
            agent_id=agent_id,
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            error=error,
        )

    def get_agent_metrics(self, agent_type: str, agent_id: str) -> AgentMetrics | None:
        """Get metrics for a specific agent.

        Args:
            agent_type: Type of agent.
            agent_id: Agent identifier.

        Returns:
            AgentMetrics if found, None otherwise.
        """
        key = f"{agent_type}:{agent_id}"
        return self._agents.get(key)

    def get_summary(self) -> dict[str, Any]:
        """Get aggregated summary of all metrics.

        Groups metrics by agent_type and calculates totals.

        Returns:
            Dictionary with timestamp and by_agent_type breakdown.
        """
        by_type: dict[str, dict[str, Any]] = {}

        for metrics in self._agents.values():
            if metrics.agent_type not in by_type:
                by_type[metrics.agent_type] = {
                    "total_operations": 0,
                    "total_latency_ms": 0.0,
                    "total_errors": 0,
                    "total_tokens": 0,
                    "agents": [],
                }

            summary = by_type[metrics.agent_type]
            summary["total_operations"] += metrics.operation_count
            summary["total_latency_ms"] += metrics.total_latency_ms
            summary["total_errors"] += metrics.total_errors
            summary["total_tokens"] += metrics.total_tokens
            summary["agents"].append(metrics.to_dict())

        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "by_agent_type": by_type,
        }

    def export_to_file(self, path: Path) -> None:
        """Export metrics summary to JSON file.

        Creates parent directories if needed.

        Args:
            path: Path to output JSON file.
        """
        summary = self.get_summary()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(summary, indent=2, default=str))

        logger.info(
            "metrics_exported",
            path=str(path),
            agent_count=len(self._agents),
        )

    def clear(self) -> None:
        """Reset all metrics.

        Clears all agent metrics from the collector.
        """
        self._agents.clear()


@contextmanager
def track_operation(
    collector: MetricsCollector,
    agent_type: str,
    agent_id: str,
) -> Generator[dict[str, Any], None, None]:
    """Context manager for tracking operation metrics.

    Automatically tracks latency, handles errors, and records to collector.
    Yields a context dict for caller to populate token counts.

    On TransientError: marks error=True, is_transient=True
    On PermanentError: marks error=True, is_transient=False
    Always records to collector in finally block.

    Args:
        collector: MetricsCollector to record operation to.
        agent_type: Type of agent (router, coder, qa, design).
        agent_id: Unique identifier for this agent instance.

    Yields:
        Dictionary for caller to populate with token counts:
        - input_tokens: Input tokens used
        - output_tokens: Output tokens generated
        - cache_read_tokens: Tokens read from cache
        - cache_write_tokens: Tokens written to cache

    Example:
        with track_operation(collector, "qa", "qa-123") as ctx:
            response = await cli.execute(prompt)
            ctx["input_tokens"] = response.usage.input_tokens
            ctx["output_tokens"] = response.usage.output_tokens
    """
    ctx: dict[str, Any] = {
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "error": False,
        "is_transient": False,
    }

    start = datetime.now(timezone.utc)

    try:
        yield ctx
    except TransientError:
        ctx["error"] = True
        ctx["is_transient"] = True
        raise
    except PermanentError:
        ctx["error"] = True
        ctx["is_transient"] = False
        raise
    finally:
        end = datetime.now(timezone.utc)
        latency_ms = (end - start).total_seconds() * 1000

        collector.record_operation(
            agent_type=agent_type,
            agent_id=agent_id,
            latency_ms=latency_ms,
            input_tokens=ctx["input_tokens"],
            output_tokens=ctx["output_tokens"],
            cache_read_tokens=ctx["cache_read_tokens"],
            cache_write_tokens=ctx["cache_write_tokens"],
            error=ctx["error"],
            is_transient=ctx["is_transient"],
        )
