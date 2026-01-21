# CLI Capabilities Research: Claude Code & Gemini CLI

**Researched:** 2026-01-20
**Domain:** CLI automation for orchestration system
**Confidence:** HIGH (verified with official documentation)

## Executive Summary

Both Claude Code CLI and Gemini CLI support the core requirements for autonomous orchestration, but with different approaches and maturity levels. Claude Code offers more mature JSON output with the Agent SDK providing detailed token tracking. Gemini CLI has native token stats in JSON output but less documented error handling.

**Primary recommendation:** Both CLIs are viable for orchestration. Claude Code is better documented for subprocess automation; Gemini CLI has simpler token tracking in JSON output but less mature error handling documentation.

---

## Requirement Assessment Matrix

| Requirement | Claude Code CLI | Gemini CLI | Verdict |
|-------------|-----------------|------------|---------|
| OBS-01: Token Usage Tracking | FEASIBLE | FEASIBLE | Both support |
| RELY-01: Retry with Backoff | FEASIBLE | PROBLEMATIC | Claude better documented |
| RELY-02: Error Classification | FEASIBLE | PROBLEMATIC | Claude has exit codes |
| COORD-05: Structured Output | FEASIBLE | FEASIBLE | Both have JSON output |
| FOUND-03: Timeout Handling | PROBLEMATIC | FEASIBLE | Gemini has --timeout flag |
| Non-interactive Mode | FEASIBLE | FEASIBLE | Both support -p flag |

---

## Detailed Assessment by Requirement

### OBS-01: Token Usage Tracking

**Claude Code CLI: FEASIBLE**

**Approach 1: Agent SDK (Recommended for programmatic use)**
```typescript
import { query } from "@anthropic-ai/claude-agent-sdk";

const result = await query({
  prompt: "Your task",
  options: {
    onMessage: (message) => {
      if (message.type === 'assistant' && message.usage) {
        console.log(`Usage:`, message.usage);
      }
    }
  }
});

// Final result contains cumulative usage
console.log("Total cost:", result.usage.total_cost_usd);
```

Usage fields available:
- `input_tokens`: Base input tokens processed
- `output_tokens`: Tokens generated in response
- `cache_creation_input_tokens`: Tokens for cache creation
- `cache_read_input_tokens`: Tokens read from cache
- `total_cost_usd`: Total cost in USD (result message only)

**Approach 2: CLI JSON Output with Verbose**
```bash
claude -p --verbose --output-format json "Your task"
```

JSON output includes usage field:
```json
{
  "usage": {
    "input_tokens": 4,
    "cache_creation_input_tokens": 26313,
    "cache_read_input_tokens": 0,
    "output_tokens": ...
  }
}
```

**Approach 3: Post-hoc Analysis via JSONL files**
- Location: `${HOME}/.claude/projects/<project-name>/<conversation-id>.jsonl`
- Tool: `npx ccusage daily --json` for structured token reports

**Confidence:** HIGH - Verified via official Agent SDK documentation

---

**Gemini CLI: FEASIBLE**

**Approach: Native JSON Output with Stats**
```bash
gemini -p "Your task" --output-format json
```

JSON output includes detailed stats:
```json
{
  "response": "...",
  "stats": {
    "models": {
      "gemini-2.5-flash": {
        "api": {
          "totalRequests": 1,
          "totalErrors": 0,
          "totalLatencyMs": 1234
        },
        "tokens": {
          "prompt": 100,
          "candidates": 250,
          "total": 350,
          "cached": 0,
          "thoughts": 50,
          "tool": 25
        }
      }
    },
    "tools": {
      "totalCalls": 3,
      "totalSuccess": 3,
      "totalFail": 0,
      "totalDurationMs": 500
    },
    "files": {
      "totalLinesAdded": 10,
      "totalLinesRemoved": 5
    }
  }
}
```

Token fields available:
- `prompt`: Input tokens consumed
- `candidates`: Response tokens generated
- `total`: Combined token count
- `cached`: Tokens from cache
- `thoughts`: Internal reasoning tokens (for thinking models)
- `tool`: Tool-related tokens

**Confidence:** HIGH - Verified via official Gemini CLI headless documentation

---

### RELY-01: Retry with Backoff

**Claude Code CLI: FEASIBLE**

