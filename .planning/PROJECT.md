# Auto-GSD

## What This Is

A Python orchestration layer that wraps the existing JS-based GSD (Get Shit Done) system, transforming it from a human-assisted CLI into an autonomous multi-agent system. Multiple specialized LLMs coordinate to execute tasks: Gemini handles visual/design reasoning, Claude handles coding and QA, with an orchestrator managing the autonomous loop and escalating to humans only when stuck.

## Core Value

**Autonomous execution with quality gates.** The system should run unattended through entire phases, producing working code that passes automated tests, only interrupting humans when it genuinely can't proceed.

## Requirements

### Validated (v1.0)

- [x] Python orchestrator that wraps and coordinates the existing JS GSD
- [x] Task classification using Claude Haiku to route tasks to appropriate agents
- [x] Design Agent powered by Gemini for UI/UX/frontend tasks
- [x] Design specs output (design_specs.md) that Coder Agent must follow
- [x] Coder Agent integration with JS GSD's existing execution flow
- [x] QA Agent that writes and runs tests, creates feedback loops on failure
- [x] Docker sandboxed test execution environment
- [x] Retry loop with configurable max attempts before human escalation
- [x] File-based context sharing (context.md, design_specs.md, etc.)
- [x] Human escalation mechanism when loop gets stuck (after N failures)

### Out of Scope

- Vector DB for context sharing — file-based is sufficient for v1
- Non-Docker test execution — sandboxing is a v1 requirement for safety
- Voice/chat interface — CLI-first
- Cloud deployment — runs locally

## Context

**Base system:** JS GSD from https://github.com/glittercowboy/get-shit-done
- Already has multi-agent orchestration (researchers, planners, executors, verifiers)
- Uses `.planning/` directory structure for project state
- Has parallel execution with fresh context windows per task
- Includes git integration with atomic commits
- Written in JavaScript/Node.js

**The gap:** JS GSD is Claude-only and requires human confirmations at multiple gates. Auto-GSD adds:
- Multi-LLM coordination (use the right model for the right task)
- Design-to-code pipeline (visual reasoning → specs → implementation)
- Autonomous loop that only stops when genuinely stuck

**Target projects:** Web applications (React, Next.js), Python projects (APIs, scripts), and general codebases that GSD supports.

## Constraints

- **Language**: Python for orchestration layer — user preference and broader ecosystem for AI/ML tooling
- **JS GSD dependency**: Must wrap existing system, not replace it — preserves battle-tested workflow
- **LLM providers**: Anthropic (Claude) and Google (Gemini) — no OpenAI for v1
- **LLM access**: CLI tools only (Claude Code, Gemini CLI) — user has subscriptions, avoids API credit costs
- **Sandboxing**: Docker required for test execution — safety requirement, non-negotiable

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Wrap JS GSD rather than rewrite | Preserves existing multi-agent workflow, faster to v1 | Good |
| CLI over SDK for LLM access | User has Claude Code + Gemini CLI subscriptions, avoids API credit costs | Good |
| Claude Code CLI for task routing + QA | Spawn subprocess, leverage existing subscription | Good |
| Gemini CLI for Design Agent | Spawn subprocess for visual reasoning, uses existing subscription | Good |
| File-based context sharing | Simpler than vector DB, easier to debug, sufficient for v1 | Good |
| Docker sandboxing required for v1 | Test execution safety, prevents destructive code | Good |
| Human escalation after N failures | Autonomous but not infinite loops | Good |
| anyio.fail_after for timeouts | Docker's wait() is HTTP timeout only | Good |
| Exit code 124 for timeout | Unix convention | Good |
| dataclass-based metrics | Lighter than OpenTelemetry | Good |

## Milestones

| Version | Status | Summary |
|---------|--------|---------|
| v1.0 | SHIPPED 2026-01-22 | Autonomous execution with quality gates — 8 phases, 25 plans, 779 tests |

---
*Last updated: 2026-01-22 after v1.0 milestone completion*
