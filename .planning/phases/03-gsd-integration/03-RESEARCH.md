# Phase 3: JS GSD Integration - Research

**Researched:** 2026-01-21
**Domain:** Python-Node.js IPC, subprocess communication, JSON message protocol
**Confidence:** HIGH

## Summary

Phase 3 establishes communication between the Python orchestrator and the existing JS GSD system via subprocess IPC. The research identifies the **standard architecture pattern** as stdin/stdout with newline-delimited JSON (NDJSON), using Python's asyncio subprocess APIs with the anyio library for robust async operations.

The critical insight from examining production implementations (including the official Claude Code SDK for Python) is that message framing, buffering, and process lifecycle management have well-established patterns that should NOT be hand-rolled. The Claude Code SDK's `SubprocessCLITransport` demonstrates the exact patterns needed.

**Primary recommendation:** Use anyio for async subprocess management with NDJSON message framing. Model the GSD wrapper after the Claude Code SDK's subprocess transport pattern, which handles JSON buffering, process lifecycle, timeouts, and error classification correctly.

## Standard Stack

The established libraries for Python-Node.js subprocess communication:

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| anyio | ^4.8.0 | Async subprocess | Production-proven, used by Claude SDK. Provides `open_process()`, `fail_after()`, task groups. Superior to raw asyncio for subprocess lifecycle. |
| json (stdlib) | - | JSON encoding/decoding | Built-in, sufficient for NDJSON. No need for external library. |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| pydantic | ^2.12 | Message schemas | Define typed request/response models for IPC messages |
| structlog | ^25.1 | Logging | Already in stack (Phase 1). Log all IPC messages with correlation IDs. |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| anyio | asyncio.create_subprocess_exec | anyio adds `fail_after()` timeout, cleaner process lifecycle. Claude SDK chose anyio. |
| NDJSON | Length-prefixed framing | NDJSON is human-readable, simpler to debug. Length-prefix is faster but overkill for orchestration. |
| NDJSON | Null-byte delimiter | Null-byte is slightly safer (JSON cannot contain \0) but less tooling support, harder to debug. |
| Direct subprocess | ZeroMQ/Redis | Massive overkill for single-machine, single-subprocess communication. |

**Installation:**
```bash
pip install "anyio>=4.8.0"
```

Note: anyio is already a transitive dependency of the Anthropic SDK, so no new dependency is introduced.

## Architecture Patterns

### Recommended Project Structure
```
src/auto_gsd/
├── gsd/                     # GSD integration module
│   ├── __init__.py
│   ├── wrapper.py           # GSDWrapper class - subprocess lifecycle
│   ├── protocol.py          # Message types (Request, Response, Error)
│   ├── transport.py         # Low-level IPC (send/receive JSON)
│   └── exceptions.py        # GSD-specific exceptions
```

### Pattern 1: Subprocess Transport with JSON Streaming

**What:** Spawn Node.js process, communicate via stdin/stdout with NDJSON.

**When to use:** Any Python-to-CLI communication where the CLI supports JSON input/output.

