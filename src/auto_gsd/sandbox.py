"""Docker sandbox for isolated test execution.

Provides container-based isolation for running test commands with:
- Resource limits (memory, CPU, PIDs)
- No network access
- Read-only root filesystem
- Automatic cleanup

This implements SAFE-01 (container isolation) and SAFE-02 (resource limits).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import docker
from docker.errors import DockerException, NotFound, APIError

from .logging import get_logger

if TYPE_CHECKING:
    from docker import DockerClient
    from docker.models.containers import Container

logger = get_logger(__name__)


@dataclass
class ContainerConfig:
    """Configuration for sandboxed container execution.

    Provides secure defaults for isolated test execution:
    - 512MB memory limit (prevents OOM attacks)
    - 50% CPU limit (prevents CPU monopolization)
    - 100 PID limit (prevents fork bombs)
    - No network access (prevents data exfiltration)
    - Read-only root filesystem (prevents persistence)

    Attributes:
        image: Docker image to use (default: python:3.12-slim)
        mem_limit: Hard memory limit (default: 512m)
        mem_reservation: Soft memory limit (default: 256m)
        cpu_period: CPU period in microseconds (default: 100000)
        cpu_quota: CPU quota in microseconds (default: 50000 = 50%)
        pids_limit: Maximum number of processes (default: 100)
        network_mode: Network mode (default: none)
        read_only: Read-only root filesystem (default: True)
        auto_remove: Automatically remove container on exit (default: True)
    """

    image: str = "python:3.12-slim"
    mem_limit: str = "512m"
    mem_reservation: str = "256m"
    cpu_period: int = 100000
    cpu_quota: int = 50000
    pids_limit: int = 100
    network_mode: str = "none"
    read_only: bool = True
    auto_remove: bool = True

    def to_docker_kwargs(self) -> dict[str, Any]:
        """Convert to docker-py container run parameters.

        Returns:
            Dictionary of parameters for containers.run().
        """
        return {
            "mem_limit": self.mem_limit,
            "mem_reservation": self.mem_reservation,
            "cpu_period": self.cpu_period,
            "cpu_quota": self.cpu_quota,
            "pids_limit": self.pids_limit,
            "network_mode": self.network_mode,
            "read_only": self.read_only,
            "auto_remove": self.auto_remove,
        }


@dataclass
class SandboxResult:
    """Result from sandboxed command execution.

    Attributes:
        exit_code: Process exit code (0 = success, non-zero = failure)
        stdout: Standard output from the command
        stderr: Standard error from the command (usually empty with docker)
        timed_out: Whether the command timed out
        duration_ms: Execution duration in milliseconds
    """

    exit_code: int
    stdout: str
    stderr: str = ""
    timed_out: bool = False
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for JSON serialization.

        Returns:
            Dictionary representation of the result.
        """
        return {
            "exit_code": self.exit_code,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "timed_out": self.timed_out,
            "duration_ms": self.duration_ms,
        }


class SandboxError(Exception):
    """Error during sandbox operations.

    Raised when Docker operations fail (e.g., daemon not running,
    image pull failed, etc.).
    """

    pass


