"""Tests for auto_gsd.qa_agent module.

Comprehensive tests using mock subprocess and CLI for QA Agent functionality.
"""
import json
import sys
import pytest
import anyio
from unittest.mock import AsyncMock, MagicMock, patch

from auto_gsd.qa_agent import (
    QAAgent,
    QAVerdict,
    TestResult,
    QA_ANALYSIS_PROMPT,
    _extract_json,
)
from auto_gsd.claude_cli import ClaudeCLIWrapper, ClaudeCLIResponse, ClaudeCLIUsage


# ==================== Test Helpers ====================


def passing_test_script() -> list[str]:
    """Script that simulates passing tests."""
    script = """
import sys
print("All tests passed!")
print("5 passed in 0.5s")
sys.exit(0)
"""
    return [sys.executable, "-c", script]


def failing_test_script(exit_code: int = 1) -> list[str]:
    """Script that simulates failing tests."""
    script = f"""
import sys
print("test_login.py::test_user_auth FAILED")
print("")
print("def test_user_auth():")
print("    assert user.is_authenticated() == True")
print("AssertionError: assert False == True")
sys.stderr.write("1 failed, 3 passed in 1.2s\\n")
sys.exit({exit_code})
"""
    return [sys.executable, "-c", script]


def slow_test_script(delay: float) -> list[str]:
    """Script that simulates slow tests."""
    script = f"""
import sys
import time
time.sleep({delay})
print("Tests completed")
sys.exit(0)
"""
    return [sys.executable, "-c", script]


def error_test_script() -> list[str]:
    """Script that simulates test execution error."""
    script = """
import sys
sys.stderr.write("ModuleNotFoundError: No module named 'pytest'\\n")
sys.exit(2)
"""
    return [sys.executable, "-c", script]


# ==================== TestResult Tests ====================


class TestTestResult:
    """Test TestResult dataclass."""

    def test_construction_with_defaults(self):
        """TestResult can be constructed with defaults."""
        result = TestResult(returncode=0, stdout="output", stderr="")
        assert result.returncode == 0
        assert result.stdout == "output"
        assert result.stderr == ""
        assert result.timed_out is False

    def test_construction_with_timeout(self):
        """TestResult can be constructed with timed_out flag."""
        result = TestResult(
            returncode=124,
            stdout="",
            stderr="Timed out",
            timed_out=True,
        )
        assert result.returncode == 124
        assert result.timed_out is True

    def test_to_dict_serialization(self):
        """TestResult.to_dict() returns serializable dictionary."""
        result = TestResult(
            returncode=1,
            stdout="FAILED",
            stderr="Error details",
            timed_out=False,
        )
        data = result.to_dict()

        assert data["returncode"] == 1
        assert data["stdout"] == "FAILED"
        assert data["stderr"] == "Error details"
        assert data["timed_out"] is False

    def test_to_dict_with_timeout(self):
        """TestResult.to_dict() includes timed_out flag."""
        result = TestResult(
            returncode=124,
            stdout="",
            stderr="Timeout",
            timed_out=True,
        )
        data = result.to_dict()

        assert data["timed_out"] is True
        assert data["returncode"] == 124


# ==================== QAVerdict Tests ====================


class TestQAVerdict:
    """Test QAVerdict enum."""

    def test_verdict_values(self):
        """QAVerdict has expected string values."""
        assert QAVerdict.PASS.value == "pass"
        assert QAVerdict.FAIL.value == "fail"
        assert QAVerdict.ERROR.value == "error"

    def test_verdict_is_string_enum(self):
        """QAVerdict values can be used as strings."""
        assert QAVerdict.PASS == "pass"
        assert QAVerdict.FAIL == "fail"
        # Note: str() returns repr format, but equality comparison works
        assert QAVerdict.PASS.value == "pass"

    def test_verdict_json_serializable(self):
        """QAVerdict values are JSON serializable."""
        data = {"verdict": QAVerdict.PASS.value}
        json_str = json.dumps(data)
        assert '"pass"' in json_str


# ==================== _extract_json Tests ====================


