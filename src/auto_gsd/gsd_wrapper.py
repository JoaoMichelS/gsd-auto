"""GSD subprocess wrapper with lifecycle management and NDJSON communication.

Provides an async context manager for spawning and managing the JS GSD subprocess.
Uses anyio for async subprocess operations with proper timeout and cleanup handling.

This wrapper handles:
- Subprocess spawning with stdin/stdout/stderr pipes
- Graceful shutdown (SIGTERM -> wait -> SIGKILL)
- Process state tracking
- Buffer management for NDJSON communication
- NDJSON message send/receive with protocol types

Pattern based on Claude Code SDK SubprocessCLITransport.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import anyio
from anyio.abc import Process

from .error_classifier import classify_error
from .exceptions import PermanentError, TransientError
from .exceptions import TimeoutError as GSDTimeoutError
from .logging import get_logger
from .protocol import Message, ProtocolError, TaskRequest, TaskResponse

logger = get_logger(__name__)

# Default timeouts
_CONNECT_TIMEOUT = 10.0  # 10 seconds to start process
_DISCONNECT_TIMEOUT = 5.0  # 5 seconds for graceful shutdown
_DEFAULT_REQUEST_TIMEOUT = 30.0  # 30 seconds for request/response

# Buffer limits
_MAX_BUFFER_SIZE = 1024 * 1024  # 1MB buffer limit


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

    def _parse_message(self, json_str: str) -> Message:
        """Parse a JSON string into the appropriate Message subclass.

        Detects the message type and uses the correct class for parsing.

        Args:
            json_str: JSON string to parse.

        Returns:
            Parsed Message instance (Message, TaskRequest, or TaskResponse).

        Raises:
            ProtocolError: If JSON is invalid or message structure is wrong.
        """
        import json as json_module

        try:
            data = json_module.loads(json_str)
        except json_module.JSONDecodeError as e:
            raise ProtocolError(
                f"Invalid JSON: {e}",
                details={"json": json_str[:200], "error": str(e)},
            ) from e

        # Detect message type and use appropriate class
        msg_type = data.get("type", "")

        if msg_type == "response":
            return TaskResponse.from_dict(data)
        elif msg_type == "request":
            return TaskRequest.from_dict(data)
        else:
            # For heartbeat, error, or other base message types
            return Message.from_dict(data)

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

    # ==================== NDJSON Communication Methods ====================

    async def send(self, message: Message) -> None:
        """Send a message to the subprocess via NDJSON.

        Serializes the message to JSON, appends a newline for NDJSON framing,
        and writes to the subprocess stdin.

        Args:
            message: Message to send.

        Raises:
            RuntimeError: If process is not running.
            PermanentError: If write fails.
        """
        if self._process is None:
            raise RuntimeError("Cannot send: process not started")

        # If process has already exited, handle the error
        if not self.is_running:
            await self._handle_process_exit()

        if self._process.stdin is None:
            raise RuntimeError("Cannot send: stdin is not available")

        try:
            # Serialize message to NDJSON (JSON + newline)
            json_line = message.to_json() + "\n"
            data = json_line.encode("utf-8")

            logger.debug(
                "Sending message to GSD",
                message_type=message.type.value,
                message_id=message.id,
                bytes=len(data),
            )

            # Write to stdin and flush
            await self._process.stdin.send(data)

        except Exception as e:
            logger.error(
                "Failed to send message",
                error=str(e),
                message_id=message.id,
            )
            raise PermanentError(
                f"Failed to send message: {e}",
                details={"message_id": message.id},
            ) from e

    async def receive(self) -> Message:
        """Receive a message from the subprocess via NDJSON.

        Reads from stdout, buffers until a complete line is found,
        then parses the JSON message.

        Returns:
            Parsed Message instance.

        Raises:
            RuntimeError: If process is not running.
            ProtocolError: If message is malformed or buffer overflows.
            TransientError: If process exits during read.
        """
        if self._process is None:
            raise RuntimeError("Cannot receive: process not started")

        # If process has already exited, handle the error
        if not self.is_running:
            await self._handle_process_exit()

        if self._process.stdout is None:
            raise RuntimeError("Cannot receive: stdout is not available")

        # Accumulate-and-try pattern: keep reading until newline found
        while True:
            # Check for complete line in buffer
            newline_pos = self._buffer.find(b"\n")
            if newline_pos != -1:
                # Extract complete line (excluding newline)
                line_bytes = bytes(self._buffer[:newline_pos])
                # Remove line + newline from buffer
                del self._buffer[: newline_pos + 1]

                try:
                    line = line_bytes.decode("utf-8")
                    logger.debug(
                        "Received message from GSD",
                        bytes=len(line_bytes),
                    )
                    return self._parse_message(line)
                except UnicodeDecodeError as e:
                    raise ProtocolError(
                        f"Invalid UTF-8 in message: {e}",
                        details={"bytes": len(line_bytes)},
                    ) from e

            # Check buffer limit before reading more
            if len(self._buffer) >= _MAX_BUFFER_SIZE:
                raise ProtocolError(
                    f"Buffer overflow: exceeded {_MAX_BUFFER_SIZE} bytes without newline",
                    details={"buffer_size": len(self._buffer)},
                )

            # Read more data from stdout
            try:
                chunk = await self._process.stdout.receive(4096)
                if not chunk:
                    # EOF - process closed stdout
                    await self._handle_process_exit()
            except (anyio.ClosedResourceError, anyio.EndOfStream):
                await self._handle_process_exit()
            else:
                self._buffer.extend(chunk)

    async def _handle_process_exit(self) -> None:
        """Handle unexpected process exit during communication.

        Reads stderr and classifies the error.

        Raises:
            TransientError or PermanentError based on stderr classification.
        """
        # Read stderr for error message
        stderr_output = ""
        if self._process is not None and self._process.stderr is not None:
            try:
                stderr_bytes = await self._process.stderr.receive(4096)
                stderr_output = stderr_bytes.decode("utf-8", errors="replace")
            except (anyio.ClosedResourceError, Exception):
                pass

        # Get exit code
        exit_code = self.returncode
        cmd_str = " ".join(self._command)

        logger.error(
            "GSD process exited unexpectedly",
            exit_code=exit_code,
            stderr=stderr_output[:200] if stderr_output else None,
        )

        # Classify error based on stderr
        if stderr_output:
            error = classify_error(stderr_output, exit_code=exit_code, command=cmd_str)
            raise error

        # Default to transient error if no stderr
        raise TransientError(
            f"GSD process exited unexpectedly with code {exit_code}",
            details={"exit_code": exit_code, "command": cmd_str},
        )

    async def send_request(
        self,
        request: TaskRequest,
        timeout: float = _DEFAULT_REQUEST_TIMEOUT,
    ) -> TaskResponse:
        """Send a request and wait for response with timeout.

        Sends the request, waits for response with configurable timeout,
        and returns the parsed TaskResponse.

        Args:
            request: TaskRequest to send.
            timeout: Maximum time to wait for response (seconds).

        Returns:
            TaskResponse from the subprocess.

        Raises:
            GSDTimeoutError: If response not received within timeout.
            ProtocolError: If response is malformed.
            TransientError: If process exits or other transient issue.
            PermanentError: If permanent error detected.
        """
        logger.info(
            "Sending request to GSD",
            task_type=request.task_type,
            request_id=request.id,
            timeout=timeout,
        )

        try:
            with anyio.fail_after(timeout):
                # Send the request
                await self.send(request)

                # Wait for response
                response = await self.receive()

                # Validate response type
                if not isinstance(response, Message):
                    raise ProtocolError(
                        f"Expected Message, got {type(response).__name__}",
                        details={"response": str(response)[:200]},
                    )

                # Convert to TaskResponse if needed
                if isinstance(response, TaskResponse):
                    result = response
                else:
                    # Try to create TaskResponse from the message data
                    result = TaskResponse.from_dict(response.to_dict())

                logger.info(
                    "Received response from GSD",
                    request_id=request.id,
                    response_id=result.id,
                    success=result.success,
                )

                return result

        except TimeoutError:
            logger.error(
                "Request timed out",
                request_id=request.id,
                timeout=timeout,
            )
            raise GSDTimeoutError(
                f"Request timed out after {timeout}s",
                details={"request_id": request.id, "timeout": timeout},
            )
