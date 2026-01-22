---
phase: 03-gsd-integration
plan: 02
subsystem: ipc
tags: [ndjson, subprocess, anyio, testing, protocol, communication]

# Dependency graph
requires:
  - phase: 03-gsd-integration
    provides: Protocol types (Message, TaskRequest, TaskResponse), GSDWrapper lifecycle
provides:
  - "NDJSON send/receive methods for GSD IPC"
  - "send_request() with configurable timeout"
  - "Buffer overflow protection (1MB limit)"
  - "Error classification on process exit"
  - "Comprehensive test suites (91 tests)"
affects: [03-03-execution, future-task-orchestration]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Accumulate-and-try pattern for NDJSON buffering"
    - "Smart message parsing based on type field"
    - "Mock subprocess testing with inline Python scripts"

key-files:
  created:
    - tests/test_protocol.py
    - tests/test_gsd_wrapper.py
  modified:
    - src/auto_gsd/gsd_wrapper.py

key-decisions:
  - "Use _parse_message() to detect response type from JSON (avoids base class parse errors)"
  - "Handle process exit in send/receive by calling _handle_process_exit() instead of raising RuntimeError"
  - "Use inline Python scripts for mock subprocess testing (portable, no external deps)"

patterns-established:
  - "NDJSON communication: JSON + newline, read until newline found"
  - "Error classification on process exit: read stderr, use classify_error()"
  - "Async subprocess testing: pytest-anyio with mock Python subprocesses"

# Metrics
duration: 5min
completed: 2026-01-22
---

# Phase 3 Plan 02: NDJSON Communication and Tests Summary

**NDJSON send/receive/send_request methods with timeout handling, buffer protection, and 91-test comprehensive suite**

## Performance

- **Duration:** 5 min
- **Started:** 2026-01-22T00:32:31Z
- **Completed:** 2026-01-22T00:37:48Z
- **Tasks:** 2
- **Files modified:** 3

## Accomplishments
- Implemented NDJSON communication methods (send, receive, send_request) in GSDWrapper
- Added 1MB buffer overflow protection with ProtocolError
- Integrated error_classifier for process exit error classification
- Created comprehensive protocol test suite (60 tests, 517 lines)
- Created comprehensive gsd_wrapper test suite (31 tests, 540 lines)

## Task Commits

Each task was committed atomically:

1. **Task 1: Implement NDJSON send/receive in GSDWrapper** - `da4f5b0` (feat)
2. **Task 2: Create protocol and wrapper tests** - `2d6d6b8` (test)

## Files Created/Modified
- `src/auto_gsd/gsd_wrapper.py` - Added send(), receive(), send_request(), _parse_message(), _handle_process_exit() methods
- `tests/test_protocol.py` - Unit tests for MessageType, Message, TaskRequest, TaskResponse, ProtocolError
- `tests/test_gsd_wrapper.py` - Integration tests for context manager, send/receive, buffering, timeout, error handling

## Decisions Made
- Used `_parse_message()` helper to detect message type from JSON and use appropriate class (Message vs TaskResponse vs TaskRequest)
- Changed send/receive to handle process exit gracefully by calling `_handle_process_exit()` instead of raising RuntimeError when process has exited
- Used inline Python scripts for mock subprocess testing - portable and requires no external dependencies

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed Message.from_json() not handling response fields**
- **Found during:** Task 2 (test_send_writes_json_plus_newline)
- **Issue:** Base Message.from_json() couldn't parse responses with success/result fields
- **Fix:** Added `_parse_message()` method that detects type field and uses appropriate class
- **Files modified:** src/auto_gsd/gsd_wrapper.py
- **Verification:** All send/receive tests pass
- **Committed in:** 2d6d6b8 (Task 2 commit)

**2. [Rule 1 - Bug] Fixed send/receive raising RuntimeError when process already exited**
- **Found during:** Task 2 (test_receive_handles_process_exit_with_stderr)
- **Issue:** send() and receive() raised RuntimeError immediately if process had exited, preventing error classification
- **Fix:** Changed check to call `_handle_process_exit()` when process has exited but was started
- **Files modified:** src/auto_gsd/gsd_wrapper.py
- **Verification:** Error classification tests pass
- **Committed in:** 2d6d6b8 (Task 2 commit)

---

**Total deviations:** 2 auto-fixed (2 bugs)
**Impact on plan:** Both fixes necessary for correct behavior. No scope creep.

## Issues Encountered
None beyond the auto-fixed deviations above.

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- GSD IPC communication complete with send/receive/send_request methods
- Plan 03 (task execution) can build on these methods to implement actual task execution
- Test patterns established for subprocess communication testing

---
*Phase: 03-gsd-integration*
*Completed: 2026-01-22*
