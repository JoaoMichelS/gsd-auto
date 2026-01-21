# Project Research Summary

**Project:** Auto-GSD
**Domain:** Multi-LLM orchestration wrapping JS-based GSD
**Researched:** 2026-01-20
**Confidence:** HIGH

## Executive Summary

Auto-GSD sits at the intersection of two mature domains: multi-agent AI orchestration and Node.js/Python interoperability. Research reveals that production-proven patterns exist for both, and the path to v1 is clear.

The recommended approach is a **deterministic backbone with intelligent routing**: a Python state machine manages the autonomous loop, delegates execution to specialized agents (including the existing JS GSD), and uses Claude Haiku only for task classification—not control flow. This pattern (from CrewAI's analysis of 1.7B workflows) prevents the "opaque automation" that makes multi-agent systems hard to debug.

Key risks are **infinite loops** (80%+ failure rates in attack research), **cost runaway** (92% of orgs exceed budgets), and **context overflow** (20-50 LLM calls exhaust context windows). All are preventable with established patterns: hard iteration limits, budget injection, and aggressive context management.

## Key Findings

### Recommended Stack

Direct SDK usage over abstraction frameworks. LangChain/LlamaIndex add complexity without proportional benefit for orchestration-only use cases.

**Core technologies:**
- `anthropic>=0.76.0`: Official Claude SDK. Use `AsyncAnthropic(http_client=DefaultAioHttpClient())` for high-concurrency calls (httpx has poor performance at 20+ concurrent requests)
- `google-genai>=1.56.0`: Unified Gemini SDK (GA May 2025). Replaces deprecated google-generativeai
- `pydantic>=2.12`: Data validation and configuration
- `docker>=7.1`: Container management for sandboxed execution

**Python-Node.js IPC:** Subprocess with JSON over stdin/stdout. Newline-delimited messages, explicit flush on Python side. Avoid ZeroMQ/Redis/HTTP for local single-machine IPC—they add complexity without benefit.

### Expected Features

**Must have (table stakes):**
- Retry with exponential backoff + jitter
- Error classification (transient vs permanent)
- Structured logging with correlation IDs
- State persistence (file-based SQLite sufficient for v1)
- Docker sandboxed test execution
- Human escalation after N failures
- Token budget tracking per task

**Should have (competitive):**
- Intelligent task routing (Haiku classification)
- Multi-LLM orchestration (Gemini for design, Claude for code/QA)
- Quality gates between agent handoffs
- Agent feedback loops (QA → Coder → retry)

**Defer (v2+):**
- Vector DB for context (file-based is sufficient)
- Semantic caching (30-50% cost reduction, but adds complexity)
- Progressive autonomy (risk-based human oversight)
- Agent memory/learning (non-deterministic, hard to debug)

### Architecture Approach

**State machine orchestrator** with explicit states: IDLE → CLASSIFYING → DESIGNING → CODING → TESTING → EVALUATING → (COMPLETE | ESCALATING).

**Major components:**
1. **Super-Orchestrator** — Python state machine, manages loop lifecycle, owns all control flow
2. **Task Router** — Haiku-powered classification, routes tasks to appropriate agent
3. **Design Agent** — Gemini API for UI/UX tasks, outputs design_specs.md
4. **Coder Agent** — Wraps JS GSD via subprocess IPC
5. **QA Agent** — Claude for test writing, Docker sandbox for execution
6. **Context Manager** — File-based context sharing (.planning/ directory)

**File-based state sharing:** All agents share context through `.planning/` files. Human-readable, survives crashes, matches existing GSD pattern.

### Critical Pitfalls

1. **Infinite loops** — Hard iteration limits (5-10), action deduplication, progress detection. Attackers can induce 80%+ failure rates.
2. **Cost runaway** — 68% of orgs hit major budget overruns. Per-task budget limits, inject remaining budget into context (Google's Budget Tracker pattern).
3. **Context overflow** — Agentic workflows with 20-50+ calls exhaust windows. Memory pointers, sliding summarization, multi-agent context isolation.
4. **Error cascades** — Circuit breakers, checkpoint every state transition, exponential backoff (not retry storms).
5. **Sandbox escapes** — CVE-2025-9074 (CVSS 9.3) in Docker. Never mount Docker socket, use gVisor/Kata for defense-in-depth, network isolation.
6. **Prompt injection** — OWASP #1 for LLMs. Spotlighting (mark untrusted content), human approval for destructive operations.

## Implications for Roadmap

Based on research, suggested phase structure:

### Phase 1: Foundation & Core Loop
**Rationale:** All other phases depend on having a working state machine and context management
**Delivers:** Python project structure, configuration loading, state machine, context manager
**Addresses:** Error cascade prevention (circuit breakers from day one)
**Avoids:** Technical debt from missing observability

### Phase 2: JS GSD Integration
**Rationale:** Validate Python-Node.js IPC before adding LLM complexity
**Delivers:** Subprocess wrapper for JS GSD, JSON message protocol, basic orchestrator loop
**Uses:** asyncio subprocess, JSON over stdin/stdout
**Avoids:** Multi-agent coordination failures (test single integration first)

### Phase 3: LLM Integration & Task Routing
**Rationale:** Add intelligent routing once base orchestration works
**Delivers:** Anthropic client (Haiku + Opus/Sonnet), task classification, QA agent
**Implements:** Task Router component, feedback loops
**Avoids:** Cost runaway (budget controls), hallucination (tool verification)

### Phase 4: Design Agent & Full Pipeline
**Rationale:** Design Agent is optional for non-UI tasks, can be added after core loop works
**Delivers:** Gemini client, Design Agent, design_specs.md generation
**Addresses:** Multi-LLM orchestration differentiator
**Avoids:** Prompt decay (version-controlled prompts)

### Phase 5: Docker Sandbox & Security
**Rationale:** Safety controls can be stubbed initially, hardened in dedicated phase
**Delivers:** Container management, resource limits, network isolation, security hardening
**Addresses:** Sandbox escape (CVE prevention), destructive code (allowlisting)
**Avoids:** "Looks done but isn't" (comprehensive security checklist)

### Phase 6: Human Escalation & Observability
**Rationale:** Polish and operational readiness
**Delivers:** Escalation mechanism, CLI interface, structured logging, metrics
**Implements:** Human-in-the-loop patterns
**Avoids:** Escalation calibration failure (configurable thresholds)

### Phase Ordering Rationale

- **Foundation first:** State machine and context management are dependencies for all other phases
- **GSD integration before LLM:** Validate IPC pattern with known system before adding LLM unpredictability
- **Routing before Design Agent:** Task routing (Haiku) is simpler and unlocks core value; Design Agent is enhancement
- **Security late but dedicated:** Stubbing sandbox early is acceptable; hardening requires focused attention

### Research Flags

Phases likely needing deeper research during planning:
- **Phase 2:** JS GSD modification scope — does GSD need `--ipc-mode` flag, or can we use existing CLI?
- **Phase 4:** Gemini API patterns for design reasoning — best prompting strategies for visual tasks
- **Phase 5:** Container escape prevention — verify gVisor/Kata compatibility with test runners

Phases with standard patterns (skip research-phase):
- **Phase 1:** Python project setup, asyncio, pydantic — well-documented, established patterns
- **Phase 3:** Anthropic SDK usage — excellent documentation and examples
- **Phase 6:** CLI with argparse/click, structured logging — standard Python patterns

## Confidence Assessment

| Area | Confidence | Notes |
|------|------------|-------|
| Stack | HIGH | SDK versions verified via PyPI (Jan 2026), async patterns from official docs |
| Features | HIGH | Multiple authoritative sources (Anthropic, Microsoft, Google) agree on table stakes |
| Architecture | HIGH | Patterns from LangGraph, ADK, CrewAI production systems |
| Pitfalls | HIGH | arXiv research papers, CVE documentation, OWASP guidelines |

**Overall confidence:** HIGH

### Gaps to Address

- **GSD modification scope:** Need to verify if JS GSD can accept commands via stdin in current form, or if `--ipc-mode` needs to be added
- **Optimal iteration limits:** 5-10 is the recommendation, but exact values need empirical tuning per task type
- **Human escalation threshold:** 85% confidence is common, but production data needed to optimize

## Sources

### Primary (HIGH confidence)
- Anthropic SDK GitHub (v0.76.0) — async patterns, aiohttp backend
- Google GenAI SDK PyPI (v1.56.0) — GA status, unified API
- LangGraph documentation — state machine patterns
- arXiv papers on multi-agent failures, context overflow, prompt injection
- Docker CVE-2025-9074 security advisory

### Secondary (MEDIUM confidence)
- CrewAI 2025 review — "deterministic backbone" pattern from 1.7B workflows
- AWS/Google architecture guides — evaluator-reflect-refine patterns
- Industry cost reports — 92% exceed budgets, 68% major overruns

### Tertiary (LOW confidence - needs validation)
- Community articles on Python-Node.js IPC patterns
- Various Medium posts on agent failure modes

---
*Research completed: 2026-01-20*
*Ready for roadmap: yes*
