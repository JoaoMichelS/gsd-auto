"""Tests for Gemini CLI wrapper.

Tests for GeminiCLIUsage, GeminiCLIResponse, and GeminiCLIWrapper classes.
Pattern mirrors test_claude_cli.py for consistency.
"""
import json
import sys
import pytest

from auto_gsd.gemini_cli import (
    GeminiCLIResponse,
    GeminiCLIUsage,
    GeminiCLIWrapper,
)


class TestGeminiCLIUsage:
    """Tests for GeminiCLIUsage dataclass."""

    def test_create_with_defaults(self):
        """Usage creates with all defaults."""
        usage = GeminiCLIUsage()
        assert usage.prompt_tokens == 0
        assert usage.candidates_tokens == 0
        assert usage.total_tokens == 0
        assert usage.cached_tokens == 0

    def test_create_with_values(self):
        """Usage accepts all token values."""
        usage = GeminiCLIUsage(
            prompt_tokens=100,
            candidates_tokens=50,
            total_tokens=150,
            cached_tokens=20,
        )
        assert usage.prompt_tokens == 100
        assert usage.candidates_tokens == 50
        assert usage.total_tokens == 150
        assert usage.cached_tokens == 20

    def test_to_dict(self):
        """Usage serializes to dict."""
        usage = GeminiCLIUsage(
            prompt_tokens=100,
            candidates_tokens=50,
            total_tokens=150,
            cached_tokens=0,
        )
        d = usage.to_dict()
        assert d["prompt_tokens"] == 100
        assert d["candidates_tokens"] == 50
        assert d["total_tokens"] == 150
        assert d["cached_tokens"] == 0

    def test_from_dict(self):
        """Usage deserializes from dict."""
        d = {"prompt_tokens": 100, "candidates_tokens": 50, "total_tokens": 150}
        usage = GeminiCLIUsage.from_dict(d)
        assert usage.prompt_tokens == 100
        assert usage.candidates_tokens == 50
        assert usage.total_tokens == 150
        assert usage.cached_tokens == 0  # Default

    def test_from_dict_handles_missing_fields(self):
        """Usage handles missing fields with defaults."""
        d = {}
        usage = GeminiCLIUsage.from_dict(d)
        assert usage.prompt_tokens == 0
        assert usage.candidates_tokens == 0
        assert usage.total_tokens == 0
        assert usage.cached_tokens == 0

    def test_from_stats_with_valid_stats(self):
        """Usage parses from Gemini stats structure."""
        stats = {
            "models": {
                "gemini-2.5-flash": {
                    "tokens": {
                        "prompt": 100,
                        "candidates": 50,
                        "total": 150,
                        "cached": 10,
                    }
                }
            }
        }
        usage = GeminiCLIUsage.from_stats(stats)
        assert usage.prompt_tokens == 100
        assert usage.candidates_tokens == 50
        assert usage.total_tokens == 150
        assert usage.cached_tokens == 10

    def test_from_stats_with_different_model(self):
        """Usage parses from stats with different model name."""
        stats = {
            "models": {
                "gemini-2.5-pro": {
                    "tokens": {
                        "prompt": 200,
                        "candidates": 100,
                        "total": 300,
                        "cached": 0,
                    }
                }
            }
        }
        usage = GeminiCLIUsage.from_stats(stats)
        assert usage.prompt_tokens == 200
        assert usage.candidates_tokens == 100
        assert usage.total_tokens == 300

    def test_from_stats_with_missing_models(self):
        """Usage returns defaults when models missing."""
        stats = {}
        usage = GeminiCLIUsage.from_stats(stats)
        assert usage.prompt_tokens == 0
        assert usage.candidates_tokens == 0
        assert usage.total_tokens == 0

    def test_from_stats_with_missing_tokens(self):
        """Usage returns defaults when tokens dict missing."""
        stats = {
            "models": {
                "gemini-2.5-flash": {}
            }
        }
        usage = GeminiCLIUsage.from_stats(stats)
        assert usage.prompt_tokens == 0
        assert usage.candidates_tokens == 0

    def test_from_stats_with_partial_tokens(self):
        """Usage handles partial token data."""
        stats = {
            "models": {
                "gemini-2.5-flash": {
                    "tokens": {
                        "prompt": 100,
                        # candidates, total, cached missing
                    }
                }
            }
        }
        usage = GeminiCLIUsage.from_stats(stats)
        assert usage.prompt_tokens == 100
        assert usage.candidates_tokens == 0
        assert usage.total_tokens == 0

    def test_roundtrip_serialization(self):
        """Usage survives to_dict -> from_dict roundtrip."""
        original = GeminiCLIUsage(
            prompt_tokens=100,
            candidates_tokens=50,
            total_tokens=150,
            cached_tokens=20,
        )
        d = original.to_dict()
        restored = GeminiCLIUsage.from_dict(d)
        assert restored.prompt_tokens == original.prompt_tokens
        assert restored.candidates_tokens == original.candidates_tokens
        assert restored.total_tokens == original.total_tokens
        assert restored.cached_tokens == original.cached_tokens