Rate limit errors return HTTP 429 with `Retry-After` header:
- Error message: "Rate limit exceeded"
- CLI exit code: 1 (general failure)
- Error type detectable via stderr

Detection approach:
```python
# ClaudeCode SDK error types
{:error, {:claude_error, "Rate limit exceeded"}}  # Rate limiting
{:error, :timeout}                                  # Query timed out
{:error, {:cli_exit, exit_code}}                   # CLI crashed/failed
```

Implementation pattern:
```bash
# Check stderr for rate limit message
output=$(claude -p "task" 2>&1)
if echo "$output" | grep -q "Rate limit exceeded"; then
    # Extract retry-after if available, else exponential backoff
    sleep $((2 ** retry_count))
fi
```

**Known issue:** Claude Code's internal retry logic can fire multiple immediate retries without backoff, causing cascading 429s. External orchestration should implement its own backoff.

**Confidence:** MEDIUM - Error types documented in SDK, but CLI exit codes not fully enumerated

---

**Gemini CLI: PROBLEMATIC**

Rate limit appears as HTTP 429 error:
- Error message: "Rate Limit Exceeded" or "Quota exceeded for quota metric"
- CLI behavior: Can get stuck in infinite rate limit loop
- Known bug: Sometimes fails to switch to fallback model

Detection is possible but less documented:
```json
{
  "error": {
    "type": "ApiError",
    "message": "Rate Limit Exceeded",
    "code": 429
  }
}
```

**Known issues:**
- Rate limit handling can cause permanent CLI lockup
- Automatic model fallback sometimes fails
- No documented `Retry-After` header support

**Confidence:** LOW - Rate limit handling has documented bugs, exit codes not enumerated

---

### RELY-02: Error Classification

**Claude Code CLI: FEASIBLE**

Exit code system:
- **Exit 0**: Success
- **Exit 1**: General failure (rate limit, API error, budget exceeded)
- **Exit 2**: Blocking error (hooks - stderr used as error message)
- **Other codes**: Non-blocking errors (execution continues)

Error types identifiable:
```python
# Transient (RETRY)
"Rate limit exceeded"        # 429 - retry with backoff
"timeout"                    # Retry after delay
"Model overloaded"           # Use fallback model

# Permanent (FAIL)
"CLI not found"              # Installation issue
"Invalid API key"            # Configuration issue
"Budget exceeded"            # Budget limit reached
"Turn limit exceeded"        # Max turns reached
```

Built-in fallback support:
```bash
claude -p --fallback-model sonnet "task"  # Auto-fallback when model overloaded
```

**Confidence:** MEDIUM - Hook exit codes well documented; CLI exit codes less so

---

**Gemini CLI: PROBLEMATIC**

Error object structure:
```json
{
  "error": {
    "type": "ApiError",
    "message": "...",
    "code": 429  // Optional numeric code
  }
}
```

Known error types (not exhaustive):
- `ApiError` with code 429: Rate limit
- `EADDRINUSE`: Port already in use (MCP)
- `MODULE_NOT_FOUND`: Import errors
- `Permission denied`: Sandbox restrictions

**Issue:** Exit codes mentioned as "consistent" but not documented with specific values.

**Confidence:** LOW - Error catalog not documented; exit codes not enumerated

---

### COORD-05: Structured Output (JSON)

**Claude Code CLI: FEASIBLE**

Three output format options:
```bash
# Plain JSON (recommended for automation)
claude -p "task" --output-format json

# Streaming JSON (for real-time processing)
claude -p "task" --output-format stream-json

# JSON with schema validation
claude -p "task" --output-format json --json-schema '{"type":"object",...}'
```

JSON wrapper structure:
```json
{
  "messages": [...],
  "result": {
    "content": [{"type": "text", "text": "..."}],
    "structured_output": {...}  // When using --json-schema
  }
}
```

**Note:** Schema validation not guaranteed 100% - requires application-level validation.

**Confidence:** HIGH - Verified via official CLI reference

---

**Gemini CLI: FEASIBLE**

Three output modes:
```bash
# Plain JSON
gemini -p "task" --output-format json

# Streaming JSON (NDJSON)
gemini -p "task" --output-format stream-json

# Text (default)
gemini -p "task"
```

JSON structure:
```json
{
  "response": "AI-generated content",
  "stats": {...},  // Token usage, tool stats
  "error": {...}   // Only on failure
}
```

