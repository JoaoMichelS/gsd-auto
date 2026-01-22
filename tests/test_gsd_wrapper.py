"""Tests for auto_gsd.gsd_wrapper module.

Integration tests using mock Python processes to test NDJSON communication.
"""
import json
import sys
import pytest
import anyio

from auto_gsd.gsd_wrapper import GSDWrapper, _MAX_BUFFER_SIZE
from auto_gsd.protocol import (
    MessageType,
    Message,
    TaskRequest,
    TaskResponse,
    ProtocolError,
)
from auto_gsd.exceptions import PermanentError, TransientError, TimeoutError


# ==================== Test Helpers ====================


def echo_script() -> list[str]:
    """Script that echoes JSON from stdin to stdout."""
    # Read line from stdin, echo to stdout
    script = """
import sys
import json

for line in sys.stdin:
    line = line.strip()
    if line:
        try:
            data = json.loads(line)
            # Echo back with response type
            response = {
                "type": "response",
                "id": data.get("id", "unknown"),
                "timestamp": "2024-01-01T00:00:00Z",
                "success": True,
                "result": {"echo": data},
            }
            print(json.dumps(response), flush=True)
        except json.JSONDecodeError:
            error = {
                "type": "response",
                "id": "error",
                "timestamp": "2024-01-01T00:00:00Z",
                "success": False,
                "error": "Invalid JSON",
            }
            print(json.dumps(error), flush=True)
"""
    return [sys.executable, "-c", script]


def delayed_echo_script(delay: float) -> list[str]:
    """Script that echoes JSON after a delay."""
    script = f"""
import sys
import json
import time

for line in sys.stdin:
    line = line.strip()
    if line:
        time.sleep({delay})
        data = json.loads(line)
        response = {{
            "type": "response",
            "id": data.get("id", "unknown"),
            "timestamp": "2024-01-01T00:00:00Z",
            "success": True,
            "result": {{"delayed": True}},
        }}
        print(json.dumps(response), flush=True)
"""
    return [sys.executable, "-c", script]


def exit_script(exit_code: int, stderr_message: str = "") -> list[str]:
    """Script that exits with code and optional stderr."""
    script = f"""
import sys
sys.stderr.write("{stderr_message}")
sys.stderr.flush()
sys.exit({exit_code})
"""
    return [sys.executable, "-c", script]


def partial_response_script() -> list[str]:
    """Script that sends partial JSON lines requiring buffering."""
    # Sends response in multiple chunks
    script = """
import sys
import time

# Wait for input
line = sys.stdin.readline()
# Send response in chunks with small delays
response = '{"type": "response", "id": "123", "timestamp": "2024-01-01T00:00:00Z", "success": true, "result": {}}'
for i, char in enumerate(response):
    sys.stdout.write(char)
    sys.stdout.flush()
    time.sleep(0.001)  # Small delay between chars
sys.stdout.write("\\n")
sys.stdout.flush()
"""
    return [sys.executable, "-c", script]


def rate_limit_error_script() -> list[str]:
    """Script that exits with rate limit error on stderr."""
    return exit_script(1, "Error: rate limit exceeded")


def auth_error_script() -> list[str]:
    """Script that exits with authentication error on stderr."""
    return exit_script(1, "Error: invalid api key")


def large_response_script(size_kb: int) -> list[str]:
    """Script that responds with a large payload."""
    script = f"""
import sys
import json

line = sys.stdin.readline()
response = {{
    "type": "response",
    "id": "large",
    "timestamp": "2024-01-01T00:00:00Z",
    "success": True,
    "result": {{"data": "x" * {size_kb * 1024}}},
}}
print(json.dumps(response), flush=True)
"""
    return [sys.executable, "-c", script]


# ==================== Context Manager Tests ====================


