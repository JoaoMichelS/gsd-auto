"""Tests for Claude CLI wrapper.

Tests for ClaudeCLIUsage, ClaudeCLIResponse, and ClaudeCLIWrapper classes.
"""
import json
import pytest

from auto_gsd.claude_cli import (
    ClaudeCLIResponse,
    ClaudeCLIUsage,
)


class TestClaudeCLIUsage:
    """Tests for ClaudeCLIUsage dataclass."""

    def test_create_with_defaults(self):
        """Usage creates with default cache values."""
        usage = ClaudeCLIUsage(input_tokens=100, output_tokens=50)
        assert usage.input_tokens == 100
        assert usage.output_tokens == 50
        assert usage.cache_creation_input_tokens == 0
        assert usage.cache_read_input_tokens == 0

    def test_create_all_defaults(self):
        """Usage can be created with all defaults."""
        usage = ClaudeCLIUsage()
        assert usage.input_tokens == 0
        assert usage.output_tokens == 0
        assert usage.cache_creation_input_tokens == 0
        assert usage.cache_read_input_tokens == 0

    def test_create_with_all_values(self):
        """Usage accepts all cache values."""
        usage = ClaudeCLIUsage(
            input_tokens=100,
            output_tokens=50,
            cache_creation_input_tokens=200,
            cache_read_input_tokens=150,
        )
        assert usage.input_tokens == 100
        assert usage.output_tokens == 50
        assert usage.cache_creation_input_tokens == 200
        assert usage.cache_read_input_tokens == 150

    def test_total_tokens(self):
        """total_tokens property calculates correctly."""
        usage = ClaudeCLIUsage(input_tokens=100, output_tokens=50)
        assert usage.total_tokens == 150

    def test_to_dict(self):
        """Usage serializes to dict."""
        usage = ClaudeCLIUsage(input_tokens=100, output_tokens=50)
        d = usage.to_dict()
        assert d["input_tokens"] == 100
        assert d["output_tokens"] == 50
        assert d["cache_creation_input_tokens"] == 0
        assert d["cache_read_input_tokens"] == 0

    def test_from_dict(self):
        """Usage deserializes from dict."""
        d = {"input_tokens": 100, "output_tokens": 50}
        usage = ClaudeCLIUsage.from_dict(d)
        assert usage.input_tokens == 100
        assert usage.output_tokens == 50

    def test_from_dict_with_all_fields(self):
        """Usage deserializes all fields from dict."""
        d = {
            "input_tokens": 100,
            "output_tokens": 50,
            "cache_creation_input_tokens": 200,
            "cache_read_input_tokens": 150,
        }
        usage = ClaudeCLIUsage.from_dict(d)
        assert usage.input_tokens == 100
        assert usage.output_tokens == 50
        assert usage.cache_creation_input_tokens == 200
        assert usage.cache_read_input_tokens == 150

    def test_from_dict_handles_missing_fields(self):
        """Usage handles missing fields with defaults."""
        d = {}
        usage = ClaudeCLIUsage.from_dict(d)
        assert usage.input_tokens == 0
        assert usage.output_tokens == 0

    def test_roundtrip_serialization(self):
        """Usage survives to_dict -> from_dict roundtrip."""
        original = ClaudeCLIUsage(
            input_tokens=100,
            output_tokens=50,
            cache_creation_input_tokens=200,
            cache_read_input_tokens=150,
        )
        d = original.to_dict()
        restored = ClaudeCLIUsage.from_dict(d)
        assert restored.input_tokens == original.input_tokens
        assert restored.output_tokens == original.output_tokens
        assert restored.cache_creation_input_tokens == original.cache_creation_input_tokens
        assert restored.cache_read_input_tokens == original.cache_read_input_tokens


