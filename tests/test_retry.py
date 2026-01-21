"""Tests for auto_gsd.retry module."""

import pytest
from unittest.mock import Mock, patch

from auto_gsd.retry import retry, RetryConfig, _calculate_delay
from auto_gsd.exceptions import (
    TransientError,
    PermanentError,
    RateLimitError,
    TimeoutError,
)


class TestRetryConfig:
    """Test RetryConfig dataclass."""

    def test_default_values(self):
        """RetryConfig has sensible defaults."""
        config = RetryConfig()
        assert config.max_retries == 3
        assert config.base_delay == 1.0
        assert config.max_delay == 64.0
        assert config.jitter_factor == 0.1

    def test_custom_values(self):
        """RetryConfig accepts custom values."""
        config = RetryConfig(
            max_retries=5,
            base_delay=2.0,
            max_delay=120.0,
            jitter_factor=0.2,
        )
        assert config.max_retries == 5
        assert config.base_delay == 2.0
        assert config.max_delay == 120.0
        assert config.jitter_factor == 0.2


class TestCalculateDelay:
    """Test delay calculation function."""

    def test_exponential_growth(self):
        """Delay grows exponentially with attempt number."""
        config = RetryConfig(base_delay=1.0, max_delay=100.0, jitter_factor=0)

        # Attempt 0: 1 * 2^0 = 1
        assert _calculate_delay(0, config) == 1.0
        # Attempt 1: 1 * 2^1 = 2
        assert _calculate_delay(1, config) == 2.0
        # Attempt 2: 1 * 2^2 = 4
        assert _calculate_delay(2, config) == 4.0
        # Attempt 3: 1 * 2^3 = 8
        assert _calculate_delay(3, config) == 8.0

    def test_max_delay_cap(self):
        """Delay is capped at max_delay."""
        config = RetryConfig(base_delay=10.0, max_delay=20.0, jitter_factor=0)

        # Attempt 0: 10 * 2^0 = 10 (under cap)
        assert _calculate_delay(0, config) == 10.0
        # Attempt 1: 10 * 2^1 = 20 (at cap)
        assert _calculate_delay(1, config) == 20.0
        # Attempt 2: 10 * 2^2 = 40 -> capped to 20
        assert _calculate_delay(2, config) == 20.0

    def test_jitter_adds_randomness(self):
        """Jitter factor adds random variation to delay."""
        config = RetryConfig(base_delay=1.0, max_delay=100.0, jitter_factor=0.5)

        # With 50% jitter, delay should be between base and base * 1.5
        delays = [_calculate_delay(0, config) for _ in range(100)]
        assert all(1.0 <= d <= 1.5 for d in delays)
        # Should have some variation
        assert len(set(delays)) > 1

    def test_retry_after_respected(self):
        """retry_after hint is used when larger than calculated delay."""
        config = RetryConfig(base_delay=1.0, max_delay=100.0, jitter_factor=0)

        # retry_after larger than calculated
        assert _calculate_delay(0, config, retry_after=10.0) == 10.0

        # retry_after smaller than calculated (use calculated)
        delay = _calculate_delay(5, config, retry_after=1.0)  # 1 * 2^5 = 32
        assert delay == 32.0


