"""Tests for auto_gsd.error_classifier module."""
import pytest

from auto_gsd.error_classifier import (
    classify_error,
    is_transient_error,
    ErrorClassifier,
    ErrorPattern,
)
from auto_gsd.exceptions import (
    TransientError,
    PermanentError,
    RateLimitError,
    TimeoutError,
    AuthenticationError,
)


class TestClassifyError:
    """Test classify_error function."""

    # Transient errors - should retry

    def test_rate_limit_is_transient(self):
        """Rate limit errors are transient."""
        error = classify_error("Error: rate limit exceeded")
        assert isinstance(error, RateLimitError)
        assert isinstance(error, TransientError)

    def test_429_is_transient(self):
        """HTTP 429 is transient."""
        error = classify_error("HTTP 429: Too Many Requests")
        assert isinstance(error, RateLimitError)

    def test_timeout_is_transient(self):
        """Timeout errors are transient."""
        error = classify_error("Connection timed out")
        assert isinstance(error, TimeoutError)
        assert isinstance(error, TransientError)

    def test_overloaded_is_transient(self):
        """Server overloaded errors are transient."""
        error = classify_error("Server is overloaded, please try again")
        assert isinstance(error, TransientError)

    def test_503_is_transient(self):
        """HTTP 503 is transient."""
        error = classify_error("HTTP 503 Service Unavailable")
        assert isinstance(error, TransientError)

    def test_connection_refused_is_transient(self):
        """Connection refused is transient."""
        error = classify_error("Connection refused")
        assert isinstance(error, TransientError)

    def test_try_again_later_is_transient(self):
        """'Try again later' messages are transient."""
        error = classify_error("Please try again later")
        assert isinstance(error, TransientError)

    # Permanent errors - should NOT retry

    def test_invalid_api_key_is_permanent(self):
        """Invalid API key is permanent."""
        error = classify_error("Error: invalid api key")
        assert isinstance(error, AuthenticationError)
        assert isinstance(error, PermanentError)

    def test_401_is_permanent(self):
        """HTTP 401 is permanent."""
        error = classify_error("HTTP 401 Unauthorized")
        assert isinstance(error, AuthenticationError)

    def test_authentication_failed_is_permanent(self):
        """Authentication failed is permanent."""
        error = classify_error("Authentication failed: bad credentials")
        assert isinstance(error, AuthenticationError)

    def test_permission_denied_is_permanent(self):
        """Permission denied is permanent."""
        error = classify_error("Permission denied for this operation")
        assert isinstance(error, PermanentError)

    def test_403_is_permanent(self):
        """HTTP 403 is permanent."""
        error = classify_error("HTTP 403 Forbidden")
        assert isinstance(error, PermanentError)

    def test_budget_exceeded_is_permanent(self):
        """Budget exceeded is permanent."""
        error = classify_error("Error: budget exceeded")
        assert isinstance(error, PermanentError)

    def test_quota_exceeded_is_permanent(self):
        """Quota exceeded is permanent."""
        error = classify_error("API quota exceeded for today")
        assert isinstance(error, PermanentError)

    def test_404_is_permanent(self):
        """HTTP 404 is permanent."""
        error = classify_error("HTTP 404 Not Found")
        assert isinstance(error, PermanentError)


class TestRetryAfterHint:
    """Test retry_after hint extraction."""

    def test_rate_limit_has_retry_after(self):
        """Rate limit errors include retry_after hint."""
        error = classify_error("rate limit exceeded")
        assert isinstance(error, RateLimitError)
        assert error.retry_after is not None
        assert error.retry_after >= 60.0  # Default 60s

    def test_overload_has_retry_after(self):
        """Overload errors include retry_after hint."""
        error = classify_error("server overloaded")
        assert isinstance(error, TransientError)
        assert error.retry_after is not None
        assert error.retry_after >= 30.0  # Default 30s

    def test_timeout_no_retry_after(self):
        """Timeout errors don't have specific retry_after."""
        error = classify_error("connection timeout")
        assert isinstance(error, TimeoutError)
        assert error.retry_after is None


