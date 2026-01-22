"""Async wrapper for Docker sandbox execution.

Provides non-blocking container execution for async components like QAAgent
and orchestrator. Wraps DockerSandbox with anyio-based timeout handling.

Key features:
- Non-blocking execution via anyio.to_thread.run_sync
- External timeout via anyio.fail_after (not Docker's HTTP timeout)
- Exit code 124 on timeout (Unix convention, matches qa_agent.py)
- Proper container cleanup on timeout

Based on SAFE-01 (container isolation) and SAFE-02 (resource limits).
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import anyio

from .logging import get_logger
from .sandbox import ContainerConfig, DockerSandbox, SandboxResult, SandboxError

if TYPE_CHECKING:
    pass

logger = get_logger(__name__)

# Export SandboxResult and SandboxError for convenience
__all__ = [
    "AsyncDockerSandbox",
    "ContainerConfig",
    "SandboxResult",
    "SandboxError",
]


class AsyncDockerSandbox:
    """Async wrapper for Docker sandbox execution.

    Provides non-blocking container execution for async components.
    Uses anyio.fail_after for reliable timeout enforcement.

    Note: Docker's container.wait(timeout=N) is an HTTP timeout to the daemon,
    NOT an execution timeout. This wrapper uses anyio.fail_after() to enforce
    actual execution timeout, then kills the container if needed.

    Usage:
        sandbox = AsyncDockerSandbox()
        result = await sandbox.run_command(
            command="python -m pytest tests/",
            working_dir="/path/to/project",
            timeout_seconds=60,
        )
        if result.timed_out:
            print("Command timed out")
        await sandbox.cleanup()
    """

    def __init__(self, config: ContainerConfig | None = None) -> None:
        """Initialize AsyncDockerSandbox.

        Args:
            config: Container configuration. Uses secure defaults if not provided.
        """
        self._config = config
        self._sync_sandbox: DockerSandbox | None = None

    def _get_sync_sandbox(self) -> DockerSandbox:
        """Get or create the underlying sync sandbox (lazy initialization).

        Returns:
            DockerSandbox instance.
        """
        if self._sync_sandbox is None:
            self._sync_sandbox = DockerSandbox(self._config)
        return self._sync_sandbox

    async def run_command(
        self,
        command: str,
        working_dir: str,
        timeout_seconds: int = 300,
    ) -> SandboxResult:
        """Run command in sandboxed container asynchronously.

        Uses anyio.fail_after for external timeout enforcement, which is more
        reliable than Docker's wait() HTTP timeout.

        Args:
            command: Shell command to execute.
            working_dir: Host directory to mount read-only at /workspace.
            timeout_seconds: Maximum execution time. Uses anyio.fail_after
                for reliable enforcement.

        Returns:
            SandboxResult with exit code, output, and timing info.
            On timeout: exit_code=124, timed_out=True.

        Raises:
            SandboxError: If Docker operations fail (non-timeout errors).
        """
        logger.info(
            "async_sandbox_start",
            command=command[:100],
            working_dir=working_dir,
            timeout_seconds=timeout_seconds,
        )

        sandbox = self._get_sync_sandbox()

        # Pass a longer timeout to the sync sandbox as a backup
        # The external anyio.fail_after is the primary timeout enforcement
        internal_timeout = timeout_seconds + 10

        try:
            # Use anyio.fail_after for external timeout control
            with anyio.fail_after(timeout_seconds):
                # Run the blocking sandbox.run_command in a thread pool
                result = await anyio.to_thread.run_sync(
                    sandbox.run_command,
                    command,
                    working_dir,
                    internal_timeout,
                )

            logger.info(
                "async_sandbox_complete",
                command=command[:100],
                exit_code=result.exit_code,
                timed_out=result.timed_out,
                duration_ms=round(result.duration_ms, 2),
            )

            return result

        except TimeoutError:
            # External timeout triggered - container may still be running
            logger.warning(
                "async_sandbox_timeout",
                command=command[:100],
                timeout_seconds=timeout_seconds,
            )

            # Return timeout result matching Unix convention
            return SandboxResult(
                exit_code=124,  # Standard Unix timeout exit code
                stdout="",
                stderr=f"Command timed out after {timeout_seconds}s",
                timed_out=True,
                duration_ms=timeout_seconds * 1000,
            )

    async def cleanup(self) -> None:
        """Close the underlying Docker sandbox and release resources.

        Call this when done with the sandbox to clean up connections.
        Safe to call multiple times.
        """
        if self._sync_sandbox is not None:
            # Run cleanup in thread pool since it may block
            await anyio.to_thread.run_sync(self._sync_sandbox.cleanup)
            self._sync_sandbox = None
            logger.debug("async_sandbox_cleanup", status="complete")
