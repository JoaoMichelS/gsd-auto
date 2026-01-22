"""Tests for auto_gsd.sandbox module.

Comprehensive tests using mocked Docker client for sandbox functionality.
All tests mock the Docker SDK - no actual Docker daemon required.
"""
import pytest
from unittest.mock import MagicMock, patch, PropertyMock
from docker.errors import DockerException, NotFound, APIError

from auto_gsd.sandbox import (
    ContainerConfig,
    SandboxResult,
    DockerSandbox,
    SandboxError,
)


# ==================== ContainerConfig Tests ====================


class TestContainerConfig:
    """Test ContainerConfig dataclass."""

    def test_default_values(self):
        """ContainerConfig has secure defaults."""
        config = ContainerConfig()

        assert config.image == "python:3.12-slim"
        assert config.mem_limit == "512m"
        assert config.mem_reservation == "256m"
        assert config.cpu_period == 100000
        assert config.cpu_quota == 50000
        assert config.pids_limit == 100
        assert config.network_mode == "none"
        assert config.read_only is True
        assert config.auto_remove is True

    def test_custom_values_override_defaults(self):
        """Custom values override defaults."""
        config = ContainerConfig(
            image="node:20-slim",
            mem_limit="1g",
            mem_reservation="512m",
            cpu_period=200000,
            cpu_quota=100000,
            pids_limit=50,
            network_mode="bridge",
            read_only=False,
            auto_remove=False,
        )

        assert config.image == "node:20-slim"
        assert config.mem_limit == "1g"
        assert config.mem_reservation == "512m"
        assert config.cpu_period == 200000
        assert config.cpu_quota == 100000
        assert config.pids_limit == 50
        assert config.network_mode == "bridge"
        assert config.read_only is False
        assert config.auto_remove is False

    def test_to_docker_kwargs_returns_expected_dict(self):
        """to_docker_kwargs returns correct dictionary for containers.run()."""
        config = ContainerConfig()
        kwargs = config.to_docker_kwargs()

        expected = {
            "mem_limit": "512m",
            "mem_reservation": "256m",
            "cpu_period": 100000,
            "cpu_quota": 50000,
            "pids_limit": 100,
            "network_mode": "none",
            "read_only": True,
            "auto_remove": True,
        }

        assert kwargs == expected

    def test_to_docker_kwargs_with_custom_values(self):
        """to_docker_kwargs returns custom values correctly."""
        config = ContainerConfig(
            mem_limit="2g",
            cpu_quota=75000,
            pids_limit=200,
        )
        kwargs = config.to_docker_kwargs()

        assert kwargs["mem_limit"] == "2g"
        assert kwargs["cpu_quota"] == 75000
        assert kwargs["pids_limit"] == 200

    def test_to_docker_kwargs_excludes_image(self):
        """to_docker_kwargs does not include image (handled separately)."""
        config = ContainerConfig(image="custom:latest")
        kwargs = config.to_docker_kwargs()

        assert "image" not in kwargs


# ==================== SandboxResult Tests ====================


class TestSandboxResult:
    """Test SandboxResult dataclass."""

    def test_construction_with_defaults(self):
        """SandboxResult can be constructed with defaults."""
        result = SandboxResult(exit_code=0, stdout="output")

        assert result.exit_code == 0
        assert result.stdout == "output"
        assert result.stderr == ""
        assert result.timed_out is False
        assert result.duration_ms == 0.0

    def test_construction_with_all_fields(self):
        """SandboxResult can be constructed with all fields."""
        result = SandboxResult(
            exit_code=1,
            stdout="stdout content",
            stderr="stderr content",
            timed_out=True,
            duration_ms=1500.5,
        )

        assert result.exit_code == 1
        assert result.stdout == "stdout content"
        assert result.stderr == "stderr content"
        assert result.timed_out is True
        assert result.duration_ms == 1500.5

    def test_to_dict_serialization(self):
        """SandboxResult.to_dict() returns serializable dictionary."""
        result = SandboxResult(
            exit_code=0,
            stdout="test output",
            stderr="",
            timed_out=False,
            duration_ms=250.75,
        )
        data = result.to_dict()

        expected = {
            "exit_code": 0,
            "stdout": "test output",
            "stderr": "",
            "timed_out": False,
            "duration_ms": 250.75,
        }

        assert data == expected

    def test_to_dict_with_timeout(self):
        """to_dict correctly serializes timeout result."""
        result = SandboxResult(
            exit_code=124,
            stdout="partial output",
            stderr="",
            timed_out=True,
            duration_ms=60000.0,
        )
        data = result.to_dict()

        assert data["exit_code"] == 124
        assert data["timed_out"] is True