class TestGeminiCLIResponse:
    """Tests for GeminiCLIResponse dataclass."""

    def test_create_with_defaults(self):
        """Response creates with all defaults."""
        response = GeminiCLIResponse()
        assert response.content == ""
        assert isinstance(response.usage, GeminiCLIUsage)
        assert response.raw == {}
        assert response.error is None

    def test_from_dict_minimal(self):
        """Response parses minimal dict."""
        data = {
            "response": "Hello from Gemini",
            "stats": {},
        }
        response = GeminiCLIResponse.from_dict(data)
        assert response.content == "Hello from Gemini"
        assert response.error is None

    def test_from_dict_with_stats(self):
        """Response parses stats into usage."""
        data = {
            "response": "Hello",
            "stats": {
                "models": {
                    "gemini-2.5-flash": {
                        "tokens": {
                            "prompt": 10,
                            "candidates": 5,
                            "total": 15,
                        }
                    }
                }
            },
        }
        response = GeminiCLIResponse.from_dict(data)
        assert response.content == "Hello"
        assert response.usage.prompt_tokens == 10
        assert response.usage.candidates_tokens == 5

    def test_from_dict_with_error_field(self):
        """Response captures error from JSON body."""
        data = {
            "response": "",
            "stats": {},
            "error": {
                "type": "RATE_LIMIT",
                "message": "Rate limit exceeded",
                "code": 429,
            },
        }
        response = GeminiCLIResponse.from_dict(data)
        assert response.error is not None
        assert response.error["type"] == "RATE_LIMIT"
        assert response.error["message"] == "Rate limit exceeded"

    def test_from_dict_preserves_raw(self):
        """Response preserves raw data for debugging."""
        data = {
            "response": "Hello",
            "stats": {},
            "extra_field": "preserved",
        }
        response = GeminiCLIResponse.from_dict(data)
        assert response.raw == data
        assert response.raw["extra_field"] == "preserved"

    def test_from_json_minimal(self):
        """Response parses minimal JSON."""
        json_str = json.dumps({
            "response": "Hello from Gemini",
            "stats": {},
        })
        response = GeminiCLIResponse.from_json(json_str)
        assert response.content == "Hello from Gemini"

    def test_from_json_with_debug_lines(self):
        """Response handles debug lines before JSON."""
        output = "Debug: starting...\nDebug: connected\n" + json.dumps({
            "response": "Result",
            "stats": {},
        })
        response = GeminiCLIResponse.from_json(output)
        assert response.content == "Result"

    def test_from_json_with_multiple_debug_lines(self):
        """Response skips multiple debug lines to find JSON."""
        output = "\n".join([
            "Info: Processing...",
            "Debug: Tool X activated",
            "Warning: Something happened",
            json.dumps({
                "response": "Final output",
                "stats": {},
            }),
        ])
        response = GeminiCLIResponse.from_json(output)
        assert response.content == "Final output"

    def test_from_json_empty_raises(self):
        """Response raises on empty output."""
        with pytest.raises(ValueError, match="No valid JSON found"):
            GeminiCLIResponse.from_json("")

    def test_from_json_no_json_raises(self):
        """Response raises when no JSON line present."""
        with pytest.raises(ValueError, match="No valid JSON found"):
            GeminiCLIResponse.from_json("just some text\nno json here")

    def test_from_json_invalid_json_raises(self):
        """Response raises on invalid JSON."""
        with pytest.raises(ValueError, match="No valid JSON found"):
            GeminiCLIResponse.from_json("{not valid json}")

    def test_from_dict_handles_missing_response(self):
        """Response handles missing response field."""
        data = {
            "stats": {},
        }
        response = GeminiCLIResponse.from_dict(data)
        assert response.content == ""

    def test_from_dict_handles_missing_stats(self):
        """Response handles missing stats with defaults."""
        data = {
            "response": "Hello",
        }
        response = GeminiCLIResponse.from_dict(data)
        assert response.usage.prompt_tokens == 0

    def test_to_dict_includes_all_fields(self):
        """Response to_dict includes all fields."""
        response = GeminiCLIResponse(
            content="Hello",
            usage=GeminiCLIUsage(prompt_tokens=10, candidates_tokens=5),
            raw={"original": "data"},
            error={"type": "TEST"},
        )
        d = response.to_dict()
        assert d["content"] == "Hello"
        assert d["usage"]["prompt_tokens"] == 10
        assert d["raw"] == {"original": "data"}
        assert d["error"] == {"type": "TEST"}

    def test_to_json_returns_string(self):
        """Response to_json returns valid JSON string."""
        response = GeminiCLIResponse(
            content="Test",
            usage=GeminiCLIUsage(prompt_tokens=5, candidates_tokens=3),
        )
        json_str = response.to_json()
        assert isinstance(json_str, str)
        # Should be parseable
        data = json.loads(json_str)
        assert data["content"] == "Test"


