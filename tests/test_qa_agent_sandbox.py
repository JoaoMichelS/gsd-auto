"""Tests for QAAgent sandbox and metrics integration.

Tests the sandbox isolation (SAFE-01, SAFE-02) and metrics tracking (OBS-01)
functionality added in plan 08-04.
"""
import sys
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from auto_gsd.qa_agent import QAAgent, QAVerdict, TestResult
from auto_gsd.claude_cli import ClaudeCLIWrapper, ClaudeCLIResponse, ClaudeCLIUsage
from auto_gsd.async_sandbox import AsyncDockerSandbox, ContainerConfig, SandboxResult
from auto_gsd.metrics import MetricsCollector


# ==================== Sandbox Mode Tests ====================


class TestQAAgentSandboxMode:
    """Test QAAgent sandbox mode activation and configuration."""

    @pytest.fixture
    def mock_cli(self):
        """Create mock ClaudeCLIWrapper."""
        cli = MagicMock(spec=ClaudeCLIWrapper)
        cli.execute = AsyncMock()
        return cli

    def test_use_sandbox_false_by_default(self, mock_cli):
        """use_sandbox is False by default."""
        qa = QAAgent(mock_cli)
        assert qa.use_sandbox is False

    def test_use_sandbox_creates_default_sandbox(self, mock_cli):
        """use_sandbox=True creates default sandbox if none provided."""
        qa = QAAgent(mock_cli, use_sandbox=True)
        assert qa.use_sandbox is True
        assert qa._sandbox is not None
        assert qa._owns_sandbox is True

    def test_use_sandbox_with_custom_sandbox(self, mock_cli):
        """Custom sandbox can be injected."""
        custom_sandbox = MagicMock(spec=AsyncDockerSandbox)
        qa = QAAgent(mock_cli, use_sandbox=True, sandbox=custom_sandbox)

        assert qa.use_sandbox is True
        assert qa._sandbox is custom_sandbox
        assert qa._owns_sandbox is False

    def test_use_sandbox_false_ignores_sandbox(self, mock_cli):
        """use_sandbox=False does not use provided sandbox."""
        custom_sandbox = MagicMock(spec=AsyncDockerSandbox)
        qa = QAAgent(mock_cli, use_sandbox=False, sandbox=custom_sandbox)

        assert qa.use_sandbox is False
        # sandbox is stored but won't be used
        assert qa._sandbox is custom_sandbox

    def test_agent_id_default(self, mock_cli):
        """Default agent_id is 'qa-default'."""
        qa = QAAgent(mock_cli)
        assert qa.agent_id == "qa-default"

    def test_agent_id_custom(self, mock_cli):
        """Custom agent_id can be set."""
        qa = QAAgent(mock_cli, agent_id="qa-test-123")
        assert qa.agent_id == "qa-test-123"


# ==================== Sandboxed Test Execution Tests ====================


