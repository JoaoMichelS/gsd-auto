---
phase: 02-reliability
plan: 01
subsystem: api
tags: [retry, exponential-backoff, jitter, decorator, transient-errors]

# Dependency graph
requires:
  - phase: 01-foundation
    provides: Exception hierarchy (TransientError, PermanentError), config (max_retries, retry_base_delay)
provides:
  - "@retry decorator for automatic transient error retry"
  - "RetryConfig dataclass for retry configuration"
  - "Exponential backoff with jitter calculation"
affects: [03-gsd-integration, 04-claude-cli, 07-gemini-cli]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Decorator pattern for cross-cutting concerns"
    - "Exponential backoff: min(base * 2^attempt, max) * (1 + jitter)"

key-files:
  created:
    - src/auto_gsd/retry.py
    - tests/test_retry.py
  modified: []

key-decisions:
  - "Use random.uniform(0, jitter) for jitter (not random.random())"
  - "Delay calculated per-attempt, not accumulated"
  - "On_retry callback receives 1-indexed attempt number"

patterns-established:
  - "Retry pattern: catch TransientError, let PermanentError propagate"
  - "Backoff formula: min(base_delay * 2^attempt, max_delay) * (1 + jitter)"

# Metrics
duration: 2min
completed: 2026-01-21
---

# Phase 2 Plan 01: Retry Decorator Summary

**@retry decorator with exponential backoff, jitter, retry_after hint support, and on_retry callback for transient failures**

## Performance

- **Duration:** 2 min
- **Started:** 2026-01-21T03:10:18Z
- **Completed:** 2026-01-21T03:12:24Z
- **Tasks:** 2
- **Files modified:** 2

## Accomplishments
- RetryConfig dataclass with max_retries, base_delay, max_delay, jitter_factor settings
- @retry decorator that catches TransientError and subclasses (TimeoutError, RateLimitError)
- Exponential backoff with configurable jitter and max delay cap
- Respect for retry_after hint on TransientError (uses max of calculated and hint)
- Optional on_retry callback for logging/metrics integration
- Default config loaded from settings when no config provided
- 28 comprehensive tests covering all retry scenarios

## Task Commits

Each task was committed atomically:

1. **Task 1: Create retry decorator with exponential backoff** - `fb2f88d` (feat)
2. **Task 2: Create retry tests** - `5e2d24a` (test)

## Files Created/Modified
- `src/auto_gsd/retry.py` - RetryConfig dataclass and @retry decorator implementation (186 lines)
- `tests/test_retry.py` - Comprehensive tests for retry logic (425 lines, 28 tests)

## Decisions Made
- Used `random.uniform(0, jitter_factor)` for jitter to allow configurable jitter range
- Delay calculated fresh per attempt (0-indexed), not accumulated from previous delays
- on_retry callback receives 1-indexed attempt number for human-friendly logging
- Default config loaded from get_settings() when no config provided to decorator

## Deviations from Plan
None - plan executed exactly as written.

## Issues Encountered
None - all tasks completed successfully without issues.

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- Retry decorator complete and ready for use in CLI wrappers
- RELY-02 requirement (retry with exponential backoff) satisfied
- Next plans in Phase 2 can use @retry for transient failures
- Claude Code CLI and Gemini CLI integration can wrap calls with retry

---
*Phase: 02-reliability*
*Completed: 2026-01-21*