class TestGeminiCLIWrapper:
    """Tests for GeminiCLIWrapper."""

    def test_default_init(self):
        """Wrapper initializes with defaults."""
        wrapper = GeminiCLIWrapper()
        assert wrapper.model == "gemini-2.5-flash"
        assert wrapper.timeout == 300.0
        assert wrapper.auto_approve is True

    def test_custom_init(self):
        """Wrapper accepts custom parameters."""
        wrapper = GeminiCLIWrapper(
            model="gemini-2.5-pro",
            timeout=60.0,
            auto_approve=False,
        )
        assert wrapper.model == "gemini-2.5-pro"
        assert wrapper.timeout == 60.0
        assert wrapper.auto_approve is False

    def test_build_command_basic(self):
        """Wrapper builds correct basic command."""
        wrapper = GeminiCLIWrapper()
        cmd = wrapper._build_command("Test prompt")
        assert "gemini" in cmd
        assert "-p" in cmd
        assert "--output-format" in cmd
        assert "json" in cmd
        assert "Test prompt" in cmd

    def test_build_command_includes_model(self):
        """Wrapper includes model in command."""
        wrapper = GeminiCLIWrapper(model="gemini-2.5-pro")
        cmd = wrapper._build_command("Test")
        assert "--model" in cmd
        model_idx = cmd.index("--model") + 1
        assert cmd[model_idx] == "gemini-2.5-pro"

    def test_build_command_includes_yolo(self):
        """Wrapper includes --yolo when auto_approve=True."""
        wrapper = GeminiCLIWrapper(auto_approve=True)
        cmd = wrapper._build_command("Test")
        assert "--yolo" in cmd

    def test_build_command_excludes_yolo(self):
        """Wrapper excludes --yolo when auto_approve=False."""
        wrapper = GeminiCLIWrapper(auto_approve=False)
        cmd = wrapper._build_command("Test")
        assert "--yolo" not in cmd

    def test_build_command_prompt_is_last(self):
        """Wrapper puts prompt as last argument."""
        wrapper = GeminiCLIWrapper()
        cmd = wrapper._build_command("My prompt")
        assert cmd[-1] == "My prompt"

    def test_build_command_full(self):
        """Wrapper builds full command with all options."""
        wrapper = GeminiCLIWrapper(
            model="gemini-2.5-flash",
            auto_approve=True,
        )
        cmd = wrapper._build_command("Analyze this")
        expected_parts = ["gemini", "-p", "--output-format", "json"]
        for part in expected_parts:
            assert part in cmd
        assert "--model" in cmd
        assert "--yolo" in cmd
        assert "Analyze this" in cmd