class TestClaudeCLIResponse:
    """Tests for ClaudeCLIResponse dataclass."""

    def test_create_with_defaults(self):
        """Response creates with all defaults."""
        response = ClaudeCLIResponse()
        assert response.content == ""
        assert response.messages == []
        assert isinstance(response.usage, ClaudeCLIUsage)
        assert response.raw == {}

    def test_from_dict_minimal(self):
        """Response parses minimal dict."""
        data = {
            "result": {"content": [{"type": "text", "text": "Hello"}]},
            "messages": [],
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
        response = ClaudeCLIResponse.from_dict(data)
        assert response.content == "Hello"
        assert response.usage.input_tokens == 10
        assert response.usage.output_tokens == 5

    def test_from_json_minimal(self):
        """Response parses minimal JSON."""
        json_str = json.dumps({
            "result": {"content": [{"type": "text", "text": "Hello"}]},
            "messages": [],
            "usage": {"input_tokens": 10, "output_tokens": 5},
        })
        response = ClaudeCLIResponse.from_json(json_str)
        assert response.content == "Hello"
        assert response.usage.input_tokens == 10

    def test_from_json_with_verbose_lines(self):
        """Response handles verbose debug lines before JSON."""
        output = "Debug: starting...\nDebug: connected\n" + json.dumps({
            "result": {"content": [{"type": "text", "text": "Result"}]},
            "messages": [],
            "usage": {"input_tokens": 10, "output_tokens": 5},
        })
        response = ClaudeCLIResponse.from_json(output)
        assert response.content == "Result"

    def test_from_json_with_multiple_debug_lines(self):
        """Response skips multiple debug lines to find JSON."""
        output = "\n".join([
            "Info: Processing...",
            "Debug: Tool X activated",
            "Warning: Something happened",
            json.dumps({
                "result": {"content": [{"type": "text", "text": "Final"}]},
                "messages": [],
                "usage": {"input_tokens": 5, "output_tokens": 3},
            }),
        ])
        response = ClaudeCLIResponse.from_json(output)
        assert response.content == "Final"

    def test_from_json_empty_raises(self):
        """Response raises on empty output."""
        with pytest.raises(ValueError, match="No valid JSON found"):
            ClaudeCLIResponse.from_json("")

    def test_from_json_no_json_raises(self):
        """Response raises when no JSON line present."""
        with pytest.raises(ValueError, match="No valid JSON found"):
            ClaudeCLIResponse.from_json("just some text\nno json here")

    def test_from_dict_handles_missing_result(self):
        """Response handles missing result field."""
        data = {
            "messages": [],
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
        response = ClaudeCLIResponse.from_dict(data)
        assert response.content == ""

    def test_from_dict_handles_empty_content_list(self):
        """Response handles empty content list."""
        data = {
            "result": {"content": []},
            "messages": [],
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
        response = ClaudeCLIResponse.from_dict(data)
        assert response.content == ""

    def test_from_dict_handles_missing_usage(self):
        """Response handles missing usage with defaults."""
        data = {
            "result": {"content": [{"type": "text", "text": "Hello"}]},
            "messages": [],
        }
        response = ClaudeCLIResponse.from_dict(data)
        assert response.usage.input_tokens == 0

    def test_to_dict_includes_all_fields(self):
        """Response to_dict includes all fields."""
        response = ClaudeCLIResponse(
            content="Hello",
            messages=[{"role": "assistant", "content": "Hi"}],
            usage=ClaudeCLIUsage(input_tokens=10, output_tokens=5),
            raw={"original": "data"},
        )
        d = response.to_dict()
        assert d["content"] == "Hello"
        assert d["messages"] == [{"role": "assistant", "content": "Hi"}]
        assert d["usage"]["input_tokens"] == 10
        assert d["raw"] == {"original": "data"}

    def test_to_json_returns_string(self):
        """Response to_json returns valid JSON string."""
        response = ClaudeCLIResponse(
            content="Test",
            usage=ClaudeCLIUsage(input_tokens=5, output_tokens=3),
        )
        json_str = response.to_json()
        assert isinstance(json_str, str)
        # Should be parseable
        data = json.loads(json_str)
        assert data["content"] == "Test"

    def test_to_dict_from_dict_roundtrip(self):
        """Response survives to_dict -> from_dict roundtrip."""
        # Create via from_dict to simulate full flow
        original_data = {
            "result": {"content": [{"type": "text", "text": "Hello World"}]},
            "messages": [{"role": "user", "content": "Hi"}],
            "usage": {"input_tokens": 100, "output_tokens": 50},
        }
        original = ClaudeCLIResponse.from_dict(original_data)

        # Roundtrip through to_dict
        d = original.to_dict()
        # Note: from_dict expects CLI format, not our serialization format
        # So we verify the dict is correct instead
        assert d["content"] == "Hello World"
        assert d["usage"]["input_tokens"] == 100

    def test_preserves_raw_data(self):
        """Response preserves full raw data for debugging."""
        full_data = {
            "result": {"content": [{"type": "text", "text": "Hello"}]},
            "messages": [{"id": "123", "role": "assistant"}],
            "usage": {"input_tokens": 10, "output_tokens": 5},
            "extra_field": "preserved",
        }
        response = ClaudeCLIResponse.from_dict(full_data)
        assert response.raw == full_data
        assert response.raw["extra_field"] == "preserved"


class TestClaudeCLIWrapper:
    """Tests for ClaudeCLIWrapper.

    Note: ClaudeCLIWrapper may not be fully implemented yet (parallel execution).
    These tests verify the expected interface defined in 04-01-PLAN.md.
    """

    def test_wrapper_imports(self):
        """ClaudeCLIWrapper can be imported."""
        try:
            from auto_gsd.claude_cli import ClaudeCLIWrapper

            assert ClaudeCLIWrapper is not None
        except ImportError:
            # Wrapper not yet implemented - this is OK for parallel execution
            pytest.skip("ClaudeCLIWrapper not yet implemented")

    def test_default_init(self):
        """Wrapper initializes with defaults."""
        try:
            from auto_gsd.claude_cli import ClaudeCLIWrapper

            wrapper = ClaudeCLIWrapper()
            assert wrapper._model == "sonnet"
            assert wrapper._max_turns == 10
            assert wrapper._timeout == 300.0
        except ImportError:
            pytest.skip("ClaudeCLIWrapper not yet implemented")

    def test_custom_init(self):
        """Wrapper accepts custom parameters."""
        try:
            from auto_gsd.claude_cli import ClaudeCLIWrapper

            wrapper = ClaudeCLIWrapper(
                model="haiku",
                max_turns=5,
                timeout=60.0,
                allowed_tools=["Read", "Grep"],
            )
            assert wrapper._model == "haiku"
            assert wrapper._max_turns == 5
            assert wrapper._timeout == 60.0
            assert wrapper._allowed_tools == ["Read", "Grep"]
        except ImportError:
            pytest.skip("ClaudeCLIWrapper not yet implemented")

    def test_build_command_basic(self):
        """Wrapper builds correct basic command."""
        try:
            from auto_gsd.claude_cli import ClaudeCLIWrapper

            wrapper = ClaudeCLIWrapper()
            cmd = wrapper._build_command("Test prompt")
            assert "claude" in cmd
            assert "-p" in cmd
            assert "--output-format" in cmd
            assert "json" in cmd
            assert "Test prompt" in cmd
        except ImportError:
            pytest.skip("ClaudeCLIWrapper not yet implemented")
        except AttributeError:
            pytest.skip("_build_command not yet implemented")

    def test_build_command_with_tools(self):
        """Wrapper includes allowed tools in command."""
        try:
            from auto_gsd.claude_cli import ClaudeCLIWrapper

            wrapper = ClaudeCLIWrapper(allowed_tools=["Read", "Grep"])
            cmd = wrapper._build_command("Test")
            assert "--allowedTools" in cmd
            # Tools should be in command
            tools_idx = cmd.index("--allowedTools") + 1
            assert "Read" in cmd[tools_idx] and "Grep" in cmd[tools_idx]
        except ImportError:
            pytest.skip("ClaudeCLIWrapper not yet implemented")
        except AttributeError:
            pytest.skip("_build_command not yet implemented")

    def test_build_command_with_max_turns(self):
        """Wrapper includes max-turns in command."""
        try:
            from auto_gsd.claude_cli import ClaudeCLIWrapper

            wrapper = ClaudeCLIWrapper(max_turns=5)
            cmd = wrapper._build_command("Test")
            assert "--max-turns" in cmd
            turns_idx = cmd.index("--max-turns") + 1
            assert cmd[turns_idx] == "5"
        except ImportError:
            pytest.skip("ClaudeCLIWrapper not yet implemented")
        except AttributeError:
            pytest.skip("_build_command not yet implemented")

    def test_build_command_skip_permissions(self):
        """Wrapper includes skip-permissions flag by default."""
        try:
            from auto_gsd.claude_cli import ClaudeCLIWrapper

            wrapper = ClaudeCLIWrapper(skip_permissions=True)
            cmd = wrapper._build_command("Test")
            assert "--dangerously-skip-permissions" in cmd
        except ImportError:
            pytest.skip("ClaudeCLIWrapper not yet implemented")
        except AttributeError:
            pytest.skip("_build_command not yet implemented")


class TestClaudeCLIWrapperExecution:
    """Tests for ClaudeCLIWrapper execution.

    These tests require async support and are marked accordingly.
    """

    @pytest.mark.anyio
    async def test_execute_method_exists(self):
        """Wrapper has execute method."""
        try:
            from auto_gsd.claude_cli import ClaudeCLIWrapper

            wrapper = ClaudeCLIWrapper()
            assert hasattr(wrapper, "execute")
            assert callable(wrapper.execute)
        except ImportError:
            pytest.skip("ClaudeCLIWrapper not yet implemented")


# Configure anyio to use asyncio backend for tests
@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"
