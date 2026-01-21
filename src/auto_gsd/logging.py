"""Structured JSON logging for Auto-GSD.

All log entries are JSON with:
- timestamp (ISO 8601)
- level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
- message
- correlation_id (from context)
- logger name
- Any extra fields passed to log calls
"""
import logging
import json
import sys
from datetime import datetime, timezone
from typing import Any

from .context import get_correlation_id
from .config import get_settings


class JSONFormatter(logging.Formatter):
    """Format log records as JSON."""

    def format(self, record: logging.LogRecord) -> str:
        log_entry: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": get_correlation_id(),
        }

        # Add exception info if present
        if record.exc_info:
            log_entry["exception"] = self.formatException(record.exc_info)

        # Add any extra fields from record
        if hasattr(record, "extra_fields"):
            log_entry.update(record.extra_fields)

        return json.dumps(log_entry, default=str)


class CorrelatedLogger(logging.Logger):
    """Logger that supports extra fields via kwargs."""

    def _log(
        self,
        level: int,
        msg: object,
        args: tuple,
        exc_info: Any = None,
        extra: dict | None = None,
        stack_info: bool = False,
        stacklevel: int = 1,
        **kwargs: Any,
    ) -> None:
        # Pass any extra kwargs as extra_fields for JSON output
        if kwargs:
            extra = extra or {}
            extra["extra_fields"] = kwargs

        super()._log(
            level, msg, args,
            exc_info=exc_info,
            extra=extra,
            stack_info=stack_info,
            stacklevel=stacklevel + 1,
        )


def setup_logging(level: str | None = None) -> None:
    """Configure JSON logging for Auto-GSD.

    Args:
        level: Log level (DEBUG, INFO, etc). Defaults to config value.
    """
    # Use custom logger class
    logging.setLoggerClass(CorrelatedLogger)

    # Get level from config if not specified
    if level is None:
        level = get_settings().log_level

    # Configure root logger
    root = logging.getLogger()
    root.setLevel(level)

    # Remove existing handlers
    for handler in root.handlers[:]:
        root.removeHandler(handler)

    # Add JSON handler to stderr
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JSONFormatter())
    root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Get a logger instance.

    Args:
        name: Logger name (typically __name__)

    Returns:
        Configured logger instance that supports kwargs for extra fields.
    """
    # Ensure logger class is set before getting logger
    # This allows kwargs in log calls (e.g., logger.info("msg", agent_id="123"))
    logging.setLoggerClass(CorrelatedLogger)
    return logging.getLogger(name)