class TestGeminiCLIWrapperExecution:
    """Tests for GeminiCLIWrapper execution with mocked subprocess."""

    @pytest.fixture
    def mock_gemini_response(self):
        """Create a valid Gemini JSON response."""
        return {
            "response": "Test response content",
            "stats": {
                "models": {
                    "gemini-2.5-flash": {
                        "api": {"totalRequests": 1},
                        "tokens": {
                            "prompt": 10,
                            "candidates": 20,
                            "total": 30,
                            "cached": 0,
                        }
                    }
                }
            },
            "error": None,
        }

    def echo_gemini_script(self, response: dict) -> list[str]:
        """Create a script that outputs Gemini-formatted JSON."""
        json_output = json.dumps(response)
        script = f"""
import sys
import json
# Read stdin (prompt) and output response
sys.stdin.read()
print('{json_output}')
"""
        return [sys.executable, "-c", script]

    def error_script(self, exit_code: int, stderr_message: str = "") -> list[str]:
        """Create a script that outputs to stderr and exits with error."""
        script = f"""
import sys
sys.stderr.write("{stderr_message}")
sys.stderr.flush()
sys.exit({exit_code})
"""
        return [sys.executable, "-c", script]

    def timeout_script(self, delay: float) -> list[str]:
        """Create a script that delays before responding."""
        script = f"""
import sys
import time
time.sleep({delay})
print('{{"response": "delayed", "stats": {{}}, "error": null}}')
"""
        return [sys.executable, "-c", script]

    @pytest.mark.anyio
    async def test_execute_method_exists(self):
        """Wrapper has execute method."""
        wrapper = GeminiCLIWrapper()
        assert hasattr(wrapper, "execute")
        assert callable(wrapper.execute)

    @pytest.mark.anyio
    async def test_execute_with_retry_exists(self):
        """Wrapper has execute_with_retry method."""
        wrapper = GeminiCLIWrapper()
        assert hasattr(wrapper, "execute_with_retry")
        assert callable(wrapper.execute_with_retry)

    @pytest.mark.anyio
    async def test_execute_parses_response(self, mock_gemini_response, monkeypatch):
        """Execute parses valid Gemini response."""
        import anyio

        async def mock_run_process(cmd, **kwargs):
            class Result:
                stdout = json.dumps(mock_gemini_response).encode()
                stderr = b""
                returncode = 0
            return Result()

        monkeypatch.setattr(anyio, "run_process", mock_run_process)

        wrapper = GeminiCLIWrapper()
        response = await wrapper.execute("Test prompt")

        assert response.content == "Test response content"
        assert response.usage.prompt_tokens == 10
        assert response.usage.candidates_tokens == 20

    @pytest.mark.anyio
    async def test_execute_raises_timeout(self, monkeypatch):
        """Execute raises GSDTimeoutError on timeout."""
        import anyio
        from auto_gsd.exceptions import TimeoutError as GSDTimeoutError

        async def mock_run_process(cmd, **kwargs):
            await anyio.sleep(10)  # Will be cancelled by fail_after
            return None

        monkeypatch.setattr(anyio, "run_process", mock_run_process)

        wrapper = GeminiCLIWrapper(timeout=0.1)
        with pytest.raises(GSDTimeoutError, match="timed out"):
            await wrapper.execute("Test")

    @pytest.mark.anyio
    async def test_execute_raises_on_nonzero_exit(self, monkeypatch):
        """Execute raises error on non-zero exit code."""
        import anyio
        from auto_gsd.exceptions import TransientError, PermanentError

        async def mock_run_process(cmd, **kwargs):
            class Result:
                stdout = b""
                stderr = b"Error: rate limit exceeded"
                returncode = 1
            return Result()

        monkeypatch.setattr(anyio, "run_process", mock_run_process)

        wrapper = GeminiCLIWrapper()
        with pytest.raises((TransientError, PermanentError)):
            await wrapper.execute("Test")

    @pytest.mark.anyio
    async def test_execute_raises_on_rate_limit_stderr(self, monkeypatch):
        """Execute classifies rate limit from stderr as transient."""
        import anyio
        from auto_gsd.exceptions import RateLimitError

        async def mock_run_process(cmd, **kwargs):
            class Result:
                stdout = b""
                stderr = b"Error: rate limit exceeded"
                returncode = 1
            return Result()

        monkeypatch.setattr(anyio, "run_process", mock_run_process)

        wrapper = GeminiCLIWrapper()
        with pytest.raises(RateLimitError):
            await wrapper.execute("Test")

    @pytest.mark.anyio
    async def test_execute_raises_on_auth_error_stderr(self, monkeypatch):
        """Execute classifies auth error from stderr as permanent."""
        import anyio
        from auto_gsd.exceptions import AuthenticationError

        async def mock_run_process(cmd, **kwargs):
            class Result:
                stdout = b""
                stderr = b"Error: invalid api key"
                returncode = 1
            return Result()

        monkeypatch.setattr(anyio, "run_process", mock_run_process)

        wrapper = GeminiCLIWrapper()
        with pytest.raises(AuthenticationError):
            await wrapper.execute("Test")

    @pytest.mark.anyio
    async def test_execute_handles_error_in_json_body(self, monkeypatch):
        """Execute raises error when error field is present in JSON."""
        import anyio
        from auto_gsd.exceptions import TransientError, PermanentError

        response_with_error = {
            "response": "",
            "stats": {},
            "error": {
                "type": "RATE_LIMIT",
                "message": "Rate limit exceeded",
                "code": 429,
            },
        }

        async def mock_run_process(cmd, **kwargs):
            class Result:
                stdout = json.dumps(response_with_error).encode()
                stderr = b""
                returncode = 0  # Exit code 0 but error in body
            return Result()

        monkeypatch.setattr(anyio, "run_process", mock_run_process)

        wrapper = GeminiCLIWrapper()
        with pytest.raises((TransientError, PermanentError)):
            await wrapper.execute("Test")

    @pytest.mark.anyio
    async def test_execute_uses_custom_timeout(self, mock_gemini_response, monkeypatch):
        """Execute respects custom timeout parameter."""
        import anyio

        call_args = {}

        original_fail_after = anyio.fail_after

        class MockCancelScope:
            def __init__(self, delay):
                call_args["timeout"] = delay
                self._scope = original_fail_after(delay)

            def __enter__(self):
                return self._scope.__enter__()

            def __exit__(self, *args):
                return self._scope.__exit__(*args)

        async def mock_run_process(cmd, **kwargs):
            class Result:
                stdout = json.dumps(mock_gemini_response).encode()
                stderr = b""
                returncode = 0
            return Result()

        monkeypatch.setattr(anyio, "run_process", mock_run_process)
        monkeypatch.setattr(anyio, "fail_after", MockCancelScope)

        wrapper = GeminiCLIWrapper(timeout=300.0)
        await wrapper.execute("Test", timeout=60.0)

        assert call_args["timeout"] == 60.0


