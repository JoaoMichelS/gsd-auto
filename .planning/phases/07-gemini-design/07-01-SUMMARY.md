---
phase: 07-gemini-design
plan: 01
subsystem: llm-integration
tags: [gemini, cli, subprocess, anyio, timeout, json-parsing]

# Dependency graph
requires:
  - phase: 04-claude-cli
    provides: ClaudeCLIWrapper pattern to mirror
  - phase: 02-reliability
    provides: error_classifier, retry decorator patterns
provides:
  - GeminiCLIWrapper class for Gemini CLI subprocess execution
  - GeminiCLIUsage dataclass with from_stats() parser
  - GeminiCLIResponse dataclass with from_json() parser
  - Process-level timeout using anyio.fail_after
  - Error classification for Gemini CLI errors
affects: [07-02 design-agent, 07-03 design-spec, multi-llm orchestration]

# Tech tracking
tech-stack:
  added: []  # No new dependencies, uses existing anyio
  patterns:
    - Gemini CLI wrapper mirroring ClaudeCLIWrapper structure
    - Process-level timeout (anyio.fail_after) not CLI flags
    - --yolo flag for automation (auto-approve tools)
    - Gemini JSON parsing (response/stats/error fields)

key-files:
  created:
    - src/auto_gsd/gemini_cli.py
    - tests/test_gemini_cli.py
  modified: []

key-decisions:
  - "Use anyio.fail_after for process timeout (Gemini's --timeout has bugs)"
  - "Mirror ClaudeCLIWrapper interface for consistency"
  - "--yolo flag required for automation (avoids tool approval prompts)"
  - "Parse stats.models[model].tokens for usage tracking"

patterns-established:
  - "GeminiCLIWrapper: Same interface as ClaudeCLIWrapper, different JSON parsing"
  - "from_stats() classmethod for nested Gemini token structure"
  - "Check response.error field (Gemini returns errors in JSON body)"

# Metrics
duration: 4min
completed: 2026-01-22
---

# Phase 7 Plan 1: Gemini CLI Wrapper Summary

**GeminiCLIWrapper mirroring ClaudeCLIWrapper with Gemini-specific JSON parsing, process-level timeout, and --yolo flag for automation**

## Performance

- **Duration:** 4 min
- **Started:** 2026-01-22T12:10:52Z
- **Completed:** 2026-01-22T12:14:51Z
- **Tasks:** 2
- **Files created:** 2

## Accomplishments
- GeminiCLIWrapper class with execute() and execute_with_retry() methods
- GeminiCLIUsage dataclass parsing Gemini's stats.models[model].tokens structure
- GeminiCLIResponse dataclass handling response/stats/error JSON fields
- 46 comprehensive tests covering all edge cases

## Task Commits

Each task was committed atomically:

1. **Task 1: Create GeminiCLIWrapper with response/usage dataclasses** - `ffb5baf` (feat)
2. **Task 2: Add comprehensive tests for Gemini CLI wrapper** - `97c869b` (test)

## Files Created/Modified

### Created
- `src/auto_gsd/gemini_cli.py` (477 lines) - GeminiCLIWrapper, GeminiCLIUsage, GeminiCLIResponse
- `tests/test_gemini_cli.py` (727 lines) - 46 tests for wrapper functionality

### Key Exports
- `GeminiCLIWrapper` - Main wrapper class for Gemini CLI execution
- `GeminiCLIResponse` - Structured response with content, usage, raw, error fields
- `GeminiCLIUsage` - Token usage with prompt_tokens, candidates_tokens, total_tokens, cached_tokens

## Decisions Made

| Decision | Rationale |
|----------|-----------|
| Use anyio.fail_after for timeout | Gemini's --timeout flag has documented bugs with MCP servers |
| Mirror ClaudeCLIWrapper interface | Consistency enables code reuse and familiar maintenance |
| --yolo flag always in automation | Without it, CLI prompts for tool approval and blocks subprocess |
| Parse stats.models[model].tokens | Gemini nests token counts differently than Claude |
| Check response.error field | Gemini returns some errors in JSON body even with exit code 0 |

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

1. **Test mock recursion** - Initial test mock for `anyio.sleep` caused recursion when using lambda that called `anyio.sleep(0)`. Fixed by using proper async function mock.

## Key Implementation Details

### Command Building
```python
cmd = ["gemini", "-p", "--output-format", "json"]
cmd.extend(["--model", self._model])
cmd.append("--yolo")  # Required for automation
cmd.append(prompt)
```

### Gemini vs Claude JSON Structure

| Aspect | Claude | Gemini |
|--------|--------|--------|
| Content field | result.content[0].text | response |
| Token fields | input_tokens, output_tokens | prompt_tokens, candidates_tokens |
| Stats path | usage | stats.models[model].tokens |
| Error handling | stderr only | stderr AND response.error |
| Auto-approve flag | --dangerously-skip-permissions | --yolo |

### Timeout Handling
Uses `anyio.fail_after` for process-level timeout, NOT Gemini's `--timeout` flag which has bugs with MCP servers.

## Next Phase Readiness

- GeminiCLIWrapper ready for Design Agent integration (07-02)
- Interface matches ClaudeCLIWrapper for easy multi-LLM orchestration
- Error classification uses existing error_classifier.py patterns
- No blockers identified

---
*Phase: 07-gemini-design*
*Plan: 01*
*Completed: 2026-01-22*