class TestExtractJson:
    """Test _extract_json helper function."""

    def test_extract_clean_json(self):
        """Extracts clean JSON string."""
        text = '{"key": "value"}'
        result = _extract_json(text)
        assert json.loads(result) == {"key": "value"}

    def test_extract_json_from_prose(self):
        """Extracts JSON embedded in prose."""
        text = 'Here is the result: {"verdict": "pass"} Hope that helps!'
        result = _extract_json(text)
        assert json.loads(result) == {"verdict": "pass"}

    def test_extract_json_from_markdown_code_block(self):
        """Extracts JSON from markdown code block."""
        text = '''```json
{"verdict": "fail", "reason": "test error"}
```'''
        result = _extract_json(text)
        assert json.loads(result) == {"verdict": "fail", "reason": "test error"}

    def test_extract_json_with_nested_braces(self):
        """Extracts JSON with nested braces."""
        text = '{"outer": {"inner": "value"}, "array": [1, 2]}'
        result = _extract_json(text)
        parsed = json.loads(result)
        assert parsed["outer"]["inner"] == "value"
        assert parsed["array"] == [1, 2]

    def test_extract_json_raises_on_missing(self):
        """Raises ValueError when no JSON found."""
        with pytest.raises(ValueError, match="No JSON object found"):
            _extract_json("No JSON here at all")

    def test_extract_json_raises_on_unbalanced(self):
        """Raises ValueError on unbalanced braces."""
        with pytest.raises(ValueError, match="Unbalanced braces"):
            _extract_json('{"key": "value"')


# ==================== QAAgent._run_tests Tests ====================


class TestQAAgentRunTests:
    """Test QAAgent._run_tests method."""

    @pytest.fixture
    def mock_cli(self):
        """Create mock ClaudeCLIWrapper."""
        return MagicMock(spec=ClaudeCLIWrapper)

    @pytest.mark.anyio
    async def test_successful_command(self, mock_cli, tmp_path):
        """Successful command returns exit 0."""
        qa = QAAgent(mock_cli)

        result = await qa._run_tests(
            command=f"{sys.executable} -c \"print('OK')\"",
            cwd=str(tmp_path),
            timeout=30,
        )

        assert result.returncode == 0
        assert "OK" in result.stdout
        assert result.timed_out is False

    @pytest.mark.anyio
    async def test_failing_command(self, mock_cli, tmp_path):
        """Failing command returns non-zero exit code."""
        qa = QAAgent(mock_cli)

        result = await qa._run_tests(
            command=f"{sys.executable} -c \"import sys; sys.exit(1)\"",
            cwd=str(tmp_path),
            timeout=30,
        )

        assert result.returncode == 1
        assert result.timed_out is False

    @pytest.mark.anyio
    async def test_captures_stdout(self, mock_cli, tmp_path):
        """Captures stdout from test command."""
        qa = QAAgent(mock_cli)

        result = await qa._run_tests(
            command=f"{sys.executable} -c \"print('test output')\"",
            cwd=str(tmp_path),
            timeout=30,
        )

        assert "test output" in result.stdout

    @pytest.mark.anyio
    async def test_captures_stderr(self, mock_cli, tmp_path):
        """Captures stderr from test command."""
        qa = QAAgent(mock_cli)

        result = await qa._run_tests(
            command=f"{sys.executable} -c \"import sys; sys.stderr.write('error msg')\"",
            cwd=str(tmp_path),
            timeout=30,
        )

        assert "error msg" in result.stderr

    @pytest.mark.anyio
    async def test_timeout_handling(self, mock_cli, tmp_path):
        """Timeout returns exit 124 and timed_out=True."""
        qa = QAAgent(mock_cli)

        result = await qa._run_tests(
            command=f"{sys.executable} -c \"import time; time.sleep(10)\"",
            cwd=str(tmp_path),
            timeout=0.1,  # Very short timeout
        )

        assert result.returncode == 124
        assert result.timed_out is True
        assert "timed out" in result.stderr.lower()

    @pytest.mark.anyio
    async def test_respects_working_directory(self, mock_cli, tmp_path):
        """Uses specified working directory."""
        qa = QAAgent(mock_cli)

        # Create a file in tmp_path
        test_file = tmp_path / "test_marker.txt"
        test_file.write_text("marker content")

        result = await qa._run_tests(
            command=f"{sys.executable} -c \"import os; print(os.listdir('.'))\"",
            cwd=str(tmp_path),
            timeout=30,
        )

        assert "test_marker.txt" in result.stdout


# ==================== QAAgent._analyze_failure Tests ====================