class TestDefaultBehavior:
    """Test default classification behavior."""

    def test_unknown_error_is_transient_by_default(self):
        """Unknown errors default to transient (safer for retry)."""
        error = classify_error("some unknown error message xyz123")
        assert isinstance(error, TransientError)

    def test_can_disable_default_transient(self):
        """Can configure to not default to transient."""
        classifier = ErrorClassifier(default_to_transient=False)
        error = classifier.classify("unknown error xyz")
        # Should not be TransientError when default disabled
        assert not isinstance(error, TransientError) or type(error) != TransientError


class TestIsTransientError:
    """Test is_transient_error helper."""

    def test_rate_limit_is_transient(self):
        """Rate limit returns True."""
        assert is_transient_error("rate limit exceeded") is True

    def test_invalid_key_is_not_transient(self):
        """Invalid API key returns False."""
        assert is_transient_error("invalid api key") is False

    def test_unknown_is_transient(self):
        """Unknown errors are transient by default."""
        assert is_transient_error("some random error") is True


class TestCLISpecificPatterns:
    """Test patterns specific to Claude Code and Gemini CLI."""

    def test_claude_code_rate_limit(self):
        """Claude Code rate limit pattern."""
        stderr = "Error: Rate limit exceeded. Please wait before retrying."
        error = classify_error(stderr)
        assert isinstance(error, RateLimitError)

    def test_claude_code_not_authenticated(self):
        """Claude Code authentication error."""
        stderr = "Error: Not authenticated. Please run 'claude login'"
        error = classify_error(stderr)
        assert isinstance(error, AuthenticationError)

    def test_gemini_rate_limit(self):
        """Gemini CLI rate limit pattern."""
        stderr = "429 Too Many Requests: rate limit"
        error = classify_error(stderr)
        assert isinstance(error, RateLimitError)

    def test_gemini_overloaded(self):
        """Gemini CLI overload pattern."""
        stderr = "Error: Model is temporarily overloaded"
        error = classify_error(stderr)
        assert isinstance(error, TransientError)


class TestErrorDetails:
    """Test error details are captured."""

    def test_exit_code_in_details(self):
        """Exit code is captured in details."""
        error = classify_error("rate limit", exit_code=1)
        assert error.details.get("exit_code") == 1

    def test_command_in_details(self):
        """Command is captured in details."""
        error = classify_error("timeout", command="claude -p 'test'")
        assert error.details.get("command") == "claude -p 'test'"

    def test_stderr_truncated_in_message(self):
        """Long stderr is truncated in message."""
        long_stderr = "x" * 500
        error = classify_error(long_stderr)
        # Message should be truncated, not include full 500 chars
        assert len(str(error)) < 500


class TestCustomPatterns:
    """Test custom pattern configuration."""

    def test_add_custom_transient_pattern(self):
        """Can add custom transient pattern."""
        import re

        custom_pattern = ErrorPattern(
            pattern=re.compile(r"custom_transient", re.IGNORECASE),
            error_class=TransientError,
        )
        classifier = ErrorClassifier(
            transient_patterns=[custom_pattern],
            permanent_patterns=[],
        )

        error = classifier.classify("custom_transient error occurred")
        assert isinstance(error, TransientError)

    def test_add_custom_permanent_pattern(self):
        """Can add custom permanent pattern."""
        import re

        custom_pattern = ErrorPattern(
            pattern=re.compile(r"custom_permanent", re.IGNORECASE),
            error_class=PermanentError,
        )
        classifier = ErrorClassifier(
            transient_patterns=[],
            permanent_patterns=[custom_pattern],
            default_to_transient=False,
        )

        error = classifier.classify("custom_permanent error")
        assert isinstance(error, PermanentError)
