---
phase: 02-reliability
plan: 02
subsystem: error-handling
tags: [error-classification, cli, retry, pattern-matching]
depends_on:
  requires: [01-01]
  provides: [error-classifier, cli-error-classification]
  affects: [02-03]
tech_stack:
  added: []
  patterns: [dataclass-pattern, factory-default, singleton-default]
key_files:
  created:
    - src/auto_gsd/error_classifier.py
    - tests/test_error_classifier.py
  modified: []
decisions:
  - id: D02-02-01
    decision: "Permanent patterns checked first (fail fast safer than over-retry)"
  - id: D02-02-02
    decision: "Unknown errors default to TransientError (retry safer than giving up)"
  - id: D02-02-03
    decision: "retry_after hints: 60s for rate limits, 30s for overload"
metrics:
  duration: 2m
  completed: 2026-01-21
---

# Phase 02 Plan 02: Error Classifier Summary

**One-liner:** Pattern-matching error classifier for CLI stderr that maps rate limits/timeouts to TransientError and auth/permission errors to PermanentError with retry_after hints.

## What Was Built

### Error Classification Module
Created `src/auto_gsd/error_classifier.py` (280 lines) with:

1. **ErrorPattern dataclass** - Pattern definition with regex, error class, and optional retry_after hint
2. **ErrorClassifier class** - Main classifier with configurable transient/permanent patterns
3. **classify_error() function** - Convenience function using default classifier
4. **is_transient_error() helper** - Quick boolean check for retry decisions

### Pattern Coverage

**Transient Patterns (should retry):**
- Rate limits: `rate limit`, `429`, `too many requests`
- Timeouts: `timeout`, `timed out`
- Server issues: `overloaded`, `503`, `service unavailable`
- Network: `connection refused/reset/failed`, `network error/unreachable`
- Temporary: `temporary failure`, `try again later`

**Permanent Patterns (fail fast):**
- Authentication: `invalid api key`, `401`, `unauthorized`, `not authenticated`
- Permission: `permission denied`, `403`, `access denied`
- Budget: `budget exceeded`, `quota exceeded`
- Invalid: `400 bad request`, `invalid request/input/parameter`
- Not found: `404`, `not found`

### Test Suite
Created `tests/test_error_classifier.py` (244 lines) with 32 tests covering:
- All transient pattern classifications
- All permanent pattern classifications
- retry_after hint extraction
- Default behavior (unknown -> transient)
- CLI-specific patterns (Claude Code, Gemini CLI)
- Error details capture (exit_code, command)
- Custom pattern configuration

## API Usage

```python
from auto_gsd.error_classifier import classify_error, is_transient_error
from auto_gsd.exceptions import TransientError

# Classify CLI error
error = classify_error(stderr, exit_code=1, command="claude -p 'test'")

# Check if retryable
if isinstance(error, TransientError):
    if error.retry_after:
        time.sleep(error.retry_after)
    # Retry the operation

# Quick check
if is_transient_error(stderr):
    retry()
```

## Decisions Made

| ID | Decision | Rationale |
|----|----------|-----------|
| D02-02-01 | Check permanent patterns first | Fail fast is safer when ambiguous - better to stop than retry auth errors |
| D02-02-02 | Default unknown to TransientError | Retry is safer than giving up - let the retry decorator exhaust attempts |
| D02-02-03 | Hardcoded retry_after hints | 60s for rate limits, 30s for overload - reasonable defaults without parsing headers |

## Commits

| Hash | Type | Description |
|------|------|-------------|
| 2edd047 | feat | Add error classifier for CLI stderr patterns |
| 0d3e255 | test | Add comprehensive error classifier tests |

## Verification Results

- [x] `python -c "from auto_gsd.error_classifier import classify_error, ErrorClassifier"` works
- [x] `pytest tests/test_error_classifier.py -v` - 32 tests passed
- [x] Rate limits -> RateLimitError (transient)
- [x] Auth errors -> AuthenticationError (permanent)
- [x] Unknown errors -> TransientError (default)
- [x] retry_after hints included for rate limits (60.0s)

## Deviations from Plan

None - plan executed exactly as written.

## Next Phase Readiness

**Ready for 02-03:** The retry decorator can now use `classify_error()` to:
1. Determine if errors are transient (retry) or permanent (fail fast)
2. Get retry_after hints for rate-limited operations
3. Capture exit_code and command in error details for debugging

**Integration point:** 02-03 will import `classify_error` to classify subprocess errors before retry decisions.
