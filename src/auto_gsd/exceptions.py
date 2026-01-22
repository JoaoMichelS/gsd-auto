"""Auto-GSD exception hierarchy.

Error classification for retry and escalation decisions:

- TransientError: Retry with backoff (rate limits, timeouts, temporary failures)
- PermanentError: Fail fast (invalid config, auth errors, resource not found)

This classification is fundamental to RELY-02 (retry with exponential backoff)
and enables the orchestrator to decide whether to retry or escalate to human.
"""

from __future__ import annotations


class AutoGSDError(Exception):
    """Base exception for all Auto-GSD errors.

    All Auto-GSD exceptions inherit from this class, making it easy to
    catch any Auto-GSD error with a single except clause.

    Attributes:
        message: Human-readable error description.
        details: Optional dictionary with additional context for debugging.
    """

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        """Initialize AutoGSDError.

        Args:
            message: Human-readable error description.
            details: Optional dictionary with additional context.
        """
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def __str__(self) -> str:
        """Return string representation with optional details."""
        if self.details:
            return f"{self.message} | details={self.details}"
        return self.message

    def __repr__(self) -> str:
        """Return detailed representation for debugging."""
        return f"{self.__class__.__name__}({self.message!r}, details={self.details!r})"


class ConfigurationError(AutoGSDError):
    """Configuration is invalid or missing.

    Raised when:
    - Required configuration values are missing
    - Configuration values fail validation
    - Config file is malformed

    This is a permanent error - retrying won't help.
    """

    pass


class TransientError(AutoGSDError):
    """Temporary failure - should retry with exponential backoff.

    Examples:
    - Rate limits (HTTP 429)
    - Request timeouts
    - Server overload (HTTP 503)
    - Temporary network issues
    - CLI subprocess killed by signal

    Attributes:
        retry_after: Optional hint for how long to wait before retry (seconds).
    """

    def __init__(
        self,
        message: str,
        *,
        retry_after: float | None = None,
        details: dict | None = None,
    ) -> None:
        """Initialize TransientError.

        Args:
            message: Human-readable error description.
            retry_after: Optional seconds to wait before retry.
            details: Optional dictionary with additional context.
        """
        super().__init__(message, details=details)
        self.retry_after = retry_after

    def __repr__(self) -> str:
        """Return detailed representation for debugging."""
        return (
            f"{self.__class__.__name__}({self.message!r}, "
            f"retry_after={self.retry_after!r}, details={self.details!r})"
        )


class PermanentError(AutoGSDError):
    """Permanent failure - should NOT retry.

    Examples:
    - Invalid API key (HTTP 401)
    - Resource not found (HTTP 404)
    - Permission denied (HTTP 403)
    - Invalid request format (HTTP 400)
    - Task fundamentally impossible

    These errors indicate something is wrong with the request itself,
    not a temporary service issue. Retrying will not help.
    """

    pass


class CLIError(AutoGSDError):
    """Error from CLI subprocess execution.

    Raised when a CLI subprocess (Claude Code, Gemini CLI, etc.) fails.
    Captures exit code and stderr for debugging.

    Attributes:
        exit_code: Process exit code (None if process didn't complete).
        stderr: Standard error output from the process.
        command: The command that was executed (optional).
    """

    def __init__(
        self,
        message: str,
        *,
        exit_code: int | None = None,
        stderr: str | None = None,
        command: str | None = None,
        details: dict | None = None,
    ) -> None:
        """Initialize CLIError.

        Args:
            message: Human-readable error description.
            exit_code: Process exit code.
            stderr: Standard error output.
            command: The command that was executed.
            details: Optional dictionary with additional context.
        """
        super().__init__(message, details=details)
        self.exit_code = exit_code
        self.stderr = stderr
        self.command = command

    def __repr__(self) -> str:
        """Return detailed representation for debugging."""
        return (
            f"{self.__class__.__name__}({self.message!r}, "
            f"exit_code={self.exit_code!r}, stderr={self.stderr!r}, "
            f"command={self.command!r}, details={self.details!r})"
        )


class TimeoutError(TransientError):  # noqa: A001 (shadows builtin intentionally)
    """Operation timed out - transient, should retry.

    Raised when an operation exceeds its configured timeout.
    This is a TransientError because timeouts are often temporary
    and the operation may succeed on retry.

    Note: This intentionally shadows the builtin TimeoutError for
    consistency with the Auto-GSD exception hierarchy.
    """

    pass


