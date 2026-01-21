"""Error classification for CLI subprocess output.

Analyzes stderr from CLI tools (Claude Code, Gemini CLI) to classify
errors as transient (retry) or permanent (fail fast).

Based on ROADMAP.md CLI Implementation Notes:
- Transient: "rate limit", "429", "timeout", "overloaded", "503"
- Permanent: "invalid api key", "permission denied", "budget exceeded"
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Pattern

from .exceptions import (
    AutoGSDError,
    TransientError,
    PermanentError,
    RateLimitError,
    TimeoutError,
    AuthenticationError,
    CLIError,
)


@dataclass
class ErrorPattern:
    """Pattern for matching error types in stderr."""
    pattern: Pattern[str]
    error_class: type[AutoGSDError]
    retry_after: float | None = None  # Optional retry hint


@dataclass
class ErrorClassifier:
    """Classifies CLI errors based on stderr pattern matching.

    Attributes:
        transient_patterns: Patterns that indicate transient errors.
        permanent_patterns: Patterns that indicate permanent errors.
        default_to_transient: If True, unknown errors are transient (safer for retry).
    """

    transient_patterns: list[ErrorPattern] = field(default_factory=list)
    permanent_patterns: list[ErrorPattern] = field(default_factory=list)
    default_to_transient: bool = True

    def __post_init__(self):
        """Initialize with default patterns if none provided."""
        if not self.transient_patterns:
            self.transient_patterns = self._default_transient_patterns()
        if not self.permanent_patterns:
            self.permanent_patterns = self._default_permanent_patterns()

    @staticmethod
    def _default_transient_patterns() -> list[ErrorPattern]:
        """Default patterns for transient errors."""
        return [
            # Rate limits
            ErrorPattern(
                re.compile(r"rate\s*limit", re.IGNORECASE),
                RateLimitError,
                retry_after=60.0,  # Default 60s for rate limits
            ),
            ErrorPattern(
                re.compile(r"\b429\b"),
                RateLimitError,
                retry_after=60.0,
            ),
            ErrorPattern(
                re.compile(r"too\s*many\s*requests", re.IGNORECASE),
                RateLimitError,
                retry_after=60.0,
            ),
            # Timeouts
            ErrorPattern(
                re.compile(r"timeout|timed?\s*out", re.IGNORECASE),
                TimeoutError,
            ),
            # Server overload
            ErrorPattern(
                re.compile(r"overloaded|overload", re.IGNORECASE),
                TransientError,
                retry_after=30.0,
            ),
            ErrorPattern(
                re.compile(r"\b503\b"),
                TransientError,
                retry_after=30.0,
            ),
            ErrorPattern(
                re.compile(r"service\s*unavailable", re.IGNORECASE),
                TransientError,
                retry_after=30.0,
            ),
            # Network issues
            ErrorPattern(
                re.compile(r"connection\s*(refused|reset|failed)", re.IGNORECASE),
                TransientError,
            ),
            ErrorPattern(
                re.compile(r"network\s*(error|unreachable)", re.IGNORECASE),
                TransientError,
            ),
            # Temporary failures
            ErrorPattern(
                re.compile(r"temporary\s*(failure|error)", re.IGNORECASE),
                TransientError,
            ),
            ErrorPattern(
                re.compile(r"try\s*again\s*later", re.IGNORECASE),
                TransientError,
                retry_after=60.0,
            ),
        ]

    @staticmethod
    def _default_permanent_patterns() -> list[ErrorPattern]:
        """Default patterns for permanent errors."""
        return [
            # Authentication
            ErrorPattern(
                re.compile(r"invalid\s*(api)?\s*key", re.IGNORECASE),
                AuthenticationError,
            ),
            ErrorPattern(
                re.compile(r"authentication\s*(failed|error)", re.IGNORECASE),
                AuthenticationError,
            ),
            ErrorPattern(
                re.compile(r"\b401\b"),
                AuthenticationError,
            ),
            ErrorPattern(
                re.compile(r"unauthorized", re.IGNORECASE),
                AuthenticationError,
            ),
            ErrorPattern(
                re.compile(r"not\s*authenticated", re.IGNORECASE),
                AuthenticationError,
            ),
            # Permission
            ErrorPattern(
                re.compile(r"permission\s*denied", re.IGNORECASE),
                PermanentError,
            ),
            ErrorPattern(
                re.compile(r"\b403\b"),
                PermanentError,
            ),
            ErrorPattern(
                re.compile(r"access\s*denied", re.IGNORECASE),
                PermanentError,
            ),
            # Budget/quota
            ErrorPattern(
                re.compile(r"budget\s*exceeded", re.IGNORECASE),
                PermanentError,
            ),
            ErrorPattern(
                re.compile(r"quota\s*exceeded", re.IGNORECASE),
                PermanentError,
            ),
            # Invalid requests
            ErrorPattern(
                re.compile(r"\b400\b.*bad\s*request", re.IGNORECASE),
                PermanentError,
            ),
            ErrorPattern(
                re.compile(r"invalid\s*(request|input|parameter)", re.IGNORECASE),
                PermanentError,
            ),
            # Not found
            ErrorPattern(
                re.compile(r"\b404\b"),
                PermanentError,
            ),
            ErrorPattern(
                re.compile(r"not\s*found", re.IGNORECASE),
                PermanentError,
            ),
        ]

    def classify(
        self,
        stderr: str,
        exit_code: int | None = None,
        command: str | None = None,
    ) -> AutoGSDError:
        """Classify an error based on stderr content.

        Args:
            stderr: Standard error output from CLI.
            exit_code: Process exit code (optional).
            command: The command that was executed (optional).

        Returns:
            Appropriate exception instance based on patterns.
        """
        # Check permanent patterns first (fail fast is safer)
        for pattern in self.permanent_patterns:
            if pattern.pattern.search(stderr):
                return pattern.error_class(
                    f"CLI error: {stderr[:200]}",
                    details={"exit_code": exit_code, "command": command},
                )

        # Check transient patterns
        for pattern in self.transient_patterns:
            if pattern.pattern.search(stderr):
                if pattern.retry_after is not None:
                    return pattern.error_class(
                        f"CLI error: {stderr[:200]}",
                        retry_after=pattern.retry_after,
                        details={"exit_code": exit_code, "command": command},
                    )
                return pattern.error_class(
                    f"CLI error: {stderr[:200]}",
                    details={"exit_code": exit_code, "command": command},
                )

        # Default behavior
        if self.default_to_transient:
            return TransientError(
                f"Unknown CLI error: {stderr[:200]}",
                details={"exit_code": exit_code, "command": command},
            )
        return CLIError(
            f"CLI error: {stderr[:200]}",
            exit_code=exit_code,
            stderr=stderr,
            command=command,
        )

    def is_transient(self, stderr: str) -> bool:
        """Quick check if error appears transient."""
        error = self.classify(stderr)
        return isinstance(error, TransientError)


# Default classifier instance
_default_classifier = ErrorClassifier()


def classify_error(
    stderr: str,
    exit_code: int | None = None,
    command: str | None = None,
) -> AutoGSDError:
    """Classify CLI error using default classifier.

    Args:
        stderr: Standard error output from CLI.
        exit_code: Process exit code (optional).
        command: The command that was executed (optional).

    Returns:
        Appropriate exception instance.

    Examples:
        >>> classify_error("Error: rate limit exceeded")
        RateLimitError(...)

        >>> classify_error("Error: invalid api key")
        AuthenticationError(...)
    """
    return _default_classifier.classify(stderr, exit_code, command)


def is_transient_error(stderr: str) -> bool:
    """Quick check if error appears transient.

    Args:
        stderr: Standard error output from CLI.

    Returns:
        True if error should be retried, False otherwise.
    """
    return _default_classifier.is_transient(stderr)