class TestRetryDecorator:
    """Test retry decorator behavior."""

    def test_no_retry_on_success(self):
        """Function succeeds on first try - no retries."""
        call_count = 0

        @retry(RetryConfig(max_retries=3, base_delay=0.01))
        def succeeds():
            nonlocal call_count
            call_count += 1
            return "success"

        result = succeeds()
        assert result == "success"
        assert call_count == 1

    def test_retry_on_transient_error(self):
        """TransientError triggers retry."""
        attempts = []

        @retry(RetryConfig(max_retries=3, base_delay=0.01))
        def fails_twice():
            attempts.append(1)
            if len(attempts) < 3:
                raise TransientError("Temporary failure")
            return "success"

        result = fails_twice()
        assert result == "success"
        assert len(attempts) == 3

    def test_no_retry_on_permanent_error(self):
        """PermanentError does not retry."""
        attempts = []

        @retry(RetryConfig(max_retries=3, base_delay=0.01))
        def fails_permanent():
            attempts.append(1)
            raise PermanentError("Invalid credentials")

        with pytest.raises(PermanentError):
            fails_permanent()

        assert len(attempts) == 1  # Only one attempt

    def test_no_retry_on_other_exceptions(self):
        """Non-AutoGSD exceptions do not retry."""
        attempts = []

        @retry(RetryConfig(max_retries=3, base_delay=0.01))
        def raises_value_error():
            attempts.append(1)
            raise ValueError("Something wrong")

        with pytest.raises(ValueError):
            raises_value_error()

        assert len(attempts) == 1  # Only one attempt

    def test_max_retries_exceeded(self):
        """Raises after max retries exceeded."""
        attempts = []

        @retry(RetryConfig(max_retries=2, base_delay=0.01))
        def always_fails():
            attempts.append(1)
            raise TransientError("Always fails")

        with pytest.raises(TransientError):
            always_fails()

        assert len(attempts) == 3  # Initial + 2 retries

    def test_respects_retry_after(self):
        """Uses retry_after hint when provided."""
        @retry(RetryConfig(max_retries=1, base_delay=0.01, jitter_factor=0))
        def fails_with_retry_after():
            raise RateLimitError("Rate limited", retry_after=0.05)

        with patch("auto_gsd.retry.time.sleep") as mock_sleep:
            with pytest.raises(RateLimitError):
                fails_with_retry_after()

            # Should use retry_after (0.05) not base_delay (0.01)
            assert mock_sleep.call_count == 1
            actual_delay = mock_sleep.call_args[0][0]
            assert actual_delay >= 0.05  # At least retry_after

    def test_exponential_backoff(self):
        """Delays increase exponentially."""
        @retry(RetryConfig(max_retries=3, base_delay=1.0, max_delay=100.0, jitter_factor=0))
        def always_fails():
            raise TransientError("Fail")

        with patch("auto_gsd.retry.time.sleep") as mock_sleep:
            with pytest.raises(TransientError):
                always_fails()

            # Delays should be: 1, 2, 4 (exponential)
            assert mock_sleep.call_count == 3
            delays = [call[0][0] for call in mock_sleep.call_args_list]
            assert delays[0] == 1.0
            assert delays[1] == 2.0
            assert delays[2] == 4.0

    def test_max_delay_cap(self):
        """Delay is capped at max_delay."""
        @retry(RetryConfig(max_retries=5, base_delay=10.0, max_delay=20.0, jitter_factor=0))
        def always_fails():
            raise TransientError("Fail")

        with patch("auto_gsd.retry.time.sleep") as mock_sleep:
            with pytest.raises(TransientError):
                always_fails()

            delays = [call[0][0] for call in mock_sleep.call_args_list]
            # All delays should be <= max_delay
            assert all(d <= 20.0 for d in delays)
            # Verify capping happens: 10, 20, 20, 20, 20
            assert delays == [10.0, 20.0, 20.0, 20.0, 20.0]

    def test_jitter_adds_randomness(self):
        """Jitter factor adds random variation."""
        @retry(RetryConfig(max_retries=2, base_delay=1.0, jitter_factor=0.5))
        def always_fails():
            raise TransientError("Fail")

        with patch("auto_gsd.retry.time.sleep") as mock_sleep:
            with pytest.raises(TransientError):
                always_fails()

            delays = [call[0][0] for call in mock_sleep.call_args_list]
            # With 50% jitter, delays should be between base and base*1.5
            # First delay: attempt 0 -> base * 2^0 = 1.0 -> [1.0, 1.5]
            assert 1.0 <= delays[0] <= 1.5
            # Second delay: attempt 1 -> base * 2^1 = 2.0 -> [2.0, 3.0]
            assert 2.0 <= delays[1] <= 3.0

    def test_on_retry_callback(self):
        """Calls on_retry callback after each failure."""
        callback_calls = []

        def on_retry(exc, attempt):
            callback_calls.append((str(exc), attempt))

        @retry(RetryConfig(max_retries=2, base_delay=0.01), on_retry=on_retry)
        def fails_twice():
            if len(callback_calls) < 2:
                raise TransientError("Temporary")
            return "success"

        result = fails_twice()
        assert result == "success"
        assert len(callback_calls) == 2
        assert callback_calls[0][1] == 1
        assert callback_calls[1][1] == 2

    def test_on_retry_callback_receives_exception(self):
        """on_retry callback receives the actual exception."""
        received_exceptions = []

        def on_retry(exc, attempt):
            received_exceptions.append(exc)

        @retry(RetryConfig(max_retries=1, base_delay=0.01), on_retry=on_retry)
        def fails_always():
            raise TransientError("Specific message")

        with pytest.raises(TransientError):
            fails_always()

        assert len(received_exceptions) == 1
        assert isinstance(received_exceptions[0], TransientError)
        assert "Specific message" in str(received_exceptions[0])

    def test_preserves_function_metadata(self):
        """Decorated function preserves original metadata."""
        @retry()
        def my_function():
            """My docstring."""
            pass

        assert my_function.__name__ == "my_function"
        assert my_function.__doc__ == "My docstring."

    def test_returns_correct_value(self):
        """Decorated function returns the correct value."""
        @retry()
        def returns_dict():
            return {"key": "value", "count": 42}

        result = returns_dict()
        assert result == {"key": "value", "count": 42}

    def test_passes_arguments(self):
        """Arguments are passed to the decorated function."""
        @retry()
        def add_numbers(a, b, *, multiplier=1):
            return (a + b) * multiplier

        assert add_numbers(2, 3) == 5
        assert add_numbers(2, 3, multiplier=2) == 10