class TestQAAgentSandboxedExecution:
    """Test sandboxed test execution."""

    @pytest.fixture
    def mock_cli(self):
        """Create mock ClaudeCLIWrapper."""
        cli = MagicMock(spec=ClaudeCLIWrapper)
        cli.execute = AsyncMock()
        return cli

    @pytest.fixture
    def mock_sandbox(self):
        """Create mock AsyncDockerSandbox."""
        sandbox = MagicMock(spec=AsyncDockerSandbox)
        sandbox.run_command = AsyncMock()
        sandbox.cleanup = AsyncMock()
        return sandbox

    @pytest.mark.anyio
    async def test_sandbox_run_command_called(self, mock_cli, mock_sandbox):
        """run_command called with correct parameters when sandbox enabled."""
        mock_sandbox.run_command.return_value = SandboxResult(
            exit_code=0,
            stdout="OK",
            stderr="",
            timed_out=False,
            duration_ms=100.0,
        )

        qa = QAAgent(mock_cli, use_sandbox=True, sandbox=mock_sandbox)

        result = await qa.validate(
            task_id="test-123",
            task_description="Test task",
            test_command="pytest tests/",
            working_dir="/path/to/project",
            timeout=60,
        )

        mock_sandbox.run_command.assert_called_once_with(
            command="pytest tests/",
            working_dir="/path/to/project",
            timeout_seconds=60,
        )
        assert result["verdict"] == "pass"

    @pytest.mark.anyio
    async def test_sandbox_timeout_returns_exit_124(self, mock_cli, mock_sandbox):
        """Sandbox timeout returns exit code 124."""
        mock_sandbox.run_command.return_value = SandboxResult(
            exit_code=124,
            stdout="",
            stderr="Timed out after 60s",
            timed_out=True,
            duration_ms=60000.0,
        )

        qa = QAAgent(mock_cli, use_sandbox=True, sandbox=mock_sandbox)

        result = await qa.validate(
            task_id="test-timeout",
            task_description="Slow test",
            test_command="pytest tests/",
            working_dir="/path/to/project",
            timeout=60,
        )

        assert result["verdict"] == "error"
        assert result["test_exit_code"] == 124
        assert "timed out" in result["failure_analysis"].lower()

    @pytest.mark.anyio
    async def test_sandbox_failure_analyzed(self, mock_cli, mock_sandbox):
        """Sandbox test failure triggers analysis."""
        mock_sandbox.run_command.return_value = SandboxResult(
            exit_code=1,
            stdout="FAILED test_auth.py",
            stderr="AssertionError",
            timed_out=False,
            duration_ms=500.0,
        )

        mock_response = ClaudeCLIResponse(
            content='{"failure_summary": "Test failed", "root_cause": "Bug", "fix_instructions": "Fix it"}',
            messages=[],
            usage=ClaudeCLIUsage(),
            raw={},
        )
        mock_cli.execute.return_value = mock_response

        qa = QAAgent(mock_cli, use_sandbox=True, sandbox=mock_sandbox)

        result = await qa.validate(
            task_id="test-fail",
            task_description="Failing test",
            test_command="pytest tests/",
            working_dir="/path/to/project",
        )

        assert result["verdict"] == "fail"
        assert result["failure_analysis"] == "Test failed"
        mock_cli.execute.assert_called_once()

    @pytest.mark.anyio
    async def test_sandbox_preserves_stdout_stderr(self, mock_cli, mock_sandbox):
        """Sandbox result stdout/stderr preserved in result."""
        mock_sandbox.run_command.return_value = SandboxResult(
            exit_code=0,
            stdout="test output here",
            stderr="warning message",
            timed_out=False,
            duration_ms=100.0,
        )

        qa = QAAgent(mock_cli, use_sandbox=True, sandbox=mock_sandbox)

        result = await qa.validate(
            task_id="test-output",
            task_description="Test",
            test_command="pytest",
            working_dir="/tmp",
        )

        assert result["test_stdout"] == "test output here"
        assert result["test_stderr"] == "warning message"


# ==================== Cleanup Tests ====================


class TestQAAgentCleanup:
    """Test QAAgent cleanup behavior."""

    @pytest.fixture
    def mock_cli(self):
        """Create mock ClaudeCLIWrapper."""
        return MagicMock(spec=ClaudeCLIWrapper)

    @pytest.fixture
    def mock_sandbox(self):
        """Create mock AsyncDockerSandbox."""
        sandbox = MagicMock(spec=AsyncDockerSandbox)
        sandbox.cleanup = AsyncMock()
        return sandbox

    @pytest.mark.anyio
    async def test_cleanup_closes_owned_sandbox(self, mock_cli):
        """cleanup() closes sandbox created internally."""
        qa = QAAgent(mock_cli, use_sandbox=True)

        # Replace the created sandbox with a mock for verification
        mock_sandbox = MagicMock(spec=AsyncDockerSandbox)
        mock_sandbox.cleanup = AsyncMock()
        qa._sandbox = mock_sandbox
        qa._owns_sandbox = True

        await qa.cleanup()

        mock_sandbox.cleanup.assert_called_once()
        assert qa._sandbox is None
        assert qa._owns_sandbox is False

    @pytest.mark.anyio
    async def test_cleanup_does_not_close_injected_sandbox(self, mock_cli, mock_sandbox):
        """cleanup() does not close injected sandbox."""
        qa = QAAgent(mock_cli, use_sandbox=True, sandbox=mock_sandbox)

        await qa.cleanup()

        mock_sandbox.cleanup.assert_not_called()

    @pytest.mark.anyio
    async def test_context_manager_cleanup(self, mock_cli):
        """Async context manager calls cleanup on exit."""
        qa = QAAgent(mock_cli, use_sandbox=True)

        mock_sandbox = MagicMock(spec=AsyncDockerSandbox)
        mock_sandbox.cleanup = AsyncMock()
        qa._sandbox = mock_sandbox
        qa._owns_sandbox = True

        async with qa:
            pass

        mock_sandbox.cleanup.assert_called_once()