**Known issue:** In `--output-format json` mode, CLI exits on any tool error (even non-fatal LLM mistakes with tool args).

**Confidence:** HIGH - Verified via official headless documentation

---

### FOUND-03: Timeout Handling

**Claude Code CLI: PROBLEMATIC**

No native `--timeout` flag documented.

Available controls:
```bash
# Budget limit (indirect timeout via cost)
claude -p --max-budget-usd 5.00 "task"

# Turn limit (indirect timeout via iterations)
claude -p --max-turns 3 "task"
```

**Workaround:** Use process-level timeout:
```bash
timeout 300 claude -p "task"  # 5-minute timeout
```

Or in orchestration code:
```python
import subprocess
result = subprocess.run(
    ["claude", "-p", "task"],
    timeout=300,  # seconds
    capture_output=True
)
```

**Confidence:** HIGH - No timeout flag found in official docs; process-level timeout recommended

---

**Gemini CLI: FEASIBLE**

Native timeout support:
```bash
gemini chat --timeout 30  # 30-second timeout
```

**Known issue:** MCP server timeout configuration may not be respected (10-minute config defaults to 1-minute).

**Confidence:** MEDIUM - Flag exists but has known bugs with MCP

---

### Non-interactive Mode

**Claude Code CLI: FEASIBLE**

Print mode (`-p` or `--print`) runs non-interactively:
```bash
# Basic non-interactive
claude -p "task"

# With all automation flags
claude -p \
  --output-format json \
  --max-turns 5 \
  --max-budget-usd 1.00 \
  --allowedTools "Read,Grep,Glob" \
  --no-session-persistence \
  "task"
```

Stdin piping supported:
```bash
cat file.txt | claude -p "analyze this"
```

Permission handling for automation:
```bash
# Skip all permission prompts (use only in trusted environments!)
claude -p --dangerously-skip-permissions "task"

# Or use MCP tool for permission prompts
claude -p --permission-prompt-tool mcp_auth_tool "task"
```

**Confidence:** HIGH - Well documented in official CLI reference

---

**Gemini CLI: FEASIBLE**

Headless mode with `-p` flag:
```bash
# Basic non-interactive
gemini -p "task"

# With automation flags
gemini -p \
  --output-format json \
  "task"
```

YOLO mode for full automation (auto-accepts all tool calls):
```bash
gemini -p --yolo "task"
# or
gemini -y -p "task"
```

Stdin piping supported:
```bash
git diff --cached | gemini -p "write commit message"
```

**Confidence:** HIGH - Well documented in official headless documentation

---

## Implementation Recommendations

### For Token Tracking (OBS-01)

**Recommended approach:**

1. **Gemini CLI:** Parse `stats.models[*].tokens` from JSON output - native support, no extra tools needed.

2. **Claude Code CLI:**
   - Option A: Use Agent SDK for programmatic access with `result.usage.total_cost_usd`
   - Option B: Parse `--verbose --output-format json` output for `usage` field
   - Option C: Post-hoc analysis via `ccusage` tool on JSONL files

### For Retry Logic (RELY-01)

**Recommended implementation:**

```python
def execute_with_retry(cli_command, max_retries=5):
    for attempt in range(max_retries):
        result = subprocess.run(cli_command, capture_output=True, text=True)

        stderr = result.stderr.lower()

        # Transient errors - retry
        if "rate limit" in stderr or result.returncode == 429:
            wait_time = 2 ** attempt  # Exponential backoff
            time.sleep(wait_time)
            continue

        if "timeout" in stderr or "overloaded" in stderr:
            time.sleep(5)
            continue

        # Success or permanent failure
        return result

    raise Exception("Max retries exceeded")
```

### For Error Classification (RELY-02)

**Recommended error categories:**

```python
TRANSIENT_ERRORS = [
    "rate limit",
    "429",
    "timeout",
    "overloaded",
    "503",
    "temporary",
]

PERMANENT_ERRORS = [
    "invalid api key",
    "not found",
    "permission denied",
    "budget exceeded",
    "turn limit exceeded",
    "authentication",
]

def classify_error(stderr, exit_code):
    stderr_lower = stderr.lower()

    for pattern in TRANSIENT_ERRORS:
        if pattern in stderr_lower:
            return "TRANSIENT"

    for pattern in PERMANENT_ERRORS:
        if pattern in stderr_lower:
            return "PERMANENT"

    # Unknown errors default to transient (safer for retry)
    return "TRANSIENT" if exit_code != 0 else "SUCCESS"
```

