---
phase: 04-claude-cli
plan: 01
subsystem: cli-integration
tags: [claude-cli, subprocess, anyio, timeout, error-handling, token-tracking]

# Dependency graph
requires:
  - phase: 01-foundation
    provides: Exception hierarchy (TransientError, PermanentError, GSDTimeoutError)
  - phase: 02-reliability
    provides: Error classification (classify_error)
provides:
  - "ClaudeCLIWrapper for executing Claude Code CLI commands"
  - "ClaudeCLIResponse/ClaudeCLIUsage dataclasses for structured JSON output"
  - "Timeout handling with anyio.fail_after"
  - "Error classification for transient vs permanent CLI errors"
affects: [04-02-prompt-templates, 05-task-routing]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "CLI subprocess execution with anyio.run_process"
    - "Timeout handling with anyio.fail_after"
    - "Error classification on CLI stderr"
    - "Exponential backoff retry for transient errors"

key-files:
  created:
    - src/auto_gsd/claude_cli.py
  modified: []

key-decisions:
  - "Use anyio.fail_after for timeout (consistent with gsd_wrapper.py)"
  - "Integrate with existing error_classifier for transient/permanent classification"
  - "Build command array with -p, --output-format json, --dangerously-skip-permissions"
  - "Parse JSON by finding line starting with { (handles verbose debug output)"

patterns-established:
  - "CLI wrapper pattern: build command array, execute with timeout, classify errors"
  - "execute_with_retry pattern: exponential backoff with retry_after hint support"

# Metrics
duration: 4min
completed: 2026-01-22
---

# Phase 4 Plan 01: Claude Code CLI Wrapper Summary

**ClaudeCLIWrapper with subprocess management, response parsing, and error handling for Claude Code CLI automation**

## Performance

- **Duration:** 4 min
- **Started:** 2026-01-22T01:17:48Z
- **Completed:** 2026-01-22T01:21:07Z
- **Tasks:** 3
- **Files modified:** 1 (created)

## Accomplishments

- Created ClaudeCLIUsage dataclass for token usage tracking (input/output/cache tokens)
- Created ClaudeCLIResponse dataclass for parsing CLI JSON output with to_dict/from_dict/from_json
- Implemented ClaudeCLIWrapper class for executing Claude CLI commands
- Added timeout handling using anyio.fail_after
- Integrated error classification using existing error_classifier module
- Added execute_with_retry method with exponential backoff for transient errors

## Task Commits

Each task was committed atomically:

1. **Task 1: Create ClaudeCLIResponse dataclass** - `af7539d` (feat)
2. **Task 2: Create ClaudeCLIWrapper class** - `226076a` (feat)
3. **Task 3: Add timeout and error handling** - `e723652` (feat)

## Files Created/Modified

- `src/auto_gsd/claude_cli.py` (410 lines) - ClaudeCLIUsage, ClaudeCLIResponse dataclasses, ClaudeCLIWrapper class with execute/execute_with_retry

## Key Implementation Details

### Command Building
```python
cmd = ["claude", "-p", "--output-format", "json"]
cmd.extend(["--model", model])
cmd.extend(["--max-turns", str(max_turns)])
cmd.append("--dangerously-skip-permissions")
cmd.extend(["--allowedTools", ",".join(allowed_tools)])
cmd.append(prompt)
```

### Timeout Handling
```python
with anyio.fail_after(effective_timeout):
    result = await anyio.run_process(cmd, ...)
except TimeoutError:
    raise GSDTimeoutError(...)
```

### Error Classification
```python
if result.returncode != 0:
    error = classify_error(stderr, result.returncode, cmd_str)
    raise error  # TransientError or PermanentError
```

## Decisions Made

| Decision | Rationale |
|----------|-----------|
| Use anyio.fail_after for timeout | Consistent with gsd_wrapper.py pattern, clean timeout handling |
| Integrate with existing error_classifier | Reuse established patterns, consistent error classification |
| Build command as array | Safer than string interpolation, handles spaces in prompts |
| Handle None usage in to_dict | Edge case when usage=None passed to constructor |

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed to_dict() when usage is None**
- **Found during:** Verification (Task 3)
- **Issue:** `to_dict()` crashed with `AttributeError: 'NoneType' object has no attribute 'to_dict'` when usage=None
- **Fix:** Added None check: `self.usage.to_dict() if self.usage else ClaudeCLIUsage().to_dict()`
- **Files modified:** src/auto_gsd/claude_cli.py
- **Committed in:** e723652 (amended Task 3 commit)

---

**Total deviations:** 1 auto-fixed (bug)
**Impact on plan:** Minimal - edge case fix during verification.

## Issues Encountered

None beyond the auto-fixed deviation above.

## User Setup Required

- Claude Code CLI must be installed and configured (`claude` command available)
- Valid Anthropic API key must be configured for Claude CLI

## Next Phase Readiness

- ClaudeCLIWrapper ready for Phase 4 Plan 02 (prompt templates) to use
- Foundation for task routing agents that need to call Claude CLI
- Token usage tracking available for OBS-01 (cost tracking requirement)

---
*Phase: 04-claude-cli*
*Completed: 2026-01-22*
