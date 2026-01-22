---
phase: 03-gsd-integration
plan: 01
subsystem: ipc
tags: [protocol, subprocess, anyio, ndjson, lifecycle-management]

# Dependency graph
requires:
  - phase: 01-foundation
    provides: Exception hierarchy (PermanentError, TimeoutError), logging
provides:
  - "Message protocol types for GSD IPC (Message, TaskRequest, TaskResponse)"
  - "GSDWrapper for subprocess lifecycle management"
  - "ProtocolError exception for malformed messages"
affects: [03-02-transport, 03-03-execution]

# Tech tracking
tech-stack:
  added:
    - anyio>=4.8.0
  patterns:
    - "NDJSON message framing (newline-delimited JSON)"
    - "Async context manager for subprocess lifecycle"
    - "SIGTERM -> wait -> SIGKILL graceful shutdown pattern"

key-files:
  created:
    - src/auto_gsd/protocol.py
    - src/auto_gsd/gsd_wrapper.py
  modified:
    - pyproject.toml

key-decisions:
  - "Use dataclasses with to_dict/from_dict pattern (consistent with state.py)"
  - "Default message type in subclasses via field default (avoid inheritance issues)"
  - "Use subprocess.PIPE constant with anyio.open_process"

patterns-established:
  - "Protocol pattern: dataclass + to_json/from_json + to_dict/from_dict"
  - "Subprocess pattern: async context manager with start/stop lifecycle"
  - "Graceful shutdown: terminate -> wait with timeout -> kill"

# Metrics
duration: 4min
completed: 2026-01-22
---

# Phase 3 Plan 01: Protocol Types and GSD Wrapper Summary

**NDJSON message protocol types and anyio-based subprocess wrapper for GSD IPC communication**

## Performance

- **Duration:** 4 min
- **Started:** 2026-01-22T00:26:26Z
- **Completed:** 2026-01-22T00:30:41Z
- **Tasks:** 2
- **Files modified:** 3

## Accomplishments
- Created message protocol types (Message, TaskRequest, TaskResponse) with JSON serialization
- Implemented GSDWrapper class with async context manager for subprocess lifecycle
- Added anyio dependency for production-grade async subprocess management
- Established patterns for GSD IPC that Plan 02 (transport) will build upon

## Task Commits

Each task was committed atomically:

1. **Task 1: Create protocol types for GSD IPC** - `1bcd1e8` (feat)
2. **Task 2: Create GSD subprocess wrapper with lifecycle management** - `897bd5e` (feat)

## Files Created/Modified
- `src/auto_gsd/protocol.py` (328 lines) - MessageType enum, Message/TaskRequest/TaskResponse dataclasses, ProtocolError exception, JSON serialization
- `src/auto_gsd/gsd_wrapper.py` (312 lines) - GSDWrapper class with start/stop/is_running, async context manager, graceful shutdown
- `pyproject.toml` - Added anyio>=4.8.0 dependency

## Decisions Made
- Used dataclass pattern with to_dict/from_dict for JSON serialization (consistent with existing state.py pattern)
- Message subclasses (TaskRequest, TaskResponse) set default type via field default to avoid dataclass inheritance issues
- Used subprocess.PIPE from standard library with anyio.open_process (anyio doesn't have its own PIPE constant)

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Installed missing anyio dependency**
- **Found during:** Task 2 (GSDWrapper creation)
- **Issue:** anyio not installed - `ModuleNotFoundError: No module named 'anyio'`
- **Fix:** Added `anyio>=4.8.0` to pyproject.toml dependencies and installed in venv
- **Files modified:** pyproject.toml
- **Verification:** Import succeeds, subprocess tests pass
- **Committed in:** 897bd5e (Task 2 commit)

**2. [Rule 1 - Bug] Fixed incorrect anyio subprocess API usage**
- **Found during:** Task 2 (GSDWrapper testing)
- **Issue:** Used `anyio.subprocess.PIPE` which doesn't exist - anyio uses standard subprocess.PIPE
- **Fix:** Import subprocess module and use `subprocess.PIPE` instead
- **Files modified:** src/auto_gsd/gsd_wrapper.py
- **Verification:** Context manager test passes, subprocess spawns correctly
- **Committed in:** 897bd5e (Task 2 commit)

---

**Total deviations:** 2 auto-fixed (1 blocking, 1 bug)
**Impact on plan:** Both fixes necessary for correctness. No scope creep.

## Issues Encountered
None beyond the auto-fixed deviations above.

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- Protocol types ready for Plan 02 (transport layer) to use for send/receive
- GSDWrapper lifecycle management complete, Plan 02 will add _send/_receive methods
- NDJSON buffer (bytearray) initialized, ready for message accumulation in Plan 02

---
*Phase: 03-gsd-integration*
*Completed: 2026-01-22*