# ==================== Metrics Integration Tests ====================


class TestQAAgentMetrics:
    """Test QAAgent metrics recording."""

    @pytest.fixture
    def mock_cli(self):
        """Create mock ClaudeCLIWrapper."""
        cli = MagicMock(spec=ClaudeCLIWrapper)
        cli.execute = AsyncMock()
        return cli

    @pytest.fixture
    def metrics_collector(self):
        """Create MetricsCollector."""
        return MetricsCollector()

    @pytest.mark.anyio
    async def test_metrics_recorded_on_failure_analysis(self, mock_cli, metrics_collector, tmp_path):
        """Metrics recorded when analyzing failure."""
        mock_response = ClaudeCLIResponse(
            content='{"failure_summary": "Test failed", "root_cause": "Bug", "fix_instructions": "Fix it"}',
            messages=[],
            usage=ClaudeCLIUsage(
                input_tokens=500,
                output_tokens=100,
                cache_read_input_tokens=50,
                cache_creation_input_tokens=25,
            ),
            raw={},
        )
        mock_cli.execute.return_value = mock_response

        qa = QAAgent(
            mock_cli,
            metrics=metrics_collector,
            agent_id="qa-metrics-test",
        )

        # Run a failing test to trigger analysis
        await qa.validate(
            task_id="metrics-test",
            task_description="Test",
            test_command=f"{sys.executable} -c \"import sys; sys.exit(1)\"",
            working_dir=str(tmp_path),
        )

        # Check metrics were recorded
        agent_metrics = metrics_collector.get_agent_metrics("qa", "qa-metrics-test")
        assert agent_metrics is not None
        assert agent_metrics.operation_count == 1
        assert agent_metrics.total_input_tokens == 500
        assert agent_metrics.total_output_tokens == 100
        assert agent_metrics.total_cache_read_tokens == 50
        assert agent_metrics.total_cache_write_tokens == 25

    @pytest.mark.anyio
    async def test_no_metrics_without_collector(self, mock_cli, tmp_path):
        """No crash when metrics collector not provided."""
        mock_response = ClaudeCLIResponse(
            content='{"failure_summary": "Test failed", "root_cause": "Bug", "fix_instructions": "Fix it"}',
            messages=[],
            usage=ClaudeCLIUsage(),
            raw={},
        )
        mock_cli.execute.return_value = mock_response

        qa = QAAgent(mock_cli)  # No metrics collector

        # Should work without error
        result = await qa.validate(
            task_id="no-metrics",
            task_description="Test",
            test_command=f"{sys.executable} -c \"import sys; sys.exit(1)\"",
            working_dir=str(tmp_path),
        )

        assert result["verdict"] == "fail"

    @pytest.mark.anyio
    async def test_no_metrics_on_passing_tests(self, mock_cli, metrics_collector, tmp_path):
        """No metrics recorded for passing tests (no CLI call)."""
        qa = QAAgent(
            mock_cli,
            metrics=metrics_collector,
            agent_id="qa-pass-test",
        )

        result = await qa.validate(
            task_id="pass-test",
            task_description="Test",
            test_command=f"{sys.executable} -c \"print('OK')\"",
            working_dir=str(tmp_path),
        )

        assert result["verdict"] == "pass"

        # No metrics should be recorded (no CLI call for passing tests)
        agent_metrics = metrics_collector.get_agent_metrics("qa", "qa-pass-test")
        assert agent_metrics is None

    @pytest.mark.anyio
    async def test_multiple_operations_accumulate(self, mock_cli, metrics_collector, tmp_path):
        """Multiple operations accumulate metrics."""
        mock_response = ClaudeCLIResponse(
            content='{"failure_summary": "Test failed", "root_cause": "Bug", "fix_instructions": "Fix it"}',
            messages=[],
            usage=ClaudeCLIUsage(input_tokens=100, output_tokens=50),
            raw={},
        )
        mock_cli.execute.return_value = mock_response

        qa = QAAgent(
            mock_cli,
            metrics=metrics_collector,
            agent_id="qa-multi",
        )

        # Run multiple failing validations
        for i in range(3):
            await qa.validate(
                task_id=f"multi-{i}",
                task_description="Test",
                test_command=f"{sys.executable} -c \"import sys; sys.exit(1)\"",
                working_dir=str(tmp_path),
            )

        agent_metrics = metrics_collector.get_agent_metrics("qa", "qa-multi")
        assert agent_metrics is not None
        assert agent_metrics.operation_count == 3
        assert agent_metrics.total_input_tokens == 300
        assert agent_metrics.total_output_tokens == 150