class TestGSDWrapperContextManager:
    """Test GSDWrapper async context manager."""

    @pytest.mark.anyio
    async def test_context_manager_starts_process(self):
        """Context manager starts the process."""
        cmd = echo_script()
        async with GSDWrapper(cmd) as gsd:
            assert gsd.is_running
            assert gsd.pid is not None
            assert gsd.pid > 0

    @pytest.mark.anyio
    async def test_context_manager_stops_process_on_exit(self):
        """Context manager stops process when exiting."""
        cmd = echo_script()
        async with GSDWrapper(cmd) as gsd:
            pid = gsd.pid
            assert gsd.is_running

        # After context exit, process should be stopped
        assert not gsd.is_running

    @pytest.mark.anyio
    async def test_context_manager_stops_on_exception(self):
        """Context manager stops process even on exception."""
        cmd = echo_script()
        gsd = GSDWrapper(cmd)

        with pytest.raises(ValueError):
            async with gsd:
                assert gsd.is_running
                raise ValueError("Test error")

        # Process should still be cleaned up
        assert not gsd.is_running

    @pytest.mark.anyio
    async def test_cannot_start_twice(self):
        """Cannot start a process that's already running."""
        cmd = echo_script()
        async with GSDWrapper(cmd) as gsd:
            with pytest.raises(RuntimeError, match="already started"):
                await gsd.start()

    @pytest.mark.anyio
    async def test_command_not_found_raises_permanent_error(self):
        """Command not found raises PermanentError."""
        cmd = ["nonexistent_command_xyz_123"]
        gsd = GSDWrapper(cmd)

        with pytest.raises(PermanentError, match="Command not found"):
            await gsd.start()


# ==================== Send/Receive Tests ====================


class TestGSDWrapperSend:
    """Test GSDWrapper.send method."""

    @pytest.mark.anyio
    async def test_send_writes_json_plus_newline(self):
        """Send writes JSON followed by newline to stdin."""
        cmd = echo_script()
        async with GSDWrapper(cmd) as gsd:
            msg = Message(type=MessageType.HEARTBEAT)
            await gsd.send(msg)

            # We should receive an echo back
            response = await gsd.receive()
            assert response is not None

    @pytest.mark.anyio
    async def test_send_raises_when_not_running(self):
        """Send raises RuntimeError when process not started."""
        cmd = echo_script()
        gsd = GSDWrapper(cmd)

        with pytest.raises(RuntimeError, match="not started"):
            await gsd.send(Message(type=MessageType.HEARTBEAT))

    @pytest.mark.anyio
    async def test_send_multiple_messages(self):
        """Can send multiple messages sequentially."""
        cmd = echo_script()
        async with GSDWrapper(cmd) as gsd:
            for i in range(5):
                msg = TaskRequest(task_type="test", payload={"index": i})
                await gsd.send(msg)
                response = await gsd.receive()
                assert response is not None


class TestGSDWrapperReceive:
    """Test GSDWrapper.receive method."""

    @pytest.mark.anyio
    async def test_receive_parses_json_response(self):
        """Receive parses JSON response from stdout."""
        cmd = echo_script()
        async with GSDWrapper(cmd) as gsd:
            req = TaskRequest(task_type="execute", payload={"test": True})
            await gsd.send(req)

            response = await gsd.receive()
            assert isinstance(response, Message)
            assert response.type == MessageType.RESPONSE

    @pytest.mark.anyio
    async def test_receive_raises_when_not_running(self):
        """Receive raises RuntimeError when process not started."""
        cmd = echo_script()
        gsd = GSDWrapper(cmd)

        with pytest.raises(RuntimeError, match="not started"):
            await gsd.receive()

    @pytest.mark.anyio
    async def test_receive_handles_partial_lines(self):
        """Receive buffers partial lines until complete."""
        # This test uses partial_response_script which sends chars one at a time
        cmd = partial_response_script()
        async with GSDWrapper(cmd) as gsd:
            # Send a request to trigger the partial response
            req = TaskRequest(task_type="trigger")
            await gsd.send(req)

            # Receive should buffer until newline is found
            response = await gsd.receive()
            assert response is not None
            assert response.type == MessageType.RESPONSE

    @pytest.mark.anyio
    async def test_receive_handles_process_exit_with_stderr(self):
        """Receive classifies error when process exits with stderr."""
        cmd = rate_limit_error_script()
        gsd = GSDWrapper(cmd)

        # Start the process (it will exit immediately)
        await gsd.start()

        # Give process time to exit
        await anyio.sleep(0.1)

        # Attempting to receive should raise TransientError (rate limit)
        with pytest.raises(TransientError):
            await gsd.receive()

    @pytest.mark.anyio
    async def test_receive_handles_auth_error(self):
        """Receive classifies auth error as permanent."""
        cmd = auth_error_script()
        gsd = GSDWrapper(cmd)

        await gsd.start()
        await anyio.sleep(0.1)

        # Auth errors are permanent
        with pytest.raises(PermanentError):
            await gsd.receive()

    @pytest.mark.anyio
    async def test_receive_handles_endofstream(self):
        """Receive handles EndOfStream when process exits without sending data."""
        # Script that closes stdout immediately and exits with error
        script = """
import sys
sys.stdout.close()
sys.exit(1)
"""
        cmd = [sys.executable, "-c", script]
        gsd = GSDWrapper(cmd)

        await gsd.start()
        await anyio.sleep(0.1)

        # Should raise TransientError (default when no stderr to classify)
        with pytest.raises(TransientError):
            await gsd.receive()