class TestQAAgentAnalyzeFailure:
    """Test QAAgent._analyze_failure method."""

    @pytest.fixture
    def mock_cli(self):
        """Create mock ClaudeCLIWrapper with execute method."""
        cli = MagicMock(spec=ClaudeCLIWrapper)
        cli.execute = AsyncMock()
        return cli

    @pytest.mark.anyio
    async def test_returns_structured_json(self, mock_cli):
        """Returns structured analysis from Claude response."""
        # Mock Claude response with valid JSON
        mock_response = ClaudeCLIResponse(
            content='{"failure_summary": "Test failed", "root_cause": "Bug", "fix_instructions": "Fix it"}',
            messages=[],
            usage=ClaudeCLIUsage(),
            raw={},
        )
        mock_cli.execute.return_value = mock_response

        qa = QAAgent(mock_cli)
        result = await qa._analyze_failure(
            test_command="pytest",
            exit_code=1,
            stdout="FAILED",
            stderr="AssertionError",
            task_description="Test task",
            working_dir="/tmp",
        )

        assert result["failure_summary"] == "Test failed"
        assert result["root_cause"] == "Bug"
        assert result["fix_instructions"] == "Fix it"

    @pytest.mark.anyio
    async def test_handles_cli_errors_gracefully(self, mock_cli):
        """Returns generic analysis on CLI error."""
        mock_cli.execute.side_effect = Exception("CLI error")

        qa = QAAgent(mock_cli)
        result = await qa._analyze_failure(
            test_command="pytest",
            exit_code=1,
            stdout="",
            stderr="",
            task_description="Test",
            working_dir="/tmp",
        )

        assert "exit code 1" in result["failure_summary"]
        assert "manually" in result["fix_instructions"].lower()

    @pytest.mark.anyio
    async def test_handles_invalid_json_response(self, mock_cli):
        """Returns generic analysis on invalid JSON."""
        mock_response = ClaudeCLIResponse(
            content="This is not valid JSON",
            messages=[],
            usage=ClaudeCLIUsage(),
            raw={},
        )
        mock_cli.execute.return_value = mock_response

        qa = QAAgent(mock_cli)
        result = await qa._analyze_failure(
            test_command="pytest",
            exit_code=1,
            stdout="",
            stderr="",
            task_description="Test",
            working_dir="/tmp",
        )

        assert result["failure_summary"] is not None
        assert result["fix_instructions"] is not None

    @pytest.mark.anyio
    async def test_prompt_includes_all_fields(self, mock_cli):
        """Analysis prompt includes all required fields."""
        mock_response = ClaudeCLIResponse(
            content='{"failure_summary": "test", "root_cause": "test", "fix_instructions": "test"}',
            messages=[],
            usage=ClaudeCLIUsage(),
            raw={},
        )
        mock_cli.execute.return_value = mock_response

        qa = QAAgent(mock_cli)
        await qa._analyze_failure(
            test_command="pytest tests/",
            exit_code=2,
            stdout="stdout content",
            stderr="stderr content",
            task_description="My task",
            working_dir="/my/dir",
        )

        # Check that execute was called with prompt containing all fields
        call_args = mock_cli.execute.call_args
        prompt = call_args[0][0]

        assert "pytest tests/" in prompt
        assert "2" in prompt  # exit code
        assert "stdout content" in prompt
        assert "stderr content" in prompt
        assert "My task" in prompt
        assert "/my/dir" in prompt

    @pytest.mark.anyio
    async def test_truncates_long_output(self, mock_cli):
        """Truncates very long stdout/stderr."""
        mock_response = ClaudeCLIResponse(
            content='{"failure_summary": "test", "root_cause": "test", "fix_instructions": "test"}',
            messages=[],
            usage=ClaudeCLIUsage(),
            raw={},
        )
        mock_cli.execute.return_value = mock_response

        qa = QAAgent(mock_cli)
        long_output = "x" * 10000

        await qa._analyze_failure(
            test_command="pytest",
            exit_code=1,
            stdout=long_output,
            stderr=long_output,
            task_description="Test",
            working_dir="/tmp",
        )

        # Prompt should be truncated
        call_args = mock_cli.execute.call_args
        prompt = call_args[0][0]

        # Should have truncation indicator
        assert "truncated" in prompt


# ==================== QAAgent.validate Tests ====================


