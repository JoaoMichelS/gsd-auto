# Roadmap: Auto-GSD v1

**Created:** 2026-01-20
**Milestone:** v1 — Autonomous execution with quality gates
**Phases:** 8
**Requirements Coverage:** 24/24 (100%)

## Overview

Transform JS GSD from human-assisted CLI into autonomous multi-agent system. Python orchestration layer wraps existing JS GSD, coordinating multiple LLMs via CLI subprocess (Claude Code for routing/QA, Gemini CLI for design reasoning).

```
┌─────────────────────────────────────────────────────────────────┐
│                         PHASE FLOW                              │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  P1: Foundation ──► P2: Reliability ──► P3: JS GSD Integration  │
│         │                                       │               │
│         └──────────────────┬────────────────────┘               │
│                            ▼                                    │
│                   P4: Claude Code CLI                           │
│                            │                                    │
│                            ▼                                    │
│            P5: Task Routing & Orchestration                     │
│                            │                                    │
│                            ▼                                    │
│              P6: QA Agent & Feedback Loops                      │
│                            │                                    │
│                            ▼                                    │
│               P7: Gemini CLI & Design Agent                     │
│                            │                                    │
│                            ▼                                    │
│             P8: Docker Sandbox & Observability                  │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## CLI Implementation Notes

> **Important:** This project uses CLI tools (Claude Code, Gemini CLI) instead of SDKs.
> Research identified specific implementation patterns required for each requirement.
> See `.planning/research/CLI-CAPABILITIES-RESEARCH.md` for full details.

### Key Constraints

| Constraint | Impact | Mitigation |
|------------|--------|------------|
| Claude Code has no `--timeout` flag | FOUND-03 | Use `subprocess.run(..., timeout=N)` |
| Both CLIs have rate limit bugs | RELY-01 | Implement external exponential backoff |
| Exit codes not fully documented | RELY-02 | Pattern match stderr for error classification |
| Token usage via JSON output only | OBS-01 | Parse `--output-format json` response |

### CLI Command Patterns

**Claude Code CLI:**
```bash
claude -p \
  --output-format json \
  --max-turns 10 \
  --dangerously-skip-permissions \
  "prompt here"
```

**Gemini CLI:**
```bash
gemini -p \
  --output-format json \
  --yolo \
  --timeout 300 \
  "prompt here"