### For Structured Output (COORD-05)

**Recommended wrapper:**

```python
import json
import subprocess

def query_claude(prompt):
    result = subprocess.run(
        ["claude", "-p", "--output-format", "json", prompt],
        capture_output=True,
        text=True
    )
    if result.returncode == 0:
        data = json.loads(result.stdout)
        return {
            "success": True,
            "content": data.get("result", {}).get("content", []),
            "messages": data.get("messages", []),
        }
    return {"success": False, "error": result.stderr}

def query_gemini(prompt):
    result = subprocess.run(
        ["gemini", "-p", "--output-format", "json", prompt],
        capture_output=True,
        text=True
    )
    if result.returncode == 0:
        data = json.loads(result.stdout)
        return {
            "success": True,
            "response": data.get("response"),
            "stats": data.get("stats"),
            "error": data.get("error"),
        }
    return {"success": False, "error": result.stderr}
```

### For Timeout Handling (FOUND-03)

**Recommended approach:**

```python
import subprocess
import signal

def query_with_timeout(cli_command, timeout_seconds=300):
    try:
        result = subprocess.run(
            cli_command,
            capture_output=True,
            text=True,
            timeout=timeout_seconds
        )
        return result
    except subprocess.TimeoutExpired:
        return None  # Handle timeout in caller
```

For Gemini CLI, can also use native flag:
```bash
gemini -p --timeout 300 "task"
```

---

## Gaps and Limitations

### Claude Code CLI

1. **No native timeout flag** - Must use process-level timeout
2. **Exit codes not fully documented** - Only hook exit codes (0, 2, other) are specified
3. **Debug output goes to stdout not stderr** - Bug reported (#4859)
4. **Verbose with print requires JSON** - `--verbose --print` only works with `--json`
5. **Rate limit retry behavior** - Internal retries can cascade; external backoff recommended

### Gemini CLI

1. **Exit codes not documented** - Mentioned but not enumerated
2. **Rate limit handling bugs** - Can cause CLI lockup
3. **Tool errors exit in JSON mode** - Non-fatal tool errors cause CLI to exit
4. **Timeout flag bugs** - MCP timeout configuration may not be respected
5. **No documented Retry-After support** - Must implement own backoff timing

---

## Sources

### Primary (HIGH confidence)
- [Claude Code CLI Reference](https://code.claude.com/docs/en/cli-reference) - Official documentation
- [Claude Agent SDK Cost Tracking](https://platform.claude.com/docs/en/agent-sdk/cost-tracking) - Token usage details
- [Gemini CLI Headless Mode](https://google-gemini.github.io/gemini-cli/docs/cli/headless.html) - JSON output structure
- [Gemini CLI GitHub](https://github.com/google-gemini/gemini-cli) - Official repository

### Secondary (MEDIUM confidence)
- [Claude Code Hooks Reference](https://code.claude.com/docs/en/hooks) - Exit code documentation
- [Gemini CLI Commands](https://google-gemini.github.io/gemini-cli/docs/cli/commands.html) - Command reference

### Issues Referenced (for known bugs)
- [Claude Code #4859](https://github.com/anthropics/claude-code/issues/4859) - Debug output to stdout
- [Claude Code #19060](https://github.com/anthropics/claude-code/issues/19060) - CLI freeze on rate limit
- [Gemini CLI #1626](https://github.com/google-gemini/gemini-cli/issues/1626) - Rate limit lockup
- [Gemini CLI #9281](https://github.com/google-gemini/gemini-cli/issues/9281) - JSON mode exits on tool errors

---

## Metadata

**Confidence breakdown:**
- Token tracking: HIGH - Official SDK and docs verified
- Error handling: MEDIUM - Some behaviors documented, exit codes incomplete
- JSON output: HIGH - Both CLIs well documented
- Timeout: MEDIUM - Claude lacks native flag; Gemini has bugs
- Non-interactive: HIGH - Both well documented

**Research date:** 2026-01-20
**Valid until:** ~2026-02-20 (both CLIs actively developed, may change)
