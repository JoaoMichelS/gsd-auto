---
phase: "08"
plan: "02"
title: "Async Sandbox Integration"
subsystem: "safety"
tags: ["docker", "async", "anyio", "sandbox", "timeout"]

dependency_graph:
  requires:
    - "08-01: Docker sandbox infrastructure"
  provides:
    - "Async wrapper for container execution"
    - "Non-blocking sandbox for orchestration components"
  affects:
    - "QAAgent can use sandbox isolation"
    - "Orchestrator can run isolated commands"

tech_stack:
  added: []
  patterns:
    - "anyio.fail_after for timeout enforcement"
    - "anyio.to_thread.run_sync for blocking operations"
    - "Async context manager for resource cleanup"

key_files:
  created:
    - "src/auto_gsd/async_sandbox.py"
    - "tests/test_async_sandbox.py"
  modified: []

decisions:
  - id: "08-02-01"
    choice: "Use anyio.fail_after for timeout"
    rationale: "Docker's wait(timeout) is HTTP timeout, not execution timeout"
  - id: "08-02-02"
    choice: "Exit code 124 on timeout"
    rationale: "Unix convention, matches qa_agent.py pattern"
  - id: "08-02-03"
    choice: "Internal timeout = external + 10s"
    rationale: "Backup safety margin for edge cases"
  - id: "08-02-04"
    choice: "Add async context manager support"
    rationale: "Ensures cleanup on exit, enables 'async with' usage"

metrics:
  duration: "3m 26s"
  completed: "2026-01-22"
---

# Phase 08 Plan 02: Async Sandbox Integration Summary

**One-liner:** Async Docker sandbox wrapper using anyio for non-blocking container execution with reliable timeout enforcement.

## What Was Built

AsyncDockerSandbox wraps DockerSandbox with async/await support:
- Non-blocking execution via `anyio.to_thread.run_sync`
- Reliable timeout via `anyio.fail_after` (not Docker's HTTP timeout)
- Exit code 124 on timeout (Unix convention)
- Async context manager for automatic cleanup

## Key Implementation Details

### Timeout Enforcement

```python
# External timeout is reliable enforcement
with anyio.fail_after(timeout_seconds):
    result = await anyio.to_thread.run_sync(
        lambda: sync_sandbox.run_command(...)
    )
```

Docker's `container.wait(timeout=N)` is an HTTP timeout to the daemon, NOT an execution timeout. We use `anyio.fail_after()` for actual enforcement.

### Timeout Result

```python
return SandboxResult(
    exit_code=124,  # Standard Unix timeout
    stdout="",
    stderr=f"Timed out after {timeout_seconds}s",
    timed_out=True,
)
```

### Context Manager Support

```python
async with AsyncDockerSandbox() as sandbox:
    result = await sandbox.run_command(...)
# Cleanup happens automatically
```

## Files Created

| File | Lines | Purpose |
|------|-------|---------|
| `src/auto_gsd/async_sandbox.py` | 152 | Async wrapper for DockerSandbox |
| `tests/test_async_sandbox.py` | 592 | Comprehensive test suite |

## Test Coverage

28 tests covering:
- Initialization (default and custom config)
- Lazy sync sandbox initialization
- run_command success and failure cases
- Timeout handling (exit code 124, timed_out flag)
- Cleanup behavior (single and multiple calls)
- Context manager entry/exit
- anyio usage verification (fail_after, to_thread.run_sync)
- Re-exports verification

## Decisions Made

### 1. Use anyio.fail_after for Timeout
**Choice:** External timeout via anyio, not Docker's wait timeout
**Rationale:** Docker's wait(timeout) is HTTP timeout to daemon, not execution timeout. anyio.fail_after provides reliable cancellation.

### 2. Exit Code 124 on Timeout
**Choice:** Return exit code 124 when command times out
**Rationale:** Unix convention for timeout (used by coreutils timeout command). Matches qa_agent.py pattern for consistency.

### 3. Internal Timeout Buffer
**Choice:** Pass timeout_seconds + 10 to sync sandbox
**Rationale:** Backup safety margin. External anyio timeout is primary enforcement, internal is fallback.

### 4. Async Context Manager
**Choice:** Implement `__aenter__` and `__aexit__`
**Rationale:** Ensures cleanup happens automatically, enables clean `async with` syntax.

## Verification

All verification checks pass:
- [x] `pytest tests/test_async_sandbox.py -v` - 28 tests pass
- [x] `from auto_gsd.async_sandbox import AsyncDockerSandbox` - imports correctly
- [x] Timeout uses anyio.fail_after - verified in code and tests
- [x] Exit code 124 on timeout - verified in tests

## Deviations from Plan

None - plan executed exactly as written.

## Task Commits

| Task | Commit | Description |
|------|--------|-------------|
| 1 | 2ba12ac | Create AsyncDockerSandbox wrapper |
| 2 | d0ee2c7 | Add comprehensive async sandbox tests |

## Requirements Satisfied

- **SAFE-01** (partial): Async interface for container isolation
- **SAFE-02** (partial): Async interface for resource limits

## Next Phase Readiness

AsyncDockerSandbox is ready for integration with:
- QAAgent for sandboxed test execution
- Orchestrator for isolated command execution
- Any async component needing Docker container isolation

---
*Summary generated: 2026-01-22*