class TestQAAgentValidate:
    """Test QAAgent.validate method."""

    @pytest.fixture
    def mock_cli(self):
        """Create mock ClaudeCLIWrapper."""
        cli = MagicMock(spec=ClaudeCLIWrapper)
        cli.execute = AsyncMock()
        return cli

    @pytest.mark.anyio
    async def test_passing_tests_return_pass_verdict(self, mock_cli, tmp_path):
        """Passing tests return verdict=pass."""
        qa = QAAgent(mock_cli)

        result = await qa.validate(
            task_id="123",
            task_description="Test task",
            test_command=f"{sys.executable} -c \"print('OK')\"",
            working_dir=str(tmp_path),
        )

        assert result["verdict"] == "pass"
        assert result["test_exit_code"] == 0
        assert result["task_id"] == "123"
        assert result["failure_analysis"] is None
        assert result["fix_instructions"] is None

    @pytest.mark.anyio
    async def test_failing_tests_call_analyze_and_return_fail(self, mock_cli, tmp_path):
        """Failing tests call analyze and return verdict=fail."""
        mock_response = ClaudeCLIResponse(
            content='{"failure_summary": "Test failed", "root_cause": "Bug", "fix_instructions": "Fix bug"}',
            messages=[],
            usage=ClaudeCLIUsage(),
            raw={},
        )
        mock_cli.execute.return_value = mock_response

        qa = QAAgent(mock_cli)

        result = await qa.validate(
            task_id="456",
            task_description="Test task",
            test_command=f"{sys.executable} -c \"import sys; sys.exit(1)\"",
            working_dir=str(tmp_path),
        )

        assert result["verdict"] == "fail"
        assert result["test_exit_code"] == 1
        assert result["task_id"] == "456"
        assert result["failure_analysis"] == "Test failed"
        assert result["fix_instructions"] == "Fix bug"

        # Verify analyze was called
        mock_cli.execute.assert_called_once()

    @pytest.mark.anyio
    async def test_timeout_returns_error_verdict(self, mock_cli, tmp_path):
        """Timeout returns verdict=error."""
        qa = QAAgent(mock_cli, max_test_timeout=300)

        result = await qa.validate(
            task_id="789",
            task_description="Slow test",
            test_command=f"{sys.executable} -c \"import time; time.sleep(10)\"",
            working_dir=str(tmp_path),
            timeout=0.1,  # Very short timeout
        )

        assert result["verdict"] == "error"
        assert result["test_exit_code"] == 124
        assert "timed out" in result["failure_analysis"].lower()
        assert "timeout" in result["fix_instructions"].lower()

        # Analysis should NOT be called for timeout
        mock_cli.execute.assert_not_called()

    @pytest.mark.anyio
    async def test_respects_max_test_timeout(self, mock_cli, tmp_path):
        """Enforces max_test_timeout limit."""
        qa = QAAgent(mock_cli, max_test_timeout=1)

        result = await qa.validate(
            task_id="999",
            task_description="Long test",
            test_command=f"{sys.executable} -c \"import time; time.sleep(10)\"",
            working_dir=str(tmp_path),
            timeout=1000,  # High timeout, but max is 1
        )

        # Should timeout due to max_test_timeout=1
        assert result["verdict"] == "error"
        assert result["test_exit_code"] == 124

    @pytest.mark.anyio
    async def test_includes_stdout_and_stderr_in_result(self, mock_cli, tmp_path):
        """Result includes test stdout and stderr."""
        qa = QAAgent(mock_cli)

        result = await qa.validate(
            task_id="123",
            task_description="Test",
            test_command=f'{sys.executable} -c "import sys; print(\'stdout msg\'); sys.stderr.write(\'stderr msg\')"',
            working_dir=str(tmp_path),
        )

        assert "stdout msg" in result["test_stdout"]
        assert "stderr msg" in result["test_stderr"]


# ==================== Integration Tests ====================