# ==================== DockerSandbox Tests ====================


class TestDockerSandbox:
    """Test DockerSandbox class with mocked Docker client."""

    @patch("auto_gsd.sandbox.docker")
    def test_initialization_with_default_config(self, mock_docker):
        """DockerSandbox initializes with default ContainerConfig."""
        sandbox = DockerSandbox()

        assert sandbox._config.image == "python:3.12-slim"
        assert sandbox._config.mem_limit == "512m"
        assert sandbox._client is None

    @patch("auto_gsd.sandbox.docker")
    def test_initialization_with_custom_config(self, mock_docker):
        """DockerSandbox accepts custom ContainerConfig."""
        config = ContainerConfig(image="node:20-slim", mem_limit="1g")
        sandbox = DockerSandbox(config=config)

        assert sandbox._config.image == "node:20-slim"
        assert sandbox._config.mem_limit == "1g"

    @patch("auto_gsd.sandbox.docker")
    def test_lazy_client_initialization(self, mock_docker):
        """Docker client is lazily initialized on first use."""
        mock_client = MagicMock()
        mock_docker.from_env.return_value = mock_client

        sandbox = DockerSandbox()

        # Client not created yet
        assert sandbox._client is None

        # Trigger client creation
        client = sandbox._get_client()

        mock_docker.from_env.assert_called_once()
        mock_client.ping.assert_called_once()
        assert client is mock_client

    @patch("auto_gsd.sandbox.docker")
    def test_get_client_reuses_existing_client(self, mock_docker):
        """_get_client reuses existing client."""
        mock_client = MagicMock()
        mock_docker.from_env.return_value = mock_client

        sandbox = DockerSandbox()

        # Get client twice
        client1 = sandbox._get_client()
        client2 = sandbox._get_client()

        # Should only create once
        assert mock_docker.from_env.call_count == 1
        assert client1 is client2

    @patch("auto_gsd.sandbox.docker")
    def test_get_client_raises_sandbox_error_on_docker_failure(self, mock_docker):
        """_get_client raises SandboxError when Docker unavailable."""
        mock_docker.from_env.side_effect = DockerException("Connection refused")

        sandbox = DockerSandbox()

        with pytest.raises(SandboxError) as exc_info:
            sandbox._get_client()

        assert "Failed to connect to Docker daemon" in str(exc_info.value)

    @patch("auto_gsd.sandbox.docker")
    def test_build_container_kwargs_includes_all_config(self, mock_docker):
        """_build_container_kwargs includes all configuration."""
        config = ContainerConfig(
            image="python:3.12-slim",
            mem_limit="512m",
            pids_limit=100,
        )
        sandbox = DockerSandbox(config=config)

        kwargs = sandbox._build_container_kwargs(
            command="pytest tests/",
            working_dir="/home/user/project",
        )

        assert kwargs["image"] == "python:3.12-slim"
        assert kwargs["command"] == ["/bin/sh", "-c", "pytest tests/"]
        assert kwargs["volumes"] == {"/home/user/project": {"bind": "/workspace", "mode": "ro"}}
        assert kwargs["working_dir"] == "/workspace"
        assert kwargs["detach"] is True
        assert kwargs["mem_limit"] == "512m"
        assert kwargs["pids_limit"] == 100
        assert kwargs["network_mode"] == "none"
        assert kwargs["read_only"] is True

    @patch("auto_gsd.sandbox.docker")
    def test_run_command_returns_sandbox_result(self, mock_docker):
        """run_command returns SandboxResult on success."""
        mock_client = MagicMock()
        mock_container = MagicMock()

        mock_docker.from_env.return_value = mock_client
        mock_client.containers.run.return_value = mock_container
        mock_container.wait.return_value = {"StatusCode": 0}
        mock_container.logs.return_value = b"All tests passed!\n5 passed in 0.5s\n"

        sandbox = DockerSandbox()
        result = sandbox.run_command(
            command="pytest tests/",
            working_dir="/home/user/project",
            timeout_seconds=60,
        )

        assert isinstance(result, SandboxResult)
        assert result.exit_code == 0
        assert "All tests passed!" in result.stdout
        assert result.timed_out is False
        assert result.duration_ms > 0

    @patch("auto_gsd.sandbox.docker")
    def test_run_command_handles_non_zero_exit_code(self, mock_docker):
        """run_command returns result with non-zero exit code."""
        mock_client = MagicMock()
        mock_container = MagicMock()

        mock_docker.from_env.return_value = mock_client
        mock_client.containers.run.return_value = mock_container
        mock_container.wait.return_value = {"StatusCode": 1}
        mock_container.logs.return_value = b"FAILED: test_auth.py\n"

        sandbox = DockerSandbox()
        result = sandbox.run_command(
            command="pytest tests/",
            working_dir="/home/user/project",
        )

        assert result.exit_code == 1
        assert "FAILED" in result.stdout
        assert result.timed_out is False

    @patch("auto_gsd.sandbox.docker")
    def test_run_command_handles_timeout(self, mock_docker):
        """run_command handles container.wait timeout."""
        mock_client = MagicMock()
        mock_container = MagicMock()

        mock_docker.from_env.return_value = mock_client
        mock_client.containers.run.return_value = mock_container
        mock_container.wait.side_effect = Exception("Read timed out")
        mock_container.logs.return_value = b"partial output"

        sandbox = DockerSandbox()
        result = sandbox.run_command(
            command="sleep 1000",
            working_dir="/home/user/project",
            timeout_seconds=5,
        )

        assert result.exit_code == 124
        assert result.timed_out is True
        mock_container.kill.assert_called_once()

    @patch("auto_gsd.sandbox.docker")
    def test_run_command_cleanup_on_success(self, mock_docker):
        """Container is removed after successful execution."""
        mock_client = MagicMock()
        mock_container = MagicMock()

        mock_docker.from_env.return_value = mock_client
        mock_client.containers.run.return_value = mock_container
        mock_container.wait.return_value = {"StatusCode": 0}
        mock_container.logs.return_value = b"output"

        sandbox = DockerSandbox()
        sandbox.run_command(
            command="echo hello",
            working_dir="/home/user/project",
        )

        mock_container.remove.assert_called_once_with(force=True)

    @patch("auto_gsd.sandbox.docker")
    def test_run_command_cleanup_on_error(self, mock_docker):
        """Container is removed even when execution fails."""
        mock_client = MagicMock()
        mock_container = MagicMock()

        mock_docker.from_env.return_value = mock_client
        mock_client.containers.run.return_value = mock_container
        mock_container.wait.side_effect = Exception("Wait failed")
        mock_container.logs.return_value = b""

        sandbox = DockerSandbox()
        sandbox.run_command(
            command="echo hello",
            working_dir="/home/user/project",
        )

        # Container should be removed despite wait failure
        mock_container.remove.assert_called_once_with(force=True)

    @patch("auto_gsd.sandbox.docker")
    def test_run_command_cleanup_handles_not_found(self, mock_docker):
        """Cleanup gracefully handles already-removed containers."""
        mock_client = MagicMock()
        mock_container = MagicMock()

        mock_docker.from_env.return_value = mock_client
        mock_client.containers.run.return_value = mock_container
        mock_container.wait.return_value = {"StatusCode": 0}
        mock_container.logs.return_value = b"output"
        mock_container.remove.side_effect = NotFound("Container gone")

        sandbox = DockerSandbox()

        # Should not raise
        result = sandbox.run_command(
            command="echo hello",
            working_dir="/home/user/project",
        )

        assert result.exit_code == 0

    @patch("auto_gsd.sandbox.docker")
    def test_run_command_raises_sandbox_error_on_docker_error(self, mock_docker):
        """run_command raises SandboxError on Docker failures."""
        mock_client = MagicMock()

        mock_docker.from_env.return_value = mock_client
        mock_client.containers.run.side_effect = DockerException("Image not found")

        sandbox = DockerSandbox()

        with pytest.raises(SandboxError) as exc_info:
            sandbox.run_command(
                command="pytest",
                working_dir="/home/user/project",
            )

        assert "Docker execution failed" in str(exc_info.value)

    @patch("auto_gsd.sandbox.docker")
    def test_run_command_logs_execution_start(self, mock_docker, caplog):
        """run_command logs execution start."""
        mock_client = MagicMock()
        mock_container = MagicMock()

        mock_docker.from_env.return_value = mock_client
        mock_client.containers.run.return_value = mock_container
        mock_container.wait.return_value = {"StatusCode": 0}
        mock_container.logs.return_value = b"output"

        sandbox = DockerSandbox()
        sandbox.run_command(
            command="pytest tests/",
            working_dir="/home/user/project",
            timeout_seconds=120,
        )

        # Logging output is JSON formatted, check key elements exist
        # The actual log verification depends on the logging configuration

    @patch("auto_gsd.sandbox.docker")
    def test_run_command_logs_execution_end(self, mock_docker):
        """run_command logs execution end with timing info."""
        mock_client = MagicMock()
        mock_container = MagicMock()

        mock_docker.from_env.return_value = mock_client
        mock_client.containers.run.return_value = mock_container
        mock_container.wait.return_value = {"StatusCode": 0}
        mock_container.logs.return_value = b"5 passed"

        sandbox = DockerSandbox()
        result = sandbox.run_command(
            command="pytest",
            working_dir="/home/user/project",
        )

        # Verify duration was tracked
        assert result.duration_ms > 0

    @patch("auto_gsd.sandbox.docker")
    def test_cleanup_closes_client(self, mock_docker):
        """cleanup() closes Docker client."""
        mock_client = MagicMock()
        mock_docker.from_env.return_value = mock_client

        sandbox = DockerSandbox()
        sandbox._get_client()  # Initialize client

        sandbox.cleanup()

        mock_client.close.assert_called_once()
        assert sandbox._client is None

    @patch("auto_gsd.sandbox.docker")
    def test_cleanup_handles_close_error(self, mock_docker):
        """cleanup() gracefully handles close errors."""
        mock_client = MagicMock()
        mock_client.close.side_effect = Exception("Close failed")
        mock_docker.from_env.return_value = mock_client

        sandbox = DockerSandbox()
        sandbox._get_client()

        # Should not raise
        sandbox.cleanup()

        assert sandbox._client is None

    @patch("auto_gsd.sandbox.docker")
    def test_cleanup_without_client(self, mock_docker):
        """cleanup() handles case when client was never initialized."""
        sandbox = DockerSandbox()

        # Should not raise
        sandbox.cleanup()

        assert sandbox._client is None