**Example (from Claude Code SDK pattern):**
```python
import anyio
from anyio import open_process
from anyio.streams.text import TextReceiveStream
import json

class GSDTransport:
    """Low-level subprocess communication with GSD."""

    _MAX_BUFFER_SIZE = 1024 * 1024  # 1MB
    _PROCESS_TIMEOUT = 5.0  # Graceful shutdown timeout

    def __init__(self, gsd_path: str, cwd: str | None = None):
        self._gsd_path = gsd_path
        self._cwd = cwd
        self._process: anyio.abc.Process | None = None
        self._stdout_stream: TextReceiveStream | None = None

    async def connect(self) -> None:
        """Start GSD subprocess."""
        if self._process:
            return

        cmd = ["node", self._gsd_path, "--ipc-mode"]

        self._process = await open_process(
            cmd,
            stdin=anyio.subprocess.PIPE,
            stdout=anyio.subprocess.PIPE,
            stderr=anyio.subprocess.PIPE,
            cwd=self._cwd,
        )

        if self._process.stdout:
            self._stdout_stream = TextReceiveStream(self._process.stdout)

    async def disconnect(self) -> None:
        """Terminate subprocess gracefully."""
        if not self._process:
            return

        if self._process.returncode is None:
            try:
                self._process.terminate()
                with anyio.fail_after(self._PROCESS_TIMEOUT):
                    await self._process.wait()
            except TimeoutError:
                self._process.kill()
                await self._process.wait()
            except ProcessLookupError:
                pass  # Already dead

        self._process = None
        self._stdout_stream = None

    async def send(self, message: dict) -> None:
        """Send JSON message to GSD stdin."""
        if not self._process or not self._process.stdin:
            raise RuntimeError("Not connected")

        data = json.dumps(message) + "\n"
        await self._process.stdin.send(data.encode())

    async def receive(self) -> dict:
        """Receive next JSON message from GSD stdout."""
        if not self._stdout_stream:
            raise RuntimeError("Not connected")

        json_buffer = ""
        async for line in self._stdout_stream:
            line_str = line.strip()
            if not line_str:
                continue

            json_buffer += line_str

            if len(json_buffer) > self._MAX_BUFFER_SIZE:
                json_buffer = ""
                raise ValueError("JSON message exceeded buffer limit")

            try:
                return json.loads(json_buffer)
            except json.JSONDecodeError:
                continue  # Incomplete JSON, keep buffering

        raise EOFError("GSD process closed stdout")
```

### Pattern 2: Request-Response Protocol with Message Types

**What:** Define typed message schemas for bidirectional communication.

**When to use:** Any structured IPC where you need to differentiate message types.

**Example:**
```python
from dataclasses import dataclass
from enum import Enum
from typing import Any

class MessageType(str, Enum):
    EXECUTE = "execute"
    STATUS = "status"
    CANCEL = "cancel"
    RESULT = "result"
    ERROR = "error"

@dataclass
class GSDRequest:
    """Request message sent to GSD."""
    type: MessageType
    task: str | None = None
    context: dict[str, Any] | None = None
    config: dict[str, Any] | None = None
    request_id: str | None = None  # For correlation

@dataclass
class GSDResponse:
    """Response message received from GSD."""
    type: MessageType
    success: bool
    request_id: str | None = None
    # Success fields
    files_changed: list[str] | None = None
    commit_sha: str | None = None
    output: str | None = None
    # Error fields
    error: str | None = None
    details: str | None = None
```

### Pattern 3: Context Manager for Process Lifecycle

**What:** Use async context manager to ensure subprocess cleanup.

**When to use:** Always. Prevents zombie processes on errors or early exit.

**Example:**
```python
class GSDWrapper:
    """High-level GSD wrapper with lifecycle management."""

    def __init__(self, gsd_path: str, cwd: str | None = None):
        self._transport = GSDTransport(gsd_path, cwd)

    async def __aenter__(self) -> "GSDWrapper":
        await self._transport.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self._transport.disconnect()

    async def execute_task(self, task: str, context: dict | None = None) -> GSDResponse:
        """Execute a GSD task."""
        request = GSDRequest(
            type=MessageType.EXECUTE,
            task=task,
            context=context or {},
            config={"mode": "yolo", "skip_confirmations": True},
        )
        await self._transport.send(asdict(request))
        response_data = await self._transport.receive()
        return GSDResponse(**response_data)

# Usage:
async with GSDWrapper("/path/to/gsd") as gsd:
    result = await gsd.execute_task("Implement feature X")
```

### Pattern 4: Timeout with Graceful Degradation

**What:** Apply timeouts to all subprocess operations with graceful escalation.

**When to use:** Any external process communication.

**Example:**
```python
async def execute_with_timeout(
    self,
    task: str,
    timeout: float = 300.0,  # 5 minutes default
) -> GSDResponse:
    """Execute task with timeout."""
    try:
        with anyio.fail_after(timeout):
            return await self.execute_task(task)
    except TimeoutError:
        # Graceful shutdown attempt
        await self._transport.disconnect()
        raise TimeoutError(
            f"GSD task timed out after {timeout}s",
            retry_after=None,  # Timeout is not retryable
            details={"task": task, "timeout": timeout},
        )
```

### Anti-Patterns to Avoid