class TestBufferOverflow:
    """Test buffer overflow protection."""

    @pytest.mark.anyio
    async def test_buffer_overflow_raises_protocol_error(self):
        """Buffer overflow raises ProtocolError."""
        # Script that sends data without newline until buffer overflows
        script = f"""
import sys
# Write more than buffer limit without newline
sys.stdout.write("x" * {_MAX_BUFFER_SIZE + 1000})
sys.stdout.flush()
# Keep process alive briefly
import time
time.sleep(1)
"""
        cmd = [sys.executable, "-c", script]

        async with GSDWrapper(cmd) as gsd:
            # Send a request to trigger
            req = TaskRequest(task_type="trigger")
            await gsd.send(req)

            with pytest.raises(ProtocolError, match="Buffer overflow"):
                await gsd.receive()


# ==================== send_request Tests ====================


class TestGSDWrapperSendRequest:
    """Test GSDWrapper.send_request method."""

    @pytest.mark.anyio
    async def test_send_request_returns_response(self):
        """send_request sends request and returns response."""
        cmd = echo_script()
        async with GSDWrapper(cmd) as gsd:
            req = TaskRequest(
                task_type="execute",
                payload={"prompt": "Hello"},
            )
            response = await gsd.send_request(req)

            assert isinstance(response, TaskResponse)
            assert response.success is True
            assert "echo" in response.result

    @pytest.mark.anyio
    async def test_send_request_timeout_raises_error(self):
        """send_request raises TimeoutError when timeout exceeded."""
        # Script with 5 second delay
        cmd = delayed_echo_script(5.0)

        async with GSDWrapper(cmd) as gsd:
            req = TaskRequest(task_type="slow")

            # Use short timeout
            with pytest.raises(TimeoutError, match="timed out"):
                await gsd.send_request(req, timeout=0.1)

    @pytest.mark.anyio
    async def test_send_request_with_custom_timeout(self):
        """send_request respects custom timeout."""
        # Short delay that completes within timeout
        cmd = delayed_echo_script(0.05)

        async with GSDWrapper(cmd) as gsd:
            req = TaskRequest(task_type="quick")

            # Should complete within 1 second timeout
            response = await gsd.send_request(req, timeout=1.0)
            assert response.success is True

    @pytest.mark.anyio
    async def test_send_request_process_exit_classifies_error(self):
        """send_request classifies error when process exits."""
        cmd = rate_limit_error_script()
        gsd = GSDWrapper(cmd)

        await gsd.start()
        await anyio.sleep(0.1)

        req = TaskRequest(task_type="test")

        with pytest.raises(TransientError):
            await gsd.send_request(req)


# ==================== Process State Tests ====================