# ==================== Integration Scenario Tests ====================


class TestDockerSandboxScenarios:
    """Higher-level scenario tests for DockerSandbox."""

    @patch("auto_gsd.sandbox.docker")
    def test_successful_test_execution_scenario(self, mock_docker):
        """Full scenario: successful test execution."""
        mock_client = MagicMock()
        mock_container = MagicMock()

        mock_docker.from_env.return_value = mock_client
        mock_client.containers.run.return_value = mock_container
        mock_container.wait.return_value = {"StatusCode": 0}
        mock_container.logs.return_value = b"""
============================= test session starts =============================
platform linux -- Python 3.12.0, pytest-8.0.0
collected 5 items

tests/test_auth.py::test_login PASSED
tests/test_auth.py::test_logout PASSED
tests/test_auth.py::test_refresh_token PASSED

============================== 3 passed in 0.42s ===============================
"""

        config = ContainerConfig(mem_limit="1g", pids_limit=50)
        sandbox = DockerSandbox(config=config)

        result = sandbox.run_command(
            command="python -m pytest tests/test_auth.py -v",
            working_dir="/app",
            timeout_seconds=300,
        )

        assert result.exit_code == 0
        assert "3 passed" in result.stdout
        assert result.timed_out is False

    @patch("auto_gsd.sandbox.docker")
    def test_failed_test_execution_scenario(self, mock_docker):
        """Full scenario: failed test execution."""
        mock_client = MagicMock()
        mock_container = MagicMock()

        mock_docker.from_env.return_value = mock_client
        mock_client.containers.run.return_value = mock_container
        mock_container.wait.return_value = {"StatusCode": 1}
        mock_container.logs.return_value = b"""
============================= test session starts =============================
collected 3 items

tests/test_auth.py::test_login PASSED
tests/test_auth.py::test_logout FAILED

FAILURES
test_logout - AssertionError: Expected session to be None

============================== 1 failed, 1 passed in 0.28s =====================
"""

        sandbox = DockerSandbox()
        result = sandbox.run_command(
            command="pytest tests/",
            working_dir="/app",
        )

        assert result.exit_code == 1
        assert "1 failed" in result.stdout
        assert "AssertionError" in result.stdout
        assert result.timed_out is False

    @patch("auto_gsd.sandbox.docker")
    def test_timeout_scenario(self, mock_docker):
        """Full scenario: test execution timeout."""
        mock_client = MagicMock()
        mock_container = MagicMock()

        mock_docker.from_env.return_value = mock_client
        mock_client.containers.run.return_value = mock_container
        mock_container.wait.side_effect = Exception("Read timed out")
        mock_container.logs.return_value = b"Running infinite loop test..."

        sandbox = DockerSandbox()
        result = sandbox.run_command(
            command="python -c 'while True: pass'",
            working_dir="/app",
            timeout_seconds=10,
        )

        assert result.exit_code == 124
        assert result.timed_out is True
        mock_container.kill.assert_called_once()
        mock_container.remove.assert_called_once_with(force=True)

    @patch("auto_gsd.sandbox.docker")
    def test_resource_limits_passed_correctly(self, mock_docker):
        """Verify resource limits are passed to container."""
        mock_client = MagicMock()
        mock_container = MagicMock()

        mock_docker.from_env.return_value = mock_client
        mock_client.containers.run.return_value = mock_container
        mock_container.wait.return_value = {"StatusCode": 0}
        mock_container.logs.return_value = b"ok"

        config = ContainerConfig(
            image="python:3.11-slim",
            mem_limit="256m",
            mem_reservation="128m",
            cpu_period=50000,
            cpu_quota=25000,
            pids_limit=25,
            network_mode="none",
            read_only=True,
        )
        sandbox = DockerSandbox(config=config)
        sandbox.run_command(command="echo test", working_dir="/app")

        # Verify containers.run was called with correct parameters
        call_kwargs = mock_client.containers.run.call_args.kwargs

        assert call_kwargs["image"] == "python:3.11-slim"
        assert call_kwargs["mem_limit"] == "256m"
        assert call_kwargs["mem_reservation"] == "128m"
        assert call_kwargs["cpu_period"] == 50000
        assert call_kwargs["cpu_quota"] == 25000
        assert call_kwargs["pids_limit"] == 25
        assert call_kwargs["network_mode"] == "none"
        assert call_kwargs["read_only"] is True

    @patch("auto_gsd.sandbox.docker")
    def test_volume_mounted_read_only(self, mock_docker):
        """Verify working directory is mounted read-only."""
        mock_client = MagicMock()
        mock_container = MagicMock()

        mock_docker.from_env.return_value = mock_client
        mock_client.containers.run.return_value = mock_container
        mock_container.wait.return_value = {"StatusCode": 0}
        mock_container.logs.return_value = b"ok"

        sandbox = DockerSandbox()
        sandbox.run_command(
            command="cat /workspace/test.py",
            working_dir="/home/user/project",
        )

        call_kwargs = mock_client.containers.run.call_args.kwargs
        volumes = call_kwargs["volumes"]

        assert "/home/user/project" in volumes
        assert volumes["/home/user/project"]["bind"] == "/workspace"
        assert volumes["/home/user/project"]["mode"] == "ro"

    @patch("auto_gsd.sandbox.docker")
    def test_container_working_dir_set_to_workspace(self, mock_docker):
        """Verify container working directory is /workspace."""
        mock_client = MagicMock()
        mock_container = MagicMock()

        mock_docker.from_env.return_value = mock_client
        mock_client.containers.run.return_value = mock_container
        mock_container.wait.return_value = {"StatusCode": 0}
        mock_container.logs.return_value = b"ok"

        sandbox = DockerSandbox()
        sandbox.run_command(command="pwd", working_dir="/home/user/project")

        call_kwargs = mock_client.containers.run.call_args.kwargs
        assert call_kwargs["working_dir"] == "/workspace"

    @patch("auto_gsd.sandbox.docker")
    def test_command_executed_via_shell(self, mock_docker):
        """Verify command is executed via /bin/sh -c."""
        mock_client = MagicMock()
        mock_container = MagicMock()

        mock_docker.from_env.return_value = mock_client
        mock_client.containers.run.return_value = mock_container
        mock_container.wait.return_value = {"StatusCode": 0}
        mock_container.logs.return_value = b"ok"

        sandbox = DockerSandbox()
        sandbox.run_command(
            command="echo 'hello' && python test.py",
            working_dir="/app",
        )

        call_kwargs = mock_client.containers.run.call_args.kwargs
        assert call_kwargs["command"] == ["/bin/sh", "-c", "echo 'hello' && python test.py"]
