"""Async wrapper for Docker sandbox.

Provides non-blocking container execution using anyio for async orchestration.
Uses anyio.fail_after for reliable timeout enforcement (not Docker's HTTP timeout).

This implements the async interface needed by QAAgent and other orchestration components.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import anyio

from .logging import get_logger
from .sandbox import ContainerConfig, DockerSandbox, SandboxResult, SandboxError

if TYPE_CHECKING:
    pass

logger = get_logger(__name__)

# Re-export for convenience
__all__ = ["AsyncDockerSandbox", "ContainerConfig", "SandboxResult", "SandboxError"]


class AsyncDockerSandbox:
    """Async wrapper for Docker sandbox execution.

    Provides non-blocking container execution with proper timeout handling
    using anyio.fail_after (not Docker's HTTP wait timeout).

    Usage:
        sandbox = AsyncDockerSandbox()
        result = await sandbox.run_command(
            command="python -m pytest tests/",
            working_dir="/path/to/project",
            timeout_seconds=60,
        )
        print(f"Exit code: {result.exit_code}")
        await sandbox.cleanup()

    Note:
        Timeout is enforced via anyio.fail_after, which provides reliable
        cancellation. The underlying Docker sandbox also has a backup timeout
        set slightly higher to handle edge cases.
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

        Args:
            command: Shell command to execute.
            working_dir: Host directory to mount read-only at /workspace.
            timeout_seconds: Maximum execution time in seconds.

        Returns:
            SandboxResult with exit code, output, and timing info.

        Raises:
            SandboxError: If Docker operations fail (not timeout).
        """
        logger.info(
            "async_sandbox_start",
            command=command[:100],
            working_dir=working_dir,
            timeout_seconds=timeout_seconds,
        )

        sync_sandbox = self._get_sync_sandbox()

        # Use internal timeout slightly longer as backup
        # The primary timeout is enforced by anyio.fail_after
        internal_timeout = timeout_seconds + 10

        try:
            with anyio.fail_after(timeout_seconds):
                # Run sync sandbox in thread pool
                result = await anyio.to_thread.run_sync(
                    lambda: sync_sandbox.run_command(
                        command=command,
                        working_dir=working_dir,
                        timeout_seconds=internal_timeout,
                    )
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
            logger.warning(
                "async_sandbox_timeout",
                command=command[:100],
                timeout_seconds=timeout_seconds,
            )

            return SandboxResult(
                exit_code=124,  # Standard Unix timeout exit code
                stdout="",
                stderr=f"Timed out after {timeout_seconds}s",
                timed_out=True,
                duration_ms=timeout_seconds * 1000,
            )

    async def cleanup(self) -> None:
        """Clean up the underlying Docker sandbox.

        Call this when done with the sandbox to release resources.
        """
        if self._sync_sandbox is not None:
            # Run cleanup in thread pool since it may block
            await anyio.to_thread.run_sync(self._sync_sandbox.cleanup)
            self._sync_sandbox = None
            logger.debug("async_sandbox_cleanup", status="complete")

    async def __aenter__(self) -> "AsyncDockerSandbox":
        """Async context manager entry."""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Async context manager exit - ensures cleanup."""
        await self.cleanup()