class RateLimitError(TransientError):
    """Rate limit exceeded - should retry after delay.

    Raised when an API or CLI returns a rate limit error.
    The retry_after attribute should be set based on the
    rate limit reset time if available.
    """

    pass


class AuthenticationError(PermanentError):
    """Authentication failed - invalid or expired credentials.

    Raised when:
    - API key is invalid
    - API key has expired
    - CLI is not authenticated

    This is a permanent error requiring human intervention
    to provide valid credentials.
    """

    pass


class TaskError(AutoGSDError):
    """Error during task execution.

    Base class for task-related errors. Subclasses indicate
    whether the error is transient or permanent.

    Attributes:
        task_id: Identifier of the failed task.
        phase: Phase the task belongs to (optional).
        plan: Plan the task belongs to (optional).
    """

    def __init__(
        self,
        message: str,
        *,
        task_id: str | None = None,
        phase: str | None = None,
        plan: str | None = None,
        details: dict | None = None,
    ) -> None:
        """Initialize TaskError.

        Args:
            message: Human-readable error description.
            task_id: Identifier of the failed task.
            phase: Phase the task belongs to.
            plan: Plan the task belongs to.
            details: Optional dictionary with additional context.
        """
        super().__init__(message, details=details)
        self.task_id = task_id
        self.phase = phase
        self.plan = plan

    def __repr__(self) -> str:
        """Return detailed representation for debugging."""
        return (
            f"{self.__class__.__name__}({self.message!r}, "
            f"task_id={self.task_id!r}, phase={self.phase!r}, "
            f"plan={self.plan!r}, details={self.details!r})"
        )


class EscalationRequired(PermanentError):
    """Human escalation required - autonomous loop cannot proceed.

    Raised when the system has exhausted retries or encountered
    an issue that requires human decision-making.

    This triggers the escalation mechanism defined in COORD-03.

    Attributes:
        reason: Why escalation is needed.
        attempts: Number of attempts made before escalation.
        context: Additional context for the human.
    """

    def __init__(
        self,
        message: str,
        *,
        reason: str | None = None,
        attempts: int = 0,
        context: dict | None = None,
        details: dict | None = None,
    ) -> None:
        """Initialize EscalationRequired.

        Args:
            message: Human-readable error description.
            reason: Why escalation is needed.
            attempts: Number of attempts made.
            context: Additional context for the human.
            details: Optional dictionary with additional context.
        """
        super().__init__(message, details=details)
        self.reason = reason
        self.attempts = attempts
        self.context = context or {}

    def __repr__(self) -> str:
        """Return detailed representation for debugging."""
        return (
            f"{self.__class__.__name__}({self.message!r}, "
            f"reason={self.reason!r}, attempts={self.attempts!r}, "
            f"context={self.context!r}, details={self.details!r})"
        )


class HandoffValidationError(AutoGSDError):
    """Validation failed at an agent handoff boundary.

    Raised when data passed between agents fails schema validation.
    This is a permanent error - the caller must fix the data format.

    Used by COORD-03 validation gates to ensure clean agent handoffs.

    Attributes:
        gate: Name of the validation gate that failed.
        schema: Name of the Pydantic schema that was violated.
        errors: List of validation errors from Pydantic.
    """

    def __init__(
        self,
        message: str,
        *,
        gate: str,
        schema: str,
        errors: list[dict],
        details: dict | None = None,
    ) -> None:
        """Initialize HandoffValidationError.

        Args:
            message: Human-readable error description.
            gate: Name of the validation gate that failed.
            schema: Name of the Pydantic schema that was violated.
            errors: List of validation errors from Pydantic.
            details: Optional dictionary with additional context.
        """
        super().__init__(message, details=details)
        self.gate = gate
        self.schema = schema
        self.errors = errors

    def __str__(self) -> str:
        """Return formatted error message with validation details."""
        error_summary = "; ".join(
            f"{e.get('loc', ['unknown'])}: {e.get('msg', 'unknown error')}"
            for e in self.errors[:3]  # Limit to first 3 errors
        )
        more = f" (+{len(self.errors) - 3} more)" if len(self.errors) > 3 else ""
        return f"Validation failed at gate '{self.gate}' ({self.schema}): {error_summary}{more}"

    def __repr__(self) -> str:
        """Return detailed representation for debugging."""
        return (
            f"{self.__class__.__name__}({self.message!r}, "
            f"gate={self.gate!r}, schema={self.schema!r}, "
            f"errors={self.errors!r}, details={self.details!r})"
        )
