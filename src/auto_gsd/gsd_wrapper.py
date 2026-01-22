"""GSD subprocess wrapper with lifecycle management.

Provides an async context manager for spawning and managing the JS GSD subprocess.
Uses anyio for async subprocess operations with proper timeout and cleanup handling.

This wrapper handles:
- Subprocess spawning with stdin/stdout/stderr pipes
- Graceful shutdown (SIGTERM -> wait -> SIGKILL)
- Process state tracking
- Buffer management for NDJSON communication

The send/receive methods are implemented in Plan 02 (transport layer).
This module focuses on process lifecycle management only.

Pattern based on Claude Code SDK SubprocessCLITransport.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import anyio
from anyio.abc import Process

from .exceptions import PermanentError
from .exceptions import TimeoutError as GSDTimeoutError
from .logging import get_logger

logger = get_logger(__name__)

# Default timeouts
_CONNECT_TIMEOUT = 10.0  # 10 seconds to start process
_DISCONNECT_TIMEOUT = 5.0  # 5 seconds for graceful shutdown


class GSDWrapper:
    """Async context manager for GSD subprocess lifecycle.

    Manages spawning, monitoring, and cleanup of the JS GSD subprocess.
    Uses stdin/stdout pipes for NDJSON communication (implemented in Plan 02).

    Usage:
        async with GSDWrapper(["node", "gsd.js"], cwd=Path("/project")) as gsd:
            # Process is running
            print(f"GSD PID: {gsd.pid}")

        # Process is automatically cleaned up

    Attributes:
        command: Command to spawn the subprocess.
        cwd: Working directory for the subprocess.
    """

    def __init__(
        self,
        command: list[str],
        cwd: Path | None = None,
        connect_timeout: float = _CONNECT_TIMEOUT,
        disconnect_timeout: float = _DISCONNECT_TIMEOUT,
    ) -> None:
        """Initialize GSD wrapper.

        Args:
            command: Command to spawn the subprocess (e.g., ["node", "gsd.js"]).
            cwd: Working directory for the subprocess.
            connect_timeout: Timeout for process startup (seconds).
            disconnect_timeout: Timeout for graceful shutdown (seconds).
        """
        self._command = command
        self._cwd = cwd
        self._connect_timeout = connect_timeout
        self._disconnect_timeout = disconnect_timeout

        # Process state
        self._process: Process | None = None
        self._started: bool = False
        self._buffer: bytearray = bytearray()

    @property
    def command(self) -> list[str]:
        """Get the subprocess command."""
        return self._command

    @property
    def cwd(self) -> Path | None:
        """Get the working directory."""
        return self._cwd

    @property
    def is_running(self) -> bool:
        """Check if the subprocess is running.

        Returns:
            True if process is running, False otherwise.
        """
        if self._process is None:
            return False
        return self._process.returncode is None

    @property
    def pid(self) -> int | None:
        """Get the process ID.

        Returns:
            Process ID if running, None otherwise.
        """
        if self._process is None:
            return None
        return self._process.pid

    @property
    def returncode(self) -> int | None:
        """Get the process return code.

        Returns:
            Return code if process has exited, None if still running or not started.
        """
        if self._process is None:
            return None
        return self._process.returncode

    @property
    def stdin(self) -> Any:
        """Get the stdin stream.

        Returns:
            Stdin stream if process is running, None otherwise.
        """
        if self._process is None:
            return None
        return self._process.stdin

    @property
    def stdout(self) -> Any:
        """Get the stdout stream.

        Returns:
            Stdout stream if process is running, None otherwise.
        """
        if self._process is None:
            return None
        return self._process.stdout

    @property
    def stderr(self) -> Any:
        """Get the stderr stream.

        Returns:
            Stderr stream if process is running, None otherwise.
        """
        if self._process is None:
            return None
        return self._process.stderr

    async def start(self) -> None:
        """Start the GSD subprocess.

        Spawns the subprocess with stdin/stdout/stderr pipes.
        Waits for process to be ready (up to connect_timeout).

        Raises:
            PermanentError: If command not found or failed to start.
            GSDTimeoutError: If process failed to start within timeout.
            RuntimeError: If already started.
        """
        if self._started:
            raise RuntimeError("GSD subprocess already started")

        cmd_str = " ".join(self._command)
        cwd_str = str(self._cwd) if self._cwd else None

        logger.info(
            "Starting GSD subprocess",
            command=cmd_str,
            cwd=cwd_str,
        )

        try:
            with anyio.fail_after(self._connect_timeout):
                self._process = await anyio.open_process(
                    self._command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    cwd=self._cwd,
                )
        except FileNotFoundError as e:
            raise PermanentError(
                f"Command not found: {self._command[0]}",
                details={"command": cmd_str, "cwd": cwd_str},
            ) from e
        except PermissionError as e:
            raise PermanentError(
                f"Permission denied for command: {self._command[0]}",
                details={"command": cmd_str, "cwd": cwd_str},
            ) from e
        except TimeoutError as e:
            raise GSDTimeoutError(
                f"GSD failed to start within {self._connect_timeout}s",
                details={"command": cmd_str, "cwd": cwd_str},
            ) from e

        self._started = True
        self._buffer = bytearray()

        logger.info(
            "GSD subprocess started",
            pid=self._process.pid,
            command=cmd_str,
        )

    async def stop(self) -> None:
        """Stop the GSD subprocess gracefully.

        Sends SIGTERM, waits for graceful shutdown, then SIGKILL if needed.
        Cleans up process resources.

        This method is idempotent - safe to call multiple times.
        """
        if self._process is None:
            return

        pid = self._process.pid

        # Process already exited
        if self._process.returncode is not None:
            logger.debug(
                "GSD subprocess already exited",
                pid=pid,
                returncode=self._process.returncode,
            )
            self._cleanup()
            return

        logger.info("Stopping GSD subprocess", pid=pid)

        # Try graceful termination
        try:
            self._process.terminate()
            logger.debug("Sent SIGTERM to GSD subprocess", pid=pid)

            with anyio.fail_after(self._disconnect_timeout):
                await self._process.wait()

            logger.info(
                "GSD subprocess terminated gracefully",
                pid=pid,
                returncode=self._process.returncode,
            )
        except TimeoutError:
            # Graceful shutdown failed, force kill
            logger.warning(
                "GSD subprocess did not terminate gracefully, killing",
                pid=pid,
                timeout=self._disconnect_timeout,
            )
            self._process.kill()
            await self._process.wait()
            logger.info(
                "GSD subprocess killed",
                pid=pid,
                returncode=self._process.returncode,
            )
        except ProcessLookupError:
            # Process already dead
            logger.debug("GSD subprocess already dead", pid=pid)

        self._cleanup()

    def _cleanup(self) -> None:
        """Clean up process resources."""
        self._process = None
        self._started = False
        self._buffer = bytearray()

    async def __aenter__(self) -> GSDWrapper:
        """Enter async context manager.

        Starts the subprocess and returns self.

        Returns:
            This GSDWrapper instance.

        Raises:
            PermanentError: If command not found or failed to start.
            GSDTimeoutError: If process failed to start within timeout.
        """
        await self.start()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: Any,
    ) -> None:
        """Exit async context manager.

        Stops the subprocess gracefully.

        Args:
            exc_type: Exception type if an exception was raised.
            exc_val: Exception value if an exception was raised.
            exc_tb: Exception traceback if an exception was raised.
        """
        await self.stop()

    def __repr__(self) -> str:
        """Return string representation."""
        status = "running" if self.is_running else "stopped"
        return f"GSDWrapper(command={self._command!r}, pid={self.pid}, status={status})"