class TestGeminiCLIWrapperRetry:
    """Tests for execute_with_retry functionality."""

    @pytest.mark.anyio
    async def test_retry_on_transient_error(self, monkeypatch):
        """Retry succeeds after transient error."""
        import anyio

        call_count = [0]

        async def mock_run_process(cmd, **kwargs):
            call_count[0] += 1
            if call_count[0] < 2:
                # First call fails with rate limit
                class FailResult:
                    stdout = b""
                    stderr = b"Error: rate limit exceeded"
                    returncode = 1
                return FailResult()
            else:
                # Second call succeeds
                class SuccessResult:
                    stdout = json.dumps({
                        "response": "Success",
                        "stats": {},
                        "error": None,
                    }).encode()
                    stderr = b""
                    returncode = 0
                return SuccessResult()

        async def mock_sleep(delay):
            """No-op sleep for fast tests."""
            pass

        monkeypatch.setattr(anyio, "run_process", mock_run_process)
        monkeypatch.setattr(anyio, "sleep", mock_sleep)

        wrapper = GeminiCLIWrapper()
        response = await wrapper.execute_with_retry("Test", base_delay=0.001)

        assert response.content == "Success"
        assert call_count[0] == 2

    @pytest.mark.anyio
    async def test_retry_exhausts_on_persistent_transient(self, monkeypatch):
        """Retry raises after max retries on persistent transient error."""
        import anyio
        from auto_gsd.exceptions import RateLimitError

        call_count = [0]

        async def mock_run_process(cmd, **kwargs):
            call_count[0] += 1
            class FailResult:
                stdout = b""
                stderr = b"Error: rate limit exceeded"
                returncode = 1
            return FailResult()

        async def mock_sleep(delay):
            """No-op sleep for fast tests."""
            pass

        monkeypatch.setattr(anyio, "run_process", mock_run_process)
        monkeypatch.setattr(anyio, "sleep", mock_sleep)

        wrapper = GeminiCLIWrapper()
        with pytest.raises(RateLimitError):
            await wrapper.execute_with_retry("Test", max_retries=2, base_delay=0.001)

        # Initial + 2 retries = 3 calls
        assert call_count[0] == 3

    @pytest.mark.anyio
    async def test_no_retry_on_permanent_error(self, monkeypatch):
        """No retry on permanent error."""
        import anyio
        from auto_gsd.exceptions import AuthenticationError

        call_count = [0]

        async def mock_run_process(cmd, **kwargs):
            call_count[0] += 1
            class FailResult:
                stdout = b""
                stderr = b"Error: invalid api key"
                returncode = 1
            return FailResult()

        monkeypatch.setattr(anyio, "run_process", mock_run_process)

        wrapper = GeminiCLIWrapper()
        with pytest.raises(AuthenticationError):
            await wrapper.execute_with_retry("Test", max_retries=3)

        # Only one call - no retries for permanent error
        assert call_count[0] == 1


# Configure anyio to use asyncio backend for tests
@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"