class TestQAAgentIntegration:
    """Integration tests with mocked CLI."""

    @pytest.fixture
    def mock_cli(self):
        """Create mock ClaudeCLIWrapper."""
        cli = MagicMock(spec=ClaudeCLIWrapper)
        cli.execute = AsyncMock()
        return cli

    @pytest.mark.anyio
    async def test_full_pass_flow(self, mock_cli, tmp_path):
        """Full validation flow for passing tests."""
        qa = QAAgent(mock_cli)

        # Create a simple passing test script
        test_script = tmp_path / "test_simple.py"
        test_script.write_text("def test_pass(): assert True")

        result = await qa.validate(
            task_id="integration-pass",
            task_description="Simple passing test",
            test_command=f"{sys.executable} -c \"print('All tests passed')\"",
            working_dir=str(tmp_path),
        )

        assert result["verdict"] == "pass"
        assert result["test_exit_code"] == 0
        assert result["failure_analysis"] is None
        # CLI should NOT be called for passing tests
        mock_cli.execute.assert_not_called()

    @pytest.mark.anyio
    async def test_full_fail_flow_with_analysis(self, mock_cli, tmp_path):
        """Full validation flow for failing tests with analysis."""
        mock_response = ClaudeCLIResponse(
            content='{"failure_summary": "Assertion failed in test_auth", "root_cause": "Missing authentication", "fix_instructions": "Add auth check"}',
            messages=[],
            usage=ClaudeCLIUsage(),
            raw={},
        )
        mock_cli.execute.return_value = mock_response

        qa = QAAgent(mock_cli)

        result = await qa.validate(
            task_id="integration-fail",
            task_description="Auth test",
            test_command=f"{sys.executable} -c \"import sys; print('FAILED test_auth'); sys.exit(1)\"",
            working_dir=str(tmp_path),
        )

        assert result["verdict"] == "fail"
        assert result["test_exit_code"] == 1
        assert result["failure_analysis"] == "Assertion failed in test_auth"
        assert result["fix_instructions"] == "Add auth check"
        assert "FAILED test_auth" in result["test_stdout"]

        # CLI should be called for analysis
        mock_cli.execute.assert_called_once()

    @pytest.mark.anyio
    async def test_full_timeout_flow(self, mock_cli, tmp_path):
        """Full validation flow for timeout case."""
        qa = QAAgent(mock_cli, max_test_timeout=10)

        result = await qa.validate(
            task_id="integration-timeout",
            task_description="Slow test",
            test_command=f"{sys.executable} -c \"import time; time.sleep(30)\"",
            working_dir=str(tmp_path),
            timeout=0.1,
        )

        assert result["verdict"] == "error"
        assert result["test_exit_code"] == 124
        assert "timed out" in result["test_stderr"].lower()
        # CLI should NOT be called for timeout
        mock_cli.execute.assert_not_called()

    @pytest.mark.anyio
    async def test_validate_with_real_command(self, mock_cli, tmp_path):
        """Validate works with shell commands."""
        qa = QAAgent(mock_cli)

        result = await qa.validate(
            task_id="shell-test",
            task_description="Shell command test",
            test_command="echo 'hello world'",
            working_dir=str(tmp_path),
        )

        assert result["verdict"] == "pass"
        assert "hello world" in result["test_stdout"]


# ==================== Observability Tests ====================


class TestQAAgentObservability:
    """Test QAAgent tracing and logging."""

    @pytest.fixture
    def mock_cli(self):
        """Create mock ClaudeCLIWrapper."""
        cli = MagicMock(spec=ClaudeCLIWrapper)
        cli.execute = AsyncMock()
        return cli

    @pytest.mark.anyio
    async def test_validate_uses_trace_span(self, mock_cli, tmp_path):
        """validate() uses trace_span for observability."""
        qa = QAAgent(mock_cli)

        with patch("auto_gsd.qa_agent.trace_span") as mock_trace:
            # Make trace_span return a context manager
            mock_trace.return_value.__enter__ = MagicMock()
            mock_trace.return_value.__exit__ = MagicMock()

            await qa.validate(
                task_id="trace-test",
                task_description="Test",
                test_command=f"{sys.executable} -c \"print('OK')\"",
                working_dir=str(tmp_path),
            )

            mock_trace.assert_called_once()
            call_args = mock_trace.call_args
            assert call_args[0][0] == "qa_validation"
            assert call_args[1]["task_id"] == "trace-test"


# ==================== Property Tests ====================


class TestQAAgentProperties:
    """Test QAAgent properties."""

    def test_max_test_timeout_property(self):
        """max_test_timeout returns configured value."""
        cli = MagicMock(spec=ClaudeCLIWrapper)
        qa = QAAgent(cli, max_test_timeout=600)

        assert qa.max_test_timeout == 600

    def test_default_max_test_timeout(self):
        """Default max_test_timeout is 300."""
        cli = MagicMock(spec=ClaudeCLIWrapper)
        qa = QAAgent(cli)

        assert qa.max_test_timeout == 300


# ==================== Prompt Template Tests ====================


class TestQAAnalysisPrompt:
    """Test QA_ANALYSIS_PROMPT template."""

    def test_prompt_has_required_placeholders(self):
        """Prompt template has all required placeholders."""
        assert "$test_command" in QA_ANALYSIS_PROMPT
        assert "$exit_code" in QA_ANALYSIS_PROMPT
        assert "$working_dir" in QA_ANALYSIS_PROMPT
        assert "$stdout" in QA_ANALYSIS_PROMPT
        assert "$stderr" in QA_ANALYSIS_PROMPT
        assert "$task_description" in QA_ANALYSIS_PROMPT

    def test_prompt_requests_json_format(self):
        """Prompt asks for JSON response format."""
        assert "JSON" in QA_ANALYSIS_PROMPT
        assert "verdict" in QA_ANALYSIS_PROMPT
        assert "failure_summary" in QA_ANALYSIS_PROMPT
        assert "fix_instructions" in QA_ANALYSIS_PROMPT


# ==================== anyio Configuration ====================


@pytest.fixture(scope="session")
def anyio_backend():
    """Configure anyio to use asyncio backend for tests."""
    return "asyncio"