class TestRetryWithSubclasses:
    """Test retry with exception subclasses."""

    def test_retries_timeout_error(self):
        """TimeoutError (TransientError subclass) triggers retry."""
        attempts = []

        @retry(RetryConfig(max_retries=2, base_delay=0.01))
        def timeout_once():
            attempts.append(1)
            if len(attempts) < 2:
                raise TimeoutError("Timed out")
            return "ok"

        result = timeout_once()
        assert result == "ok"
        assert len(attempts) == 2

    def test_retries_rate_limit_error(self):
        """RateLimitError (TransientError subclass) triggers retry."""
        attempts = []

        @retry(RetryConfig(max_retries=2, base_delay=0.01))
        def rate_limited_once():
            attempts.append(1)
            if len(attempts) < 2:
                raise RateLimitError("Rate limited")
            return "ok"

        result = rate_limited_once()
        assert result == "ok"
        assert len(attempts) == 2

    def test_rate_limit_with_retry_after(self):
        """RateLimitError with retry_after is respected."""
        attempts = []

        @retry(RetryConfig(max_retries=2, base_delay=0.01, jitter_factor=0))
        def rate_limited_with_hint():
            attempts.append(1)
            if len(attempts) < 2:
                raise RateLimitError("Rate limited", retry_after=0.1)
            return "ok"

        with patch("auto_gsd.retry.time.sleep") as mock_sleep:
            result = rate_limited_with_hint()

        assert result == "ok"
        assert len(attempts) == 2
        # Should have waited at least retry_after (0.1s)
        assert mock_sleep.call_args[0][0] >= 0.1


class TestRetryDefaultConfig:
    """Test retry with default config from settings."""

    def test_uses_settings_when_no_config(self):
        """Uses settings values when no config provided."""
        call_count = 0

        @retry()  # No config - uses defaults from settings
        def succeeds():
            nonlocal call_count
            call_count += 1
            return "ok"

        result = succeeds()
        assert result == "ok"
        assert call_count == 1

    def test_default_config_retry_behavior(self):
        """Default config from settings provides retry behavior."""
        attempts = []

        # Using default settings: max_retries=3, retry_base_delay=1.0
        @retry()
        def fails_once():
            attempts.append(1)
            if len(attempts) < 2:
                raise TransientError("Temporary")
            return "success"

        with patch("auto_gsd.retry.time.sleep"):
            result = fails_once()

        assert result == "success"
        assert len(attempts) == 2


class TestRetryEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_zero_retries(self):
        """With max_retries=0, no retries happen."""
        attempts = []

        @retry(RetryConfig(max_retries=0, base_delay=0.01))
        def always_fails():
            attempts.append(1)
            raise TransientError("Fail")

        with pytest.raises(TransientError):
            always_fails()

        assert len(attempts) == 1  # Just the initial attempt

    def test_success_on_last_retry(self):
        """Succeeds on the very last retry attempt."""
        attempts = []

        @retry(RetryConfig(max_retries=3, base_delay=0.01))
        def succeeds_on_last():
            attempts.append(1)
            if len(attempts) < 4:  # 1 initial + 3 retries
                raise TransientError("Not yet")
            return "finally!"

        result = succeeds_on_last()
        assert result == "finally!"
        assert len(attempts) == 4

    def test_exception_message_preserved(self):
        """Original exception message is preserved when re-raised."""
        @retry(RetryConfig(max_retries=1, base_delay=0.01))
        def fails_with_message():
            raise TransientError("Specific error message", details={"code": 503})

        with pytest.raises(TransientError) as exc_info:
            fails_with_message()

        assert "Specific error message" in str(exc_info.value)
        assert exc_info.value.details == {"code": 503}
