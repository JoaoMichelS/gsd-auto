# Requirements: Auto-GSD

**Defined:** 2026-01-20
**Core Value:** Autonomous execution with quality gates — run unattended through entire phases, only interrupting humans when genuinely stuck.

## v1 Requirements

Requirements for initial release. Each maps to roadmap phases.

### Foundation

- [x] **FOUND-01**: System loads configuration from environment variables and config files
- [x] **FOUND-02**: All operations produce structured JSON logs with correlation IDs
- [x] **FOUND-03**: All external calls have configurable timeouts with sensible defaults

### Reliability

- [x] **RELY-01**: Failed LLM API calls retry with exponential backoff and jitter
- [x] **RELY-02**: System classifies errors as transient (retry) or permanent (fail fast)
- [x] **RELY-03**: Agent state persists to files and survives process restarts
- [x] **RELY-04**: System checkpoints at key state transitions and can rollback on failure

### Agent Coordination

- [x] **COORD-01**: Tasks queue in FIFO order with basic priority support (HIGH/NORMAL/LOW)
- [x] **COORD-02**: System escalates to human after N consecutive failures on same task
- [x] **COORD-03**: Each agent handoff includes input/output validation gates
- [x] **COORD-04**: QA Agent feedback loops back to Coder Agent for automated fixes
- [x] **COORD-05**: Task Router (Haiku) classifies tasks and routes to appropriate agent
- [x] **COORD-06**: Orchestrator manages agent lifecycle and coordinates parallel execution
- [x] **COORD-07**: All agent decisions, tool calls, and state changes are traced

### Multi-LLM Integration

- [x] **LLM-01**: System spawns Claude Code CLI subprocess for task routing and QA
- [x] **LLM-02**: System spawns Gemini CLI subprocess for design reasoning
- [x] **LLM-03**: Design Agent (Gemini CLI) produces design_specs.md for UI/UX tasks
- [x] **LLM-04**: Coder Agent reads and follows design_specs.md when implementing

### JS GSD Integration

- [x] **GSD-01**: Python orchestrator communicates with Node.js GSD via subprocess
- [x] **GSD-02**: Commands pass as JSON messages over stdin/stdout with newline delimiter
- [x] **GSD-03**: Orchestrator can execute GSD tasks and capture success/failure results

### Safety

- [x] **SAFE-01**: All test execution runs in Docker containers, never on host
- [x] **SAFE-02**: Containers have memory, CPU, and execution time limits

### Observability

- [x] **OBS-01**: System tracks and logs latency, error rates, and token usage per agent

## v2 Requirements

Deferred to future release. Tracked but not in current roadmap.

### Reliability

- **RELY-05**: Token budget management with per-task limits and alerts

### Safety

- **SAFE-03**: Resource limits enforcement (stricter memory/CPU quotas)
- **SAFE-04**: Network isolation for containers
- **SAFE-05**: Security hardening (gVisor, CVE prevention)

### Observability

- **OBS-02**: Cost tracking with per-task and total attribution
- **OBS-03**: Visual monitoring dashboards

## Out of Scope

Explicitly excluded. Documented to prevent scope creep.

| Feature | Reason |
|---------|--------|
| Vector DB for context | File-based is sufficient for v1, adds massive complexity |
| Agent memory/learning | Non-deterministic behavior, hard to debug |
| Agent-to-agent chat | Token waste, structured handoffs are more reliable |
| Dynamic agent spawning | Complexity explosion, fixed agent roster is sufficient |
| Self-healing agents | Infinite recursion risk, human escalation is safer |
| OpenAI integration | Constraint: Anthropic + Google only for v1 |
| Cloud deployment | Runs locally for v1 |
| Web UI | CLI-first approach |
| Semantic caching | Cost optimization deferred to v2+ |
| Progressive autonomy | Risk-based oversight deferred to v2+ |

## Traceability

Which phases cover which requirements. Updated by create-roadmap.

| Requirement | Phase | Status |
|-------------|-------|--------|
| FOUND-01 | Phase 1 | Complete |
| FOUND-02 | Phase 1 | Complete |
| FOUND-03 | Phase 1 | Complete |
| RELY-01 | Phase 2 | Complete |
| RELY-02 | Phase 2 | Complete |
| RELY-03 | Phase 2 | Complete |
| RELY-04 | Phase 2 | Complete |
| GSD-01 | Phase 3 | Complete |
| GSD-02 | Phase 3 | Complete |
| GSD-03 | Phase 3 | Complete |
| LLM-01 | Phase 4 | Complete |
| COORD-01 | Phase 5 | Complete |
| COORD-05 | Phase 5 | Complete |
| COORD-06 | Phase 5 | Complete |
| COORD-07 | Phase 5 | Complete |
| COORD-02 | Phase 6 | Complete |
| COORD-03 | Phase 6 | Complete |
| COORD-04 | Phase 6 | Complete |
| LLM-02 | Phase 7 | Complete |
| LLM-03 | Phase 7 | Complete |
| LLM-04 | Phase 7 | Complete |
| SAFE-01 | Phase 8 | Complete |
| SAFE-02 | Phase 8 | Complete |
| OBS-01 | Phase 8 | Complete |

**Coverage:**
- v1 requirements: 24 total
- Mapped to phases: 24 (100%)
- Complete: 24 (100%)

---
*Requirements defined: 2026-01-20*
*Last updated: 2026-01-22 after Phase 8 completion*