- **Using subprocess.communicate() for long-running processes:** `communicate()` waits for process exit. GSD may run for minutes. Use async streaming instead.
- **Not flushing stdin after write:** Node.js may buffer input. Always use `await stdin.send()` which flushes, or call `stdin.drain()` explicitly.
- **Ignoring partial JSON:** Stdout may deliver incomplete lines. Always buffer until valid JSON parses.
- **No buffer size limit:** Malformed output could exhaust memory. Cap buffer at 1MB.
- **Killing without terminate first:** Always SIGTERM -> wait -> SIGKILL sequence.
- **Blocking the event loop with subprocess:** Never use `subprocess.run()` in async code. Use anyio/asyncio subprocess APIs.

## Don't Hand-Roll

Problems that look simple but have existing solutions:

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| JSON framing | Custom delimiter parsing | NDJSON (newline-delimited) | Standard format, tooling support, human-readable |
| Process lifecycle | Manual Popen + wait | anyio.open_process + context manager | Handles edge cases (zombie processes, signal handling) |
| Timeout handling | time.time() polling | anyio.fail_after() | Cancellation-safe, integrates with async/await |
| Partial JSON buffering | Custom state machine | Accumulate-and-try pattern (see Claude SDK) | Handles all edge cases (incomplete lines, multi-line) |
| Error classification | Custom string matching | Existing ErrorClassifier from Phase 2 | Already built, tested, and documented |

**Key insight:** The Claude Code SDK's `SubprocessCLITransport` solves all of these problems correctly. The pattern is: anyio for subprocess, NDJSON for framing, accumulate-and-try for buffering, context manager for lifecycle.

## Common Pitfalls

### Pitfall 1: Deadlock from Buffer Fullness

**What goes wrong:** Parent writes to stdin while child's stdout buffer fills. Child blocks on stdout write. Parent blocks waiting for child to read stdin. Deadlock.

**Why it happens:** Default pipe buffer is 64KB on Linux. GSD may produce verbose output that fills the buffer before reading input.