class TestGSDWrapperProcessState:
    """Test GSDWrapper process state properties."""

    @pytest.mark.anyio
    async def test_is_running_before_start(self):
        """is_running is False before start."""
        cmd = echo_script()
        gsd = GSDWrapper(cmd)
        assert gsd.is_running is False

    @pytest.mark.anyio
    async def test_is_running_after_start(self):
        """is_running is True after start."""
        cmd = echo_script()
        async with GSDWrapper(cmd) as gsd:
            assert gsd.is_running is True

    @pytest.mark.anyio
    async def test_is_running_after_stop(self):
        """is_running is False after stop."""
        cmd = echo_script()
        gsd = GSDWrapper(cmd)
        await gsd.start()
        await gsd.stop()
        assert gsd.is_running is False

    @pytest.mark.anyio
    async def test_pid_is_none_before_start(self):
        """pid is None before start."""
        cmd = echo_script()
        gsd = GSDWrapper(cmd)
        assert gsd.pid is None

    @pytest.mark.anyio
    async def test_pid_is_set_after_start(self):
        """pid is set after start."""
        cmd = echo_script()
        async with GSDWrapper(cmd) as gsd:
            assert gsd.pid is not None
            assert gsd.pid > 0

    @pytest.mark.anyio
    async def test_returncode_is_none_while_running(self):
        """returncode is None while process is running."""
        cmd = echo_script()
        async with GSDWrapper(cmd) as gsd:
            assert gsd.returncode is None

    @pytest.mark.anyio
    async def test_stdin_stdout_stderr_available(self):
        """stdin, stdout, stderr are available while running."""
        cmd = echo_script()
        async with GSDWrapper(cmd) as gsd:
            assert gsd.stdin is not None
            assert gsd.stdout is not None
            assert gsd.stderr is not None


class TestGSDWrapperRepr:
    """Test GSDWrapper string representation."""

    @pytest.mark.anyio
    async def test_repr_shows_stopped(self):
        """repr shows stopped status when not running."""
        cmd = echo_script()
        gsd = GSDWrapper(cmd)
        assert "stopped" in repr(gsd)

    @pytest.mark.anyio
    async def test_repr_shows_running(self):
        """repr shows running status when running."""
        cmd = echo_script()
        async with GSDWrapper(cmd) as gsd:
            assert "running" in repr(gsd)
            assert str(gsd.pid) in repr(gsd)


# ==================== Edge Cases ====================


class TestEdgeCases:
    """Test edge cases and error scenarios."""

    @pytest.mark.anyio
    async def test_stop_is_idempotent(self):
        """stop() can be called multiple times safely."""
        cmd = echo_script()
        gsd = GSDWrapper(cmd)
        await gsd.start()

        # Multiple stops should not raise
        await gsd.stop()
        await gsd.stop()
        await gsd.stop()

        assert not gsd.is_running

    @pytest.mark.anyio
    async def test_stop_before_start_is_safe(self):
        """stop() before start() is safe."""
        cmd = echo_script()
        gsd = GSDWrapper(cmd)

        # Should not raise
        await gsd.stop()
        assert not gsd.is_running

    @pytest.mark.anyio
    async def test_large_response_handling(self):
        """Can handle large responses (100KB)."""
        cmd = large_response_script(100)  # 100KB response

        async with GSDWrapper(cmd) as gsd:
            req = TaskRequest(task_type="large")
            response = await gsd.send_request(req, timeout=10.0)
            assert response.success is True
            assert len(response.result.get("data", "")) > 50000

    @pytest.mark.anyio
    async def test_rapid_send_receive_cycles(self):
        """Can handle rapid send/receive cycles."""
        cmd = echo_script()

        async with GSDWrapper(cmd) as gsd:
            for i in range(20):
                req = TaskRequest(
                    task_type="rapid",
                    payload={"iteration": i},
                )
                response = await gsd.send_request(req, timeout=5.0)
                assert response.success is True


# ==================== anyio Configuration ====================


# Configure anyio to use asyncio backend for tests
@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"
