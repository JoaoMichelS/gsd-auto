"""Context management for Auto-GSD.

Provides correlation ID propagation across async boundaries.
"""
from contextvars import ContextVar
from uuid import uuid4
from contextlib import contextmanager
from typing import Generator

# Context variable for correlation ID - propagates across async calls
_correlation_id: ContextVar[str] = ContextVar("correlation_id", default="")


def get_correlation_id() -> str:
    """Get current correlation ID, or empty string if not set."""
    return _correlation_id.get()


def set_correlation_id(correlation_id: str | None = None) -> str:
    """Set correlation ID for current context.

    Args:
        correlation_id: ID to set, or None to generate new UUID

    Returns:
        The correlation ID that was set
    """
    cid = correlation_id or str(uuid4())[:8]  # Short UUID for readability
    _correlation_id.set(cid)
    return cid


@contextmanager
def correlation_context(correlation_id: str | None = None) -> Generator[str, None, None]:
    """Context manager for scoped correlation ID.

    Example:
        with correlation_context() as cid:
            logger.info("Starting task")  # Logs include cid
            await do_work()
    """
    old_id = get_correlation_id()
    new_id = set_correlation_id(correlation_id)
    try:
        yield new_id
    finally:
        _correlation_id.set(old_id)