# ==================== Direct Execution Backwards Compatibility ====================


class TestQAAgentDirectExecution:
    """Test backwards compatibility with direct execution mode."""

    @pytest.fixture
    def mock_cli(self):
        """Create mock ClaudeCLIWrapper."""
        cli = MagicMock(spec=ClaudeCLIWrapper)
        cli.execute = AsyncMock()
        return cli

    @pytest.mark.anyio
    async def test_direct_execution_works_without_sandbox(self, mock_cli, tmp_path):
        """Direct execution works when use_sandbox=False."""
        qa = QAAgent(mock_cli, use_sandbox=False)

        result = await qa.validate(
            task_id="direct-test",
            task_description="Test",
            test_command=f"{sys.executable} -c \"print('direct OK')\"",
            working_dir=str(tmp_path),
        )

        assert result["verdict"] == "pass"
        assert "direct OK" in result["test_stdout"]

    @pytest.mark.anyio
    async def test_direct_execution_timeout(self, mock_cli, tmp_path):
        """Direct execution handles timeout."""
        qa = QAAgent(mock_cli, use_sandbox=False, max_test_timeout=10)

        result = await qa.validate(
            task_id="direct-timeout",
            task_description="Slow test",
            test_command=f"{sys.executable} -c \"import time; time.sleep(10)\"",
            working_dir=str(tmp_path),
            timeout=0.1,
        )

        assert result["verdict"] == "error"
        assert result["test_exit_code"] == 124


# ==================== Combined Sandbox + Metrics Tests ====================


class TestQAAgentCombined:
    """Test combined sandbox and metrics functionality."""

    @pytest.fixture
    def mock_cli(self):
        """Create mock ClaudeCLIWrapper."""
        cli = MagicMock(spec=ClaudeCLIWrapper)
        cli.execute = AsyncMock()
        return cli

    @pytest.fixture
    def mock_sandbox(self):
        """Create mock AsyncDockerSandbox."""
        sandbox = MagicMock(spec=AsyncDockerSandbox)
        sandbox.run_command = AsyncMock()
        sandbox.cleanup = AsyncMock()
        return sandbox

    @pytest.fixture
    def metrics_collector(self):
        """Create MetricsCollector."""
        return MetricsCollector()

    @pytest.mark.anyio
    async def test_sandbox_and_metrics_together(
        self, mock_cli, mock_sandbox, metrics_collector
    ):
        """Sandbox and metrics can be used together."""
        mock_sandbox.run_command.return_value = SandboxResult(
            exit_code=1,
            stdout="FAILED",
            stderr="",
            timed_out=False,
            duration_ms=100.0,
        )

        mock_response = ClaudeCLIResponse(
            content='{"failure_summary": "Test failed", "root_cause": "Bug", "fix_instructions": "Fix it"}',
            messages=[],
            usage=ClaudeCLIUsage(input_tokens=200, output_tokens=80),
            raw={},
        )
        mock_cli.execute.return_value = mock_response

        qa = QAAgent(
            mock_cli,
            use_sandbox=True,
            sandbox=mock_sandbox,
            metrics=metrics_collector,
            agent_id="qa-combined",
        )

        result = await qa.validate(
            task_id="combined-test",
            task_description="Test",
            test_command="pytest tests/",
            working_dir="/tmp",
        )

        # Verify sandbox was used
        mock_sandbox.run_command.assert_called_once()

        # Verify metrics were recorded
        agent_metrics = metrics_collector.get_agent_metrics("qa", "qa-combined")
        assert agent_metrics is not None
        assert agent_metrics.total_input_tokens == 200

        # Verify result is correct
        assert result["verdict"] == "fail"


# ==================== anyio Configuration ====================


@pytest.fixture(scope="session")
def anyio_backend():
    """Configure anyio to use asyncio backend for tests."""
    return "asyncio"