```

### Known Bugs to Handle

| CLI | Bug | Workaround |
|-----|-----|------------|
| Claude Code | Rate limit can cause internal retry storm | External backoff, kill process after N retries |
| Claude Code | `--verbose` debug goes to stdout not stderr | Parse JSON only, ignore debug lines |
| Gemini CLI | Rate limit can cause permanent lockup | Process-level timeout + kill + restart |
| Gemini CLI | Tool errors exit in JSON mode | Catch and retry non-fatal tool errors |

---

## Phase 1: Foundation & Configuration

**Goal:** Establish Python project structure with production-ready configuration and logging infrastructure.

**Requirements:**
| ID | Description | Acceptance Criteria |
|----|-------------|---------------------|
| FOUND-01 | Config loading from env vars and files | Config loads from `.env`, `config.json`, and environment variables with proper precedence |
| FOUND-02 | Structured JSON logs with correlation IDs | All log entries are JSON with timestamp, level, correlation_id, and context |
| FOUND-03 | Configurable timeouts with defaults | All external calls have timeout config; defaults are documented |

**Deliverables:**
- Python project with `pyproject.toml`, `src/` layout
- Configuration module with pydantic validation
- Structured logging with correlation ID propagation
- Base exception hierarchy

**CLI Implementation Note (FOUND-03):**
> Claude Code CLI has no native `--timeout` flag. Timeout must be implemented at
> subprocess level using `subprocess.run(..., timeout=N)`. Config should include
> `cli_timeout_seconds` with default of 300s (5 min).

**Success Criteria:**
- [ ] `pytest` passes with >80% coverage on config/logging modules
- [ ] Config loads from all sources with correct precedence
- [ ] Logs are valid JSON and include correlation IDs
- [ ] Default timeouts are documented in config schema

---

## Phase 2: Core Reliability

**Goal:** Implement retry logic, error handling, and state persistence that survives process restarts.

**Requirements:**
| ID | Description | Acceptance Criteria |
|----|-------------|---------------------|
| RELY-01 | Retry with exponential backoff + jitter | Failed LLM calls retry with 2^n * (1 + random) delay |
| RELY-02 | Error classification (transient vs permanent) | System distinguishes retryable errors from fatal ones |
| RELY-03 | State persistence to files | Agent state serializes to JSON files, survives restarts |
| RELY-04 | Checkpointing and rollback | Key state transitions create checkpoints; failures can rollback |

**Deliverables:**
- Retry decorator with configurable backoff strategy
- Error classification hierarchy (TransientError, PermanentError)
- State manager with file-based persistence
- Checkpoint/rollback mechanism

**CLI Implementation Notes:**

> **RELY-01 (Retry):** Both CLIs have known rate limit bugs that can cause lockups.
> Must implement external backoff in orchestration layer, not rely on CLI internals.
> Pattern: `2^attempt * (1 + random(0, 0.1))` with max 64s delay.
> Kill and restart CLI process if no response after timeout.

> **RELY-02 (Error Classification):** CLI exit codes are not fully documented.
> Use stderr pattern matching instead:
> - Transient: "rate limit", "429", "timeout", "overloaded", "503"
> - Permanent: "invalid api key", "permission denied", "budget exceeded"

**Success Criteria:**
- [ ] Retry logic handles rate limits with proper backoff
- [ ] Transient errors trigger retry; permanent errors fail fast
- [ ] State survives simulated process kill and restart
- [ ] Rollback restores previous checkpoint state

---

## Phase 3: JS GSD Integration

**Goal:** Establish Python-Node.js IPC to wrap existing JS GSD system.

**Requirements:**
| ID | Description | Acceptance Criteria |
|----|-------------|---------------------|
| GSD-01 | Python-Node.js subprocess communication | Python can spawn and communicate with Node.js process |
| GSD-02 | JSON messages over stdin/stdout | Messages are newline-delimited JSON with proper encoding |
| GSD-03 | Execute GSD tasks and capture results | Can send task to GSD and receive success/failure response |

**Deliverables:**
- GSD subprocess wrapper class
- JSON message protocol (request/response types)
- Async communication handler
- Integration test with actual JS GSD

**Success Criteria:**
- [ ] Subprocess spawns and maintains connection
- [ ] JSON messages round-trip correctly
- [ ] Can execute a simple GSD task end-to-end
- [ ] Handles GSD process crashes gracefully

---

## Phase 4: Claude Code CLI Integration

**Goal:** Spawn Claude Code CLI subprocess for task routing and QA operations.

**Requirements:**
| ID | Description | Acceptance Criteria |
|----|-------------|---------------------|
| LLM-01 | Claude Code CLI subprocess | System spawns `claude` CLI and captures output |

**Deliverables:**
- Claude Code subprocess wrapper
- Prompt template system for CLI input
- Response parser for CLI output
- Rate limiting and error handling

**CLI Implementation Notes:**

> **Command pattern:**
> ```bash
> claude -p --output-format json --max-turns 10 --dangerously-skip-permissions "prompt"
> ```

> **Key flags:**
> - `-p` (print mode): Non-interactive, required for subprocess
> - `--output-format json`: Structured output with `messages`, `result`, `usage`
> - `--max-turns N`: Limit iterations to prevent runaway
> - `--dangerously-skip-permissions`: Auto-approve tool calls (trusted environment only)
> - `--allowedTools "Read,Grep,Glob"`: Restrict available tools

> **JSON response structure:**
> ```json
> {
>   "messages": [...],
>   "result": {"content": [{"type": "text", "text": "..."}]},
>   "usage": {"input_tokens": N, "output_tokens": N}
> }
> ```

> **Known issue:** `--verbose` debug output goes to stdout, not stderr.
> Parse JSON carefully, ignoring non-JSON lines.

**Success Criteria:**
- [ ] Claude Code CLI spawns successfully
- [ ] Can send prompts and receive responses
- [ ] Handles CLI errors and timeouts gracefully
- [ ] Response parsing extracts structured data

---

## Phase 5: Task Routing & Orchestration

**Goal:** Implement task queue, intelligent routing, and orchestrator lifecycle management.

**Requirements:**
| ID | Description | Acceptance Criteria |
|----|-------------|---------------------|
| COORD-01 | Task queue with FIFO + priority | Tasks queue with HIGH/NORMAL/LOW priority support |
| COORD-05 | Task Router classifies tasks | Haiku (via Claude CLI) classifies task type and routes |
| COORD-06 | Orchestrator manages agent lifecycle | Orchestrator coordinates agents and parallel execution |
| COORD-07 | All decisions and state changes traced | Complete audit trail of agent decisions and tool calls |

**Deliverables:**
- Priority task queue implementation
- Task Router with classification prompts
- Orchestrator state machine (IDLE → CLASSIFYING → DESIGNING → CODING → TESTING → EVALUATING → COMPLETE/ESCALATING)
- Tracing infrastructure with span tracking

**Success Criteria:**
- [ ] Tasks process in priority order
- [ ] Router correctly classifies UI vs backend vs general tasks
- [ ] Orchestrator manages state transitions correctly
- [ ] All decisions have traceable correlation IDs

---

## Phase 6: QA Agent & Feedback Loops

**Goal:** Implement QA validation, feedback loops, and human escalation mechanism.

**Requirements:**
| ID | Description | Acceptance Criteria |
|----|-------------|---------------------|
| COORD-02 | Human escalation after N failures | System escalates after configurable consecutive failures |
| COORD-03 | Input/output validation gates | Each agent handoff validates data format and content |
| COORD-04 | QA feedback loops to Coder | QA failures route back to Coder with fix instructions |

**Deliverables:**
- QA Agent implementation (uses Claude Code CLI)
- Validation gate framework
- Feedback loop mechanism (QA → Coder → retry)
- Human escalation handler

**Success Criteria:**
- [ ] Escalation triggers after N failures (configurable)
- [ ] Invalid handoffs are rejected with clear errors
- [ ] QA failures automatically loop back to Coder
- [ ] Escalation produces actionable human notification

---

## Phase 7: Gemini CLI & Design Agent

**Goal:** Integrate Gemini CLI for Design Agent to handle UI/UX tasks with visual reasoning.

**Requirements:**
| ID | Description | Acceptance Criteria |
|----|-------------|---------------------|
| LLM-02 | Gemini CLI subprocess | System spawns `gemini` CLI for design reasoning |
| LLM-03 | Design Agent produces design_specs.md | UI/UX tasks output structured design specifications |
| LLM-04 | Coder Agent follows design_specs.md | Implementation references and follows design specs |

**Deliverables:**
- Gemini CLI subprocess wrapper
- Design Agent implementation
- Design spec template and generator
- Coder Agent integration with design specs

**CLI Implementation Notes:**

> **Command pattern:**
> ```bash
> gemini -p --output-format json --yolo --timeout 300 "prompt"
> ```

> **Key flags:**
> - `-p` (print mode): Non-interactive, required for subprocess
> - `--output-format json`: Structured output with `response`, `stats`, `error`
> - `--yolo` / `-y`: Auto-approve all tool calls (full automation)
> - `--timeout N`: Native timeout in seconds (use as backup, has bugs)

> **JSON response structure:**
> ```json
> {
>   "response": "AI-generated content",
>   "stats": {
>     "models": {"gemini-2.5-flash": {"tokens": {"prompt": N, "candidates": N, "total": N}}}
>   },
>   "error": null
> }
> ```

> **Known issues:**
> - Rate limit can cause permanent lockup (use process-level timeout as failsafe)
> - Tool errors in JSON mode cause CLI to exit (wrap and retry)

**Success Criteria:**
- [ ] Gemini CLI spawns and responds
- [ ] Design Agent produces valid design_specs.md for UI tasks
- [ ] Coder Agent references specs during implementation
- [ ] Design-to-code pipeline works end-to-end

---

## Phase 8: Docker Sandbox & Observability

**Goal:** Implement sandboxed test execution and production observability metrics.

**Requirements:**
| ID | Description | Acceptance Criteria |
|----|-------------|---------------------|
| SAFE-01 | Docker containers for test execution | All tests run in isolated containers, never on host |
| SAFE-02 | Container resource limits | Memory, CPU, and execution time limits enforced |
| OBS-01 | Latency, error rates, token usage tracking | Per-agent metrics logged and queryable |

**Deliverables:**
- Docker sandbox manager
- Container configuration with resource limits
- Metrics collector (latency, errors, token usage)
- Observability dashboard data exports

**CLI Implementation Note (OBS-01 - Token Tracking):**

> **Claude Code:** Parse `usage` field from JSON output:
> ```json
> {"usage": {"input_tokens": N, "output_tokens": N, "cache_creation_input_tokens": N}}
> ```

> **Gemini CLI:** Parse `stats.models[*].tokens` from JSON output:
> ```json
> {"stats": {"models": {"gemini-2.5-flash": {"tokens": {"prompt": N, "candidates": N, "total": N}}}}}
> ```

> Both CLIs provide token data in `--output-format json` response.
> No additional tools or API calls needed.

**Success Criteria:**
- [ ] Tests execute only inside Docker containers
- [ ] Containers enforce memory/CPU/time limits
- [ ] Metrics capture latency per operation
- [ ] Token usage tracked per agent and task

---

## Requirement Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| FOUND-01 | Phase 1 | Pending |
| FOUND-02 | Phase 1 | Pending |
| FOUND-03 | Phase 1 | Pending |
| RELY-01 | Phase 2 | Pending |
| RELY-02 | Phase 2 | Pending |
| RELY-03 | Phase 2 | Pending |
| RELY-04 | Phase 2 | Pending |
| GSD-01 | Phase 3 | Pending |
| GSD-02 | Phase 3 | Pending |
| GSD-03 | Phase 3 | Pending |
| LLM-01 | Phase 4 | Pending |
| COORD-01 | Phase 5 | Pending |
| COORD-05 | Phase 5 | Pending |
| COORD-06 | Phase 5 | Pending |
| COORD-07 | Phase 5 | Pending |
| COORD-02 | Phase 6 | Pending |
| COORD-03 | Phase 6 | Pending |
| COORD-04 | Phase 6 | Pending |
| LLM-02 | Phase 7 | Pending |
| LLM-03 | Phase 7 | Pending |
| LLM-04 | Phase 7 | Pending |
| SAFE-01 | Phase 8 | Pending |
| SAFE-02 | Phase 8 | Pending |
| OBS-01 | Phase 8 | Pending |

**Coverage:** 24/24 requirements mapped (100%)

---

## Phase Dependencies

```
Phase 1 (Foundation) ─────────────────────────────────────────►
          │
          ▼
Phase 2 (Reliability) ────────────────────────────────────────►
          │
          ▼
Phase 3 (JS GSD) ─────────────────────────────────────────────►
          │
          ▼
Phase 4 (Claude CLI) ─────────────────────────────────────────►
          │
          ▼
Phase 5 (Routing & Orchestration) ────────────────────────────►
          │
          ▼
Phase 6 (QA & Feedback) ──────────────────────────────────────►
          │
          ▼
Phase 7 (Gemini & Design) ────────────────────────────────────►
          │
          ▼
Phase 8 (Docker & Observability) ─────────────────────────────►
```

All phases are sequential. Each depends on the previous phase completing.

---
*Roadmap created: 2026-01-20*
*Last updated: 2026-01-20 — Added CLI implementation notes after capabilities research*