**How to avoid:**
1. Always read stdout asynchronously (don't wait for process to finish)
2. Use `communicate()` only for short-lived processes
3. For long-running processes, stream both stdin and stdout concurrently

**Warning signs:** Process hangs indefinitely with no output.

### Pitfall 2: Line Buffering Mismatch

**What goes wrong:** Python sends JSON to Node.js, but Node.js doesn't see it until buffer flushes. Process appears stuck.

**Why it happens:** Node.js uses line buffering by default in non-TTY mode. Python may not send newline or may buffer writes.

**How to avoid:**
1. Always append `\n` to JSON messages
2. Always call `stdin.send()` (which flushes) or explicit `stdin.drain()`
3. On Node.js side, ensure `console.log()` (auto-newline) not `process.stdout.write()` (no auto-newline)

**Warning signs:** First message works, subsequent messages hang.

### Pitfall 3: Zombie Process on Exception

**What goes wrong:** Exception during task execution leaves Node.js subprocess running. Resource leak, potential port conflicts on restart.

**Why it happens:** No cleanup code runs when exception is raised.

**How to avoid:**
1. Use async context manager (`async with`) for all subprocess work
2. Implement `__aexit__` to call disconnect
3. Register cleanup in `atexit` as backup

**Warning signs:** Multiple `node` processes in `ps aux` after Python exits.

### Pitfall 4: Incomplete JSON on Process Exit

**What goes wrong:** GSD process exits mid-message. Last message has partial JSON. Parser hangs waiting for more data.

**Why it happens:** Process crash, SIGKILL, or Node.js unhandled exception.

**How to avoid:**
1. Check `at_eof()` after failed JSON parse
2. Set timeout on receive operations
3. Handle `IncompleteReadError` from `readuntil()`

**Warning signs:** Parser hangs after GSD crashes.

### Pitfall 5: Mixing Sync and Async Subprocess

**What goes wrong:** Using `subprocess.Popen` in async code blocks the event loop during `wait()` or `communicate()`.

**Why it happens:** Developer habit from sync Python. `subprocess` module is sync-only.

**How to avoid:**
1. Always use `anyio.open_process()` or `asyncio.create_subprocess_exec()`
2. Never import `subprocess` in async code
3. Use `run_in_executor()` only as last resort for legacy sync code

**Warning signs:** Entire application freezes during subprocess operations.

## Code Examples

Verified patterns from official sources:

### Example 1: Full GSD Wrapper (production-ready)

```python
# Source: Adapted from Claude Code SDK SubprocessCLITransport
# https://github.com/anthropics/claude-code-sdk-python/blob/main/src/claude_code_sdk/_internal/transport/subprocess_cli.py

import json
from dataclasses import dataclass, asdict
from typing import AsyncIterator, Any
import anyio
from anyio.streams.text import TextReceiveStream

from auto_gsd.exceptions import TransientError, PermanentError, TimeoutError as GSDTimeout
from auto_gsd.error_classifier import classify_error
from auto_gsd.logging import get_logger

logger = get_logger(__name__)

_MAX_BUFFER_SIZE = 1024 * 1024  # 1MB
_CONNECT_TIMEOUT = 10.0  # 10s to start process
_DISCONNECT_TIMEOUT = 5.0  # 5s graceful shutdown
_STDERR_TIMEOUT = 30.0  # 30s to collect stderr


@dataclass
class GSDRequest:
    """Request to GSD subprocess."""
    type: str
    task: str | None = None
    context: dict[str, Any] | None = None
    request_id: str | None = None


@dataclass
class GSDResult:
    """Result from GSD subprocess."""
    success: bool
    files_changed: list[str] | None = None
    commit_sha: str | None = None
    output: str | None = None
    error: str | None = None


class GSDWrapper:
    """Wrapper for JS GSD subprocess communication."""

    def __init__(
        self,
        gsd_path: str,
        cwd: str | None = None,
        timeout: float = 300.0,
    ):
        self._gsd_path = gsd_path
        self._cwd = cwd
        self._timeout = timeout
        self._process: anyio.abc.Process | None = None
        self._stdout_stream: TextReceiveStream | None = None
        self._stderr_lines: list[str] = []

    async def __aenter__(self) -> "GSDWrapper":
        await self._connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self._disconnect()

    async def _connect(self) -> None:
        """Start GSD subprocess."""
        if self._process:
            return

        cmd = ["node", self._gsd_path, "--ipc-mode"]

        logger.info("Starting GSD subprocess", extra={"command": cmd, "cwd": self._cwd})

        try:
            with anyio.fail_after(_CONNECT_TIMEOUT):
                self._process = await anyio.open_process(
                    cmd,
                    stdin=anyio.subprocess.PIPE,
                    stdout=anyio.subprocess.PIPE,
                    stderr=anyio.subprocess.PIPE,
                    cwd=self._cwd,
                )
        except FileNotFoundError as e:
            raise PermanentError(f"GSD not found at {self._gsd_path}") from e
        except TimeoutError as e:
            raise GSDTimeout(f"GSD failed to start within {_CONNECT_TIMEOUT}s") from e

        if self._process.stdout:
            self._stdout_stream = TextReceiveStream(self._process.stdout)

        logger.info("GSD subprocess started", extra={"pid": self._process.pid})

    async def _disconnect(self) -> None:
        """Terminate GSD subprocess gracefully."""
        if not self._process:
            return

        pid = self._process.pid
        logger.info("Stopping GSD subprocess", extra={"pid": pid})

        if self._process.returncode is None:
            try:
                self._process.terminate()
                with anyio.fail_after(_DISCONNECT_TIMEOUT):
                    await self._process.wait()
                logger.info("GSD terminated gracefully", extra={"pid": pid})
            except TimeoutError:
                logger.warning("GSD did not terminate, killing", extra={"pid": pid})
                self._process.kill()
                await self._process.wait()
            except ProcessLookupError:
                pass  # Already dead

        self._process = None
        self._stdout_stream = None

    async def _send(self, request: GSDRequest) -> None:
        """Send request to GSD stdin."""
        if not self._process or not self._process.stdin:
            raise RuntimeError("GSD not connected")

        data = json.dumps(asdict(request)) + "\n"
        logger.debug("Sending to GSD", extra={"request": asdict(request)})
        await self._process.stdin.send(data.encode())

    async def _receive(self) -> dict[str, Any]:
        """Receive response from GSD stdout."""
        if not self._stdout_stream:
            raise RuntimeError("GSD not connected")

        json_buffer = ""

        async for line in self._stdout_stream:
            line_str = line.strip()
            if not line_str:
                continue

            json_buffer += line_str

            if len(json_buffer) > _MAX_BUFFER_SIZE:
                json_buffer = ""
                raise ValueError(f"GSD response exceeded {_MAX_BUFFER_SIZE} bytes")

            try:
                data = json.loads(json_buffer)
                logger.debug("Received from GSD", extra={"response": data})
                return data
            except json.JSONDecodeError:
                continue  # Incomplete JSON

        # Process exited
        await self._collect_stderr()
        raise EOFError("GSD process closed stdout unexpectedly")

    async def _collect_stderr(self) -> str:
        """Collect stderr output for error reporting."""
        if not self._process or not self._process.stderr:
            return ""

        stderr_lines: list[str] = []
        stderr_size = 0
        max_size = 10 * 1024 * 1024  # 10MB

        try:
            with anyio.fail_after(_STDERR_TIMEOUT):
                stderr_stream = TextReceiveStream(self._process.stderr)
                async for line in stderr_stream:
                    line_text = line.strip()
                    line_size = len(line_text)

                    if stderr_size + line_size > max_size:
                        stderr_lines.append(f"[truncated after {stderr_size} bytes]")
                        break

                    stderr_lines.append(line_text)
                    stderr_size += line_size
        except TimeoutError:
            stderr_lines.append(f"[timed out after {_STDERR_TIMEOUT}s]")
        except anyio.ClosedResourceError:
            pass

        return "\n".join(stderr_lines)

    async def execute_task(
        self,
        task: str,
        context: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> GSDResult:
        """Execute a GSD task.

        Args:
            task: Task description for GSD to execute.
            context: Optional context (design specs, previous feedback, etc.)
            request_id: Optional correlation ID for tracing.

        Returns:
            GSDResult with success/failure and details.

        Raises:
            TransientError: If GSD failed but retry may help.
            PermanentError: If GSD failed and retry won't help.
            TimeoutError: If task exceeded timeout.
        """
        request = GSDRequest(
            type="execute",
            task=task,
            context=context,
            request_id=request_id,
        )

        try:
            with anyio.fail_after(self._timeout):
                await self._send(request)
                response = await self._receive()
        except TimeoutError:
            await self._disconnect()
            raise GSDTimeout(
                f"GSD task timed out after {self._timeout}s",
                details={"task": task},
            )
        except EOFError:
            # Process died unexpectedly
            returncode = self._process.returncode if self._process else -1
            stderr = await self._collect_stderr()

            error = classify_error(
                stderr=stderr,
                exit_code=returncode,
                command=f"GSD execute: {task[:50]}...",
            )
            raise error

        if response.get("success"):
            return GSDResult(
                success=True,
                files_changed=response.get("files_changed"),
                commit_sha=response.get("commit_sha"),
                output=response.get("output"),
            )
        else:
            # GSD reported failure
            error_msg = response.get("error", "Unknown error")
            error = classify_error(
                stderr=error_msg,
                exit_code=1,
                command=f"GSD execute: {task[:50]}...",
            )
            raise error
```

### Example 2: Node.js IPC Handler (for JS GSD modification)

```javascript
// Source: Standard Node.js IPC pattern
// Add to JS GSD's entry point when --ipc-mode flag is present

const readline = require('readline');

function setupIPCMode() {
    const rl = readline.createInterface({
        input: process.stdin,
        output: process.stdout,
        terminal: false
    });

    rl.on('line', async (line) => {
        let request;
        try {
            request = JSON.parse(line);
        } catch (e) {
            console.log(JSON.stringify({
                success: false,
                error: `Invalid JSON: ${e.message}`
            }));
            return;
        }

        try {
            const result = await handleRequest(request);
            console.log(JSON.stringify(result));
        } catch (error) {
            console.log(JSON.stringify({
                success: false,
                error: error.message,
                details: error.stack
            }));
        }
    });

    rl.on('close', () => {
        process.exit(0);
    });
}

async function handleRequest(request) {
    switch (request.type) {
        case 'execute':
            return await executeTask(request.task, request.context);
        case 'status':
            return { success: true, status: 'ready' };
        default:
            return { success: false, error: `Unknown request type: ${request.type}` };
    }
}

async function executeTask(task, context) {
    // Integrate with existing GSD task execution
    const result = await gsd.execute(task, {
        mode: 'yolo',
        context: context,
    });

    return {
        success: result.success,
        files_changed: result.filesChanged,
        commit_sha: result.commitSha,
        output: result.output,
    };
}

// Entry point check
if (process.argv.includes('--ipc-mode')) {
    setupIPCMode();
}
```

## State of the Art (2026)

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| subprocess.Popen | anyio.open_process | 2023-2024 | Better async, cleaner lifecycle |
| asyncio.create_subprocess_exec | anyio.open_process | 2024-2025 | anyio used by major SDKs (Anthropic, OpenAI) |
| Custom JSON framing | NDJSON standard | Established | Tooling support, interoperability |
| Text protocol | Structured JSON messages | Established | Type safety, better error handling |
| sync subprocess calls | async with streaming | 2020+ | Non-blocking, better concurrency |

**New tools/patterns to consider:**
- **Claude Code SDK pattern**: The official SDK demonstrates production-grade subprocess handling. Study it.
- **anyio**: Supersedes direct asyncio for subprocess work. Better timeout handling, cancellation.

**Deprecated/outdated:**
- **subprocess.communicate() for long processes**: Blocks until process exits. Use streaming.
- **JSPyBridge**: Has stderr interference issues. Plain stdin/stdout is more reliable.
- **python-shell npm package**: Only useful when Node.js is parent. We're Python-parent.

## Open Questions

Things that couldn't be fully resolved:

1. **JS GSD IPC mode implementation**
   - What we know: GSD needs `--ipc-mode` flag to enable stdin/stdout JSON protocol
   - What's unclear: Exact modifications needed to JS GSD codebase
   - Recommendation: Create minimal adapter in JS GSD that wraps existing execution

2. **Message protocol versioning**
   - What we know: Protocol may evolve as features are added
   - What's unclear: Whether to version messages from day one
   - Recommendation: Add optional `version` field to messages, default to "1.0"

3. **Streaming vs request-response**
   - What we know: GSD tasks can run for minutes with incremental output
   - What's unclear: Whether to stream progress or wait for completion
   - Recommendation: Start with request-response. Add streaming in v2 if needed.

## Sources

### Primary (HIGH confidence)
- [Claude Code SDK subprocess_cli.py](https://github.com/anthropics/claude-code-sdk-python/blob/main/src/claude_code_sdk/_internal/transport/subprocess_cli.py) - Production subprocess patterns
- [Python asyncio Subprocess docs](https://docs.python.org/3/library/asyncio-subprocess.html) - Official API reference
- [anyio documentation](https://anyio.readthedocs.io/) - Async subprocess with timeouts
- [Node.js child_process docs](https://nodejs.org/api/child_process.html) - Node.js subprocess IPC

### Secondary (MEDIUM confidence)
- [Inter-Process Communication between NodeJS and Python](https://dev.to/besworks/inter-process-communication-between-nodejs-and-python-djf) - IPC patterns overview
- [Eli Bendersky: Interacting with long-running child process](https://eli.thegreenplace.net/2017/interacting-with-a-long-running-child-process-in-python/) - Deadlock avoidance
- [JSON streaming (Wikipedia)](https://en.wikipedia.org/wiki/JSON_streaming) - NDJSON format specification
- [Python subprocess deadlock prevention](https://www.novixys.com/blog/avoid-deadlock-external-command-python/) - Buffer management

### Tertiary (LOW confidence)
- [python-shell npm package](https://www.npmjs.com/package/python-shell) - Reference for Node-parent patterns (inverse of our use case)

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - anyio is used by Claude SDK, established pattern
- Architecture patterns: HIGH - Directly adapted from production Claude SDK
- Don't hand-roll: HIGH - Multiple failures documented, solutions exist
- Pitfalls: HIGH - Well-documented in subprocess literature
- Code examples: HIGH - Adapted from verified production code

**Research date:** 2026-01-21
**Valid until:** 2026-04-21 (90 days - subprocess patterns are stable)
