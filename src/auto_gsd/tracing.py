"""Span-based tracing for Auto-GSD orchestration.

Provides lightweight tracing with parent-child span relationships,
extending existing context.py pattern. Implements COORD-07: audit trail.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Generator
from uuid import uuid4

from .context import get_correlation_id
from .logging import get_logger

logger = get_logger(__name__)

# Context variable for current span - enables nested spans
_current_span: ContextVar["Span | None"] = ContextVar("current_span", default=None)


def get_current_span() -> "Span | None":
    """Get the current span from context, or None if not in a traced context."""
    return _current_span.get()


def set_current_span(span: "Span | None") -> None:
    """Set the current span in context."""
    _current_span.set(span)


@dataclass
class Span:
    """A tracing span representing a timed operation.

    Spans can nest to form parent-child relationships, enabling
    hierarchical tracing of complex operations.

    Attributes:
        span_id: Unique 8-character ID for this span.
        name: Human-readable operation name.
        parent_id: span_id of parent span, if nested.
        start_time: ISO timestamp when span started.
        end_time: ISO timestamp when span ended (None if still open).
        attributes: Key-value metadata attached to span.
        events: List of timestamped events within the span.
    """
    span_id: str
    name: str
    parent_id: str | None = None
    start_time: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    end_time: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)

    def add_event(self, name: str, **attrs: Any) -> None:
        """Add a timestamped event to this span.

        Args:
            name: Event name.
            **attrs: Additional event attributes.
        """
        self.events.append({
            "name": name,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            **attrs,
        })

    def end(self) -> None:
        """Mark this span as ended by setting end_time."""
        self.end_time = datetime.now(timezone.utc).isoformat()

    def duration_ms(self) -> float | None:
        """Calculate span duration in milliseconds.

        Returns:
            Duration in milliseconds, or None if span is not ended.
        """
        if self.end_time is None:
            return None

        start = datetime.fromisoformat(self.start_time)
        end = datetime.fromisoformat(self.end_time)
        delta = end - start
        return delta.total_seconds() * 1000

    def to_dict(self) -> dict[str, Any]:
        """Serialize span to dictionary for JSON output.

        Returns:
            Dictionary representation of span.
        """
        return {
            "span_id": self.span_id,
            "name": self.name,
            "parent_id": self.parent_id,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration_ms": self.duration_ms(),
            "attributes": self.attributes,
            "events": self.events,
        }


@contextmanager
def trace_span(name: str, **attributes: Any) -> Generator[Span, None, None]:
    """Context manager for creating a traced span.

    Creates a new span, sets it as current, logs start/end events,
    and restores the previous span on exit.

    Args:
        name: Operation name for this span.
        **attributes: Additional attributes to attach to span.

    Yields:
        The active Span object.

    Example:
        with trace_span("process_task", task_id="123") as span:
            span.add_event("validation_complete")
            do_work()
    """
    parent = get_current_span()
    span = Span(
        span_id=str(uuid4())[:8],
        name=name,
        parent_id=parent.span_id if parent else None,
        attributes=attributes,
    )

    # Set as current span
    token = _current_span.set(span)

    # Log span start with correlation ID
    logger.info(
        "span_start",
        span_id=span.span_id,
        name=name,
        parent_id=span.parent_id,
        correlation_id=get_correlation_id(),
        **attributes,
    )

    try:
        yield span
    finally:
        # End span and calculate duration
        span.end()
        duration = span.duration_ms()

        # Log span end
        logger.info(
            "span_end",
            span_id=span.span_id,
            name=name,
            parent_id=span.parent_id,
            correlation_id=get_correlation_id(),
            duration_ms=duration,
        )

        # Restore previous span
        _current_span.reset(token)