class DockerSandbox:
    """Docker-based sandbox for isolated test execution.

    Executes commands inside isolated Docker containers with resource
    limits, no network access, and read-only filesystem.

    Usage:
        sandbox = DockerSandbox()
        result = sandbox.run_command(
            command="python -m pytest tests/",
            working_dir="/path/to/project",
            timeout_seconds=60,
        )
        print(f"Exit code: {result.exit_code}")
        print(f"Output: {result.stdout}")

    Note:
        The timeout_seconds parameter is advisory. The actual timeout
        is enforced at the container.wait() level (HTTP timeout to daemon).
        For reliable timeout enforcement, use the async wrapper with
        anyio.fail_after().
    """

    def __init__(self, config: ContainerConfig | None = None) -> None:
        """Initialize DockerSandbox.

        Args:
            config: Container configuration. Uses secure defaults if not provided.
        """
        self._config = config or ContainerConfig()
        self._client: DockerClient | None = None

    def _get_client(self) -> DockerClient:
        """Get or create Docker client (lazy initialization).

        Returns:
            Docker client instance.

        Raises:
            SandboxError: If Docker daemon is not available.
        """
        if self._client is None:
            try:
                self._client = docker.from_env()
                # Test connection
                self._client.ping()
            except DockerException as e:
                raise SandboxError(f"Failed to connect to Docker daemon: {e}") from e
        return self._client

    def _build_container_kwargs(
        self,
        command: str,
        working_dir: str,
    ) -> dict[str, Any]:
        """Build container run arguments.

        Args:
            command: Command to execute inside container.
            working_dir: Host directory to mount as /workspace.

        Returns:
            Dictionary of arguments for containers.run().
        """
        return {
            "image": self._config.image,
            "command": ["/bin/sh", "-c", command],
            "volumes": {working_dir: {"bind": "/workspace", "mode": "ro"}},
            "working_dir": "/workspace",
            "detach": True,
            **self._config.to_docker_kwargs(),
        }

    def run_command(
        self,
        command: str,
        working_dir: str,
        timeout_seconds: int = 300,
    ) -> SandboxResult:
        """Run command in sandboxed container.

        Args:
            command: Shell command to execute.
            working_dir: Host directory to mount read-only at /workspace.
            timeout_seconds: Maximum execution time (enforced via container.wait).

        Returns:
            SandboxResult with exit code, output, and timing info.

        Raises:
            SandboxError: If Docker operations fail.
        """
        client = self._get_client()

        logger.info(
            "sandbox_execution_start",
            command=command[:100],
            working_dir=working_dir,
            timeout_seconds=timeout_seconds,
            image=self._config.image,
        )

        start_time = time.perf_counter()
        container: Container | None = None
        timed_out = False

        try:
            # Create and start container
            kwargs = self._build_container_kwargs(command, working_dir)

            # For manual cleanup on error, we need auto_remove=False
            # We'll manually remove after getting logs
            kwargs["auto_remove"] = False

            container = client.containers.run(**kwargs)

            # Wait for completion with timeout
            try:
                result = container.wait(timeout=timeout_seconds)
                exit_code = result.get("StatusCode", -1)
            except Exception as wait_error:
                # Timeout or other wait error
                logger.warning(
                    "sandbox_execution_timeout",
                    command=command[:100],
                    timeout_seconds=timeout_seconds,
                    error=str(wait_error),
                )
                timed_out = True
                exit_code = 124  # Standard timeout exit code

                # Kill the container
                try:
                    container.kill()
                except (NotFound, APIError):
                    pass  # Already stopped or removed

            # Get logs (stdout and stderr combined by default)
            try:
                logs = container.logs(stdout=True, stderr=True).decode("utf-8")
            except (NotFound, APIError):
                logs = ""

            duration_ms = (time.perf_counter() - start_time) * 1000

            logger.info(
                "sandbox_execution_end",
                command=command[:100],
                exit_code=exit_code,
                timed_out=timed_out,
                duration_ms=round(duration_ms, 2),
                output_length=len(logs),
            )

            return SandboxResult(
                exit_code=exit_code,
                stdout=logs,
                stderr="",  # Docker combines stdout/stderr
                timed_out=timed_out,
                duration_ms=duration_ms,
            )

        except DockerException as e:
            duration_ms = (time.perf_counter() - start_time) * 1000
            logger.error(
                "sandbox_execution_error",
                command=command[:100],
                error=str(e),
                duration_ms=round(duration_ms, 2),
            )
            raise SandboxError(f"Docker execution failed: {e}") from e

        finally:
            # Clean up container
            if container is not None:
                try:
                    container.remove(force=True)
                except (NotFound, APIError):
                    pass  # Already removed or doesn't exist

    def cleanup(self) -> None:
        """Close the Docker client and release resources.

        Call this when done with the sandbox to clean up connections.
        """
        if self._client is not None:
            try:
                self._client.close()
            except Exception:
                pass  # Ignore cleanup errors
            self._client = None
            logger.debug("sandbox_cleanup", status="complete")
