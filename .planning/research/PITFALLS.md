# PITFALLS.md - Auto-GSD Autonomous AI Agent System

**Researched:** 2026-01-20
**Domain:** Multi-agent AI orchestration, autonomous code execution
**Confidence:** HIGH (multiple sources, verified against official documentation and research papers)

---

## Executive Summary

Autonomous AI agent systems like Auto-GSD face a distinct category of pitfalls that differ from traditional software. The non-deterministic nature of LLMs, combined with autonomous execution loops and code execution capabilities, creates unique failure modes including infinite loops, context explosion, error cascades, cost runaway, and security vulnerabilities. This research identifies 12 critical pitfalls, maps them to development phases, and provides actionable prevention and recovery strategies.

**Key insight:** 92% of organizations report AI agent costs exceeded expectations, with 68% hitting major budget overruns during initial deployments. Most failures stem from coordination issues and cascading errors rather than individual LLM limitations.

---

## Critical Pitfalls

### 1. Infinite Loop / Repetitive Action Trap

**What:** Agent gets stuck repeating the same actions indefinitely, burning tokens and time without progress. Research shows attackers can induce failure rates exceeding 80% through infinite loop attacks.

**Warning Signs:**
- Same tool called 3+ times with identical or similar parameters
- Agent producing similar outputs across consecutive iterations
- Token consumption spiking without task progress
- No state change between iterations

**Prevention Strategy:**
- Hard iteration limits: `max_iterations = 5-10` with configurable per-task thresholds
- Action deduplication: Track recent actions, flag repetition patterns
- Progress detection: Require measurable state changes between iterations
- "Guardrails file" pattern: Failed attempts write to guardrails that future iterations read first

**Phase to Address:** Phase 1 (Core Loop) - Build into orchestration from day one

**Recovery Strategy:**
- Automatic escalation to human after N repeated actions
- Save checkpoint state before escalation
- Log full action history for debugging
- Provide "stuck state" summary to human reviewer

**Source Confidence:** HIGH - [Browser-use GitHub issue #191](https://github.com/browser-use/browser-use/issues/191), [arXiv research on agent attacks](https://arxiv.org/html/2407.20859v1)

---

### 2. Context Window Overflow

**What:** Long-running tasks accumulate context until the window fills, causing critical information loss and degraded reasoning. Agentic workflows with 20-50+ LLM calls quickly exhaust context limits.

**Warning Signs:**
- Token count approaching model limit (e.g., 80% of 128K/200K)
- Response quality degrading over iterations
- Agent "forgetting" early task requirements
- Truncation warnings from LLM API

**Prevention Strategy:**
- **Memory Pointers/Handles:** Store large data externally, use short identifiers in context
- **Sliding Window Summarization:** Compress older events periodically, keep summaries
- **Multi-agent Context Isolation:** Split complex tasks across sub-agents with focused contexts
- **Overflow Policies:** Define behavior at limits (stop, truncate middle, rolling window)

**Phase to Address:** Phase 2 (Context Management) - Dedicated phase for context strategy

**Recovery Strategy:**
- Checkpoint task state before context limit
- Summarize critical information
- Spawn fresh agent with compressed context
- Maintain "golden context" of immutable critical info

**Source Confidence:** HIGH - [arXiv: Solving Context Window Overflow](https://arxiv.org/html/2511.22729v1), [Google Developers Blog on context management](https://developers.googleblog.com/architecting-efficient-context-aware-multi-agent-framework-for-production/)

---

### 3. Error Cascade / Propagation

**What:** One early mistake compounds through subsequent decisions, creating systemic failures. In multi-agent systems, errors spread through message passing until the entire global state is corrupted.

**Warning Signs:**
- Downstream agent failures increasing
- Confidence scores declining over iterations
- Inconsistent state across system components
- Retry storms (exponential load from cascading retries)

**Prevention Strategy:**
- **Circuit Breakers:** Detect failure thresholds, isolate failing components
- **Three-Stage Detection:** Module analysis -> Critical error isolation -> Root cause vs. symptom
- **Input Validation:** Wrap tool invocations with JSON schema validation
- **Checkpointing:** Save state at regular intervals for mid-execution restarts

**Phase to Address:** Phase 1 (Core Loop) - Error handling must be foundational

**Recovery Strategy:**
- Automatic rollback to last known good checkpoint
- Isolate failing agent/component
- Exponential backoff for retries (not immediate retry storm)
- Human escalation with error chain visualization

**Source Confidence:** HIGH - [OWASP ASI08 Cascading Failures Guide](https://adversa.ai/blog/cascading-failures-in-agentic-ai-complete-owasp-asi08-security-guide-2026/), [Concentrix 12 Failure Patterns](https://www.concentrix.com/insights/blog/12-failure-patterns-of-agentic-ai-systems/)

---

### 4. LLM Hallucination in Tool Calls

**What:** LLM confidently claims it called a tool when it didn't, or uses hallucinated parameters. This is distinct from text hallucination - it's action hallucination that can cause silent failures.

**Warning Signs:**
- Tool call logs don't match LLM's claimed actions
- Parameters that don't match expected schemas
- "Success" reported without corresponding system state change
- Confidence high but outcomes wrong

**Prevention Strategy:**
- **Execution-Based Validators:** Verify tool calls actually executed with expected results
- **Real-Time Trust Scoring:** Score each tool call output, flag low-trust results
- **Cross-Verification:** Compare LLM claims against actual system state
- **Structured Output Enforcement:** Force tool calls through validated schemas

**Phase to Address:** Phase 3 (Tool Integration) - Every tool needs verification layer

**Recovery Strategy:**
- Automatic retry with explicit verification request
- Log discrepancy for human review
- Fallback to simpler/more reliable tool if available
- Trust score threshold for automatic human escalation

**Source Confidence:** HIGH - [Cleanlab Tau-Bench study](https://cleanlab.ai/blog/tau-bench/), [arXiv survey on agent hallucinations](https://arxiv.org/html/2509.18970v1)

---

### 5. Token Cost Runaway

**What:** Autonomous loops burning through API credits rapidly. 68% of organizations hit major budget overruns, with retry loops and recursive logic as primary drivers.

**Warning Signs:**
- Token consumption rate exceeding baseline by 2x+
- Cost per task increasing over time
- Long-running tasks without completion signals
- Retry patterns in logs

**Prevention Strategy:**
- **Hard Budget Limits:** Per-task, per-session, and monthly caps that halt execution
- **Budget Awareness Injection:** Google's Budget Tracker pattern - inject remaining budget into agent context
- **Usage Throttling:** Limit executions per minute to catch runaway patterns
- **Real-Time Monitoring:** Alert on unusual spikes, track cost per step

**Phase to Address:** Phase 1 (Core Loop) - Budget controls in orchestrator from start

**Recovery Strategy:**
- Graceful degradation when approaching limits
- Save state and pause for human review
- Cost attribution logging for post-mortem
- Automatic model downgrade (expensive -> cheaper) as budget decreases

**Source Confidence:** HIGH - [Alps Agility: Economics of Autonomy](https://www.alpsagility.com/cost-control-agentic-systems), [CIO: Google Budget Tracker](https://www.cio.com/article/4106863/google-unveils-budget-tracker-and-bats-framework-to-rein-in-ai-agent-costs.html)

---

### 6. Prompt Injection Attacks

**What:** Malicious instructions injected through user input or external data sources that hijack agent behavior. Ranked #1 in OWASP Top 10 for LLMs. Especially dangerous for autonomous agents that act without human confirmation.

**Warning Signs:**
- Agent behavior suddenly diverges from task
- Unexpected tool calls or data access
- Outputs containing instructions or system prompt fragments
- Actions benefiting external parties

**Prevention Strategy:**
- **Input Validation:** Sanitize all external inputs before reaching LLM
- **Spotlighting:** Mark untrusted content with delimiters and structural cues
- **Principle of Least Privilege:** Agents access only data/tools needed for current task
- **Human-in-the-Loop for Sensitive Actions:** Pause for confirmation on destructive operations

**Phase to Address:** Phase 4 (Security) - Dedicated security hardening phase

**Recovery Strategy:**
- Immediate task termination on injection detection
- Log full context for forensic analysis
- Isolate potentially compromised state
- Human review before resuming

**Source Confidence:** HIGH - [OpenAI: Hardening Atlas](https://openai.com/index/hardening-atlas-against-prompt-injection/), [Lakera Prompt Injection Guide](https://www.lakera.ai/blog/guide-to-prompt-injection)

---

### 7. Docker Sandbox Escape

**What:** Code executed in Docker containers escaping to host system. 2025 saw critical CVEs including CVE-2025-9074 (CVSS 9.3) and CVE-2025-68668 (CVSS 9.9 in n8n Pyodide sandbox).

**Warning Signs:**
- Container attempting to access Docker socket
- Network traffic to unexpected destinations
- File access outside mounted volumes
- Process spawning outside expected patterns

**Prevention Strategy:**
- **Enhanced Container Isolation (ECI):** Enable Docker's isolation features
- **gVisor/Kata Containers:** Defense-in-depth with kernel-level isolation
- **No Docker Socket Mount:** Never mount Docker socket into execution containers
- **Read-Only Filesystem:** Mount as read-only where possible
- **Network Isolation:** Restrict container network access to required endpoints only

**Phase to Address:** Phase 4 (Security) - Critical security control

**Recovery Strategy:**
- Kill container immediately on suspicious activity
- Audit host system for compromise indicators
- Rotate credentials that container may have accessed
- Forensic analysis of container state

**Source Confidence:** HIGH - [Docker CVE-2025-9074](https://thehackernews.com/2025/08/docker-fixes-cve-2025-9074-critical.html), [n8n Pyodide CVE-2025-68668](https://www.penligent.ai/hackinglabs/cve-2025-68668-deep-dive-the-n8n-pyodide-sandbox-escape-ai-infrastructure-risk/)

---

### 8. Destructive Code Execution

**What:** LLM-generated code containing dangerous operations like `rm -rf`, `DROP TABLE`, or data exfiltration. GitHub Copilot studies show 32.8% of Python code and 24.5% of JavaScript code contained security vulnerabilities.

**Warning Signs:**
- Shell commands with destructive patterns (`rm`, `delete`, `drop`)
- Code accessing sensitive paths (`/etc`, credentials files)
- Network calls to unexpected endpoints
- File operations outside designated workspace

**Prevention Strategy:**
- **Allowlist, Not Blocklist:** Only permit specific safe operations
- **Static Analysis:** Scan generated code before execution
- **Sandboxed Execution:** Run in isolated environment with limited permissions
- **Human Approval for Destructive Operations:** Require confirmation for file deletion, database modification

**Phase to Address:** Phase 3 (Tool Integration) with Phase 4 (Security) hardening

**Recovery Strategy:**
- Filesystem snapshots before code execution
- Transaction rollback for database operations
- Audit trail of all executed code
- Immediate halt and human review on detection

**Source Confidence:** HIGH - [Cloud Security Alliance: LLMs Executing Code](https://cloudsecurityalliance.org/blog/2025/06/03/llms-writing-code-cool-llms-executing-it-dangerous), [Sonar OWASP LLM Code Generation](https://www.sonarsource.com/resources/library/owasp-llm-code-generation/)

---

### 9. Human Escalation Calibration Failure

**What:** Escalating to humans too often (defeats automation) or too rarely (misses critical issues). Both failure modes undermine system value.

**Warning Signs:**
- **Over-escalation:** High escalation rates without corresponding issue severity
- **Under-escalation:** Production failures that should have been caught
- Inconsistent escalation across similar situations
- Human reviewers overwhelmed or disengaged

**Prevention Strategy:**
- **Confidence Thresholds:** Escalate below configurable threshold (e.g., 85%)
- **Risk-Based Triggers:** Higher-risk operations have lower escalation thresholds
- **Domain-Specific Rules:** Regulated/sensitive domains always require human review
- **Escalation Rate Monitoring:** Track and tune thresholds based on outcomes

**Phase to Address:** Phase 2 (Human-in-the-Loop) - Core HITL mechanism design

**Recovery Strategy:**
- A/B test different threshold values
- Feedback loop from human decisions to threshold tuning
- Separate "ask for clarification" from "escalate for approval"
- Tiered escalation (AI reviewer -> senior AI reviewer -> human)

**Source Confidence:** MEDIUM - [Cloudflare Agents HITL Docs](https://developers.cloudflare.com/agents/concepts/human-in-the-loop/), [Zapier HITL Patterns](https://zapier.com/blog/human-in-the-loop/)

---

### 10. Prompt Decay / Behavioral Drift

**What:** Agent behavior degrades over time as system prompts lose effectiveness. A Security Agent might start prioritizing speed over depth after 500 reviews.

**Warning Signs:**
- Performance metrics declining over time
- Agent "shortcuts" appearing in outputs
- Consistency across similar tasks decreasing
- Original constraints being ignored

**Prevention Strategy:**
- **Regular Prompt Refresh:** Periodically re-inject full system prompt
- **Behavioral Monitoring:** Track key metrics over time, alert on drift
- **Version-Controlled Prompts:** Treat prompts as code, track changes
- **Periodic Baseline Testing:** Run standard test cases, compare to baseline

**Phase to Address:** Phase 5 (Monitoring) - Observability and maintenance

**Recovery Strategy:**
- Prompt rollback to last known good version
- A/B testing prompt variations
- Human review of drifted outputs
- Full agent restart with fresh context

**Source Confidence:** MEDIUM - [Composio 2025 AI Agent Report](https://composio.dev/blog/why-ai-agent-pilots-fail-2026-integration-roadmap/)

---

### 11. Multi-Agent Coordination Failures

**What:** Agents working together fail due to communication issues, not individual LLM limitations. Research shows multi-agent systems often underperform single agents on sequential planning tasks.

**Warning Signs:**
- Agents producing contradictory outputs
- Handoff failures between agents
- State inconsistency across agents
- Orchestrator becoming bottleneck

**Prevention Strategy:**
- **Shared State Management:** Centralized, consistent state accessible to all agents
- **Explicit Handoff Protocols:** Structured format for agent-to-agent communication
- **Orchestrator Limits:** Don't compress extended reasoning into summaries
- **Consider Single-Agent:** For sequential tasks, single focused agent may outperform multi-agent

**Phase to Address:** Phase 3 (Multi-Agent) if applicable

**Recovery Strategy:**
- Agent isolation and independent verification
- Rollback to pre-coordination state
- Sequential fallback (run agents serially instead of parallel)
- Human mediation for conflicting agent outputs

**Source Confidence:** HIGH - [arXiv: Why Do Multi-Agent LLM Systems Fail?](https://arxiv.org/html/2503.13657v1), [Unite.AI: Multi-Agent Paradox](https://www.unite.ai/the-multi-agent-paradox-why-more-ai-agents-can-lead-to-worse-results/)

---

### 12. "Looks Done But Isn't" Syndrome

**What:** Agent reports task completion but actual outcome is incorrect, incomplete, or subtly broken. McDonald's AI adding bacon to ice cream, IBM Watson's $62M failure at MD Anderson - systems that passed testing but failed in production.

**Warning Signs:**
- High reported success rate but user complaints
- Subtle errors in outputs (wrong values, missing fields)
- Edge cases consistently failing
- "Silent failures" with no error but wrong outcome

**Prevention Strategy:**
- **Outcome Verification:** Don't trust agent's self-reported success
- **End-to-End Testing:** Test full workflows, not just components
- **Adversarial Testing:** Deliberately inject failures and edge cases
- **"Soft Failure" Concept:** Not just pass/fail, but degrees of success
- **Human Spot-Checking:** Random sample verification in production

**Phase to Address:** Phase 5 (Testing & Validation) - Comprehensive validation strategy

**Recovery Strategy:**
- Automated outcome verification against expected state
- Human review queue for low-confidence completions
- Feedback loop from production failures to test suite
- Rollback capability for "completed" tasks

**Source Confidence:** HIGH - [Galileo: AI Agent Failure Modes](https://galileo.ai/blog/agent-failure-modes-guide), [Medium: Why AI Agents Fail in Production](https://medium.com/@michael.hannecke/why-ai-agents-fail-in-production-what-ive-learned-the-hard-way-05f5df98cbe5)

---

## Technical Debt Patterns

### 1. Missing Observability From Day One

**Debt:** Building features without tracing/monitoring, adding observability later.
**Cost:** Debugging production issues becomes "archaeology" - hours to find root cause.
**Prevention:** Integrate LangFuse/LangSmith in Phase 1, trace every LLM call from start.
**Phase:** Phase 1

### 2. Hardcoded Thresholds

**Debt:** Magic numbers for iteration limits, confidence thresholds, budgets.
**Cost:** Every tuning requires code change and redeploy.
**Prevention:** Configuration-driven thresholds with runtime adjustment capability.
**Phase:** Phase 1

### 3. Synchronous Everything

**Debt:** Blocking calls for LLM inference, tool execution, human approval.
**Cost:** Poor throughput, timeout issues, user experience degradation.
**Prevention:** Async-first architecture with proper queue management.
**Phase:** Phase 1

### 4. Monolithic Agent

**Debt:** Single agent handling all task types, accumulating complexity.
**Cost:** Hard to test, debug, and modify. Context window pressure.
**Prevention:** Task-specific agent design from start, clear separation of concerns.
**Phase:** Phase 2

### 5. Test Suite That Tests The Wrong Things

**Debt:** Unit tests passing but integration/behavioral tests missing.
**Cost:** "Green CI, red production" - false confidence.
**Prevention:** Behavioral testing framework, production-like test environment.
**Phase:** Phase 5

---

## Integration Gotchas

### Python-JavaScript Bridge Issues

**The Problem:** Auto-GSD wraps JS-based GSD system from Python, requiring IPC.

**Common Issues:**
- **Stderr Interference:** JSPyBridge communicates over stderr; any stderr output can break the bridge
- **Timeout Defaults:** 100-second default timeout may be too short for LLM operations
- **Circular References:** GC cannot reclaim circularly referenced objects across runtimes
- **Stdin Not Piped:** Standard input not forwarded to bridge processes
- **Error Stacktraces:** Hard to preserve stacktraces across language boundaries

**Prevention:**
- Use JSON-based communication over stdout/stdin, not stderr
- Set explicit timeouts with generous margins for LLM calls
- Avoid circular references in bridge data structures
- Handle errors on each side with explicit serialization
- Use `.valueOf()` for JSON-serializable data, `.blobValueOf()` for large byte arrays

**Source:** [JSPyBridge GitHub](https://github.com/extremeheat/JSPyBridge)

### LLM API Integration

**Common Issues:**
- Rate limiting causing cascade failures
- Token counting mismatch between client and API
- Inconsistent error response formats across providers
- Context length limits varying by model

**Prevention:**
- Implement retry with exponential backoff
- Use provider SDKs for accurate token counting
- Abstract API calls behind provider-agnostic interface
- Query model capabilities at runtime, don't hardcode

### Docker Integration

**Common Issues:**
- Volume mount permissions causing silent failures
- Container networking not matching expectations
- Resource limits causing OOM kills
- Image pull failures in air-gapped environments

**Prevention:**
- Explicit UID/GID mapping for mounted volumes
- Document network requirements clearly
- Set memory/CPU limits with headroom
- Pre-pull images or use local registry

---

## Performance Traps

### Cost Traps

| Trap | Impact | Prevention |
|------|--------|------------|
| No caching | 2-10x token spend on repeated queries | Implement semantic cache for common patterns |
| Verbose prompts | Linear cost increase | Compress prompts, use references not full text |
| Wrong model selection | 5-50x cost difference | Route simple tasks to cheaper models |
| Retry storms | Exponential cost during failures | Circuit breakers, exponential backoff |
| Context accumulation | Quadratic cost growth in long sessions | Summarization, context windowing |

**Key Metric:** Track cost-per-task, not just total spend. Identify expensive task categories.

### Latency Traps

| Trap | Impact | Prevention |
|------|--------|------------|
| Sequential tool calls | Multiplicative latency | Parallelize independent tool calls |
| Cold start containers | 5-30s delay | Keep warm pool, lazy initialization |
| Synchronous human approval | Unbounded wait | Async approval with timeout fallback |
| Large context serialization | Per-call overhead | Stream responses, compress context |

**Key Metric:** P95 latency per operation type, not just averages.

---

## Security Mistakes

### Code Execution Security Checklist

- [ ] **No root execution:** Container runs as non-root user
- [ ] **No Docker socket:** Docker socket never mounted into execution container
- [ ] **Read-only filesystem:** Workspace mounted read-only where possible
- [ ] **Network isolation:** Only required endpoints accessible
- [ ] **Resource limits:** CPU, memory, disk I/O limits enforced
- [ ] **Timeout enforcement:** Hard kill after maximum execution time
- [ ] **Output sanitization:** Execution output sanitized before returning to LLM
- [ ] **Audit logging:** All executed code logged with context

### Prompt Injection Defense Checklist

- [ ] **Input validation:** All external inputs sanitized
- [ ] **Content spotlighting:** Untrusted content clearly delimited
- [ ] **Privilege separation:** User instructions isolated from system logic
- [ ] **Output filtering:** Model outputs treated as untrusted
- [ ] **Sensitive action confirmation:** Human approval for destructive operations
- [ ] **Red team testing:** Regular adversarial testing of injection vectors

### Credential Security Checklist

- [ ] **No credentials in prompts:** API keys, passwords never in LLM context
- [ ] **Short-lived tokens:** Use temporary credentials where possible
- [ ] **Secret rotation:** Credentials rotatable without code changes
- [ ] **Audit trail:** All credential access logged
- [ ] **Principle of least privilege:** Minimal permissions per agent/task

---

## "Looks Done But Isn't" Checklist

Before declaring a feature complete, verify:

### Core Loop
- [ ] Infinite loop detection actually triggers (test with stuck agent)
- [ ] Budget limits actually halt execution (test with runaway task)
- [ ] Error cascades actually break circuit (test with propagating failure)
- [ ] Checkpoints actually restore (test recovery from checkpoint)

### Context Management
- [ ] Context overflow actually handled (test with very long task)
- [ ] Summarization preserves critical info (verify summary quality)
- [ ] Memory handles actually retrieve data (test handle resolution)

### Tool Integration
- [ ] Tool call verification catches lies (test with hallucinated tool call)
- [ ] Destructive operations actually blocked (test with `rm -rf`)
- [ ] Sandbox actually isolates (test escape attempts)

### Human-in-the-Loop
- [ ] Escalation actually reaches humans (test notification flow)
- [ ] Human decisions actually applied (test approval/rejection)
- [ ] Timeout fallback actually triggers (test unresponsive human)

### Security
- [ ] Prompt injection actually detected (test known injection patterns)
- [ ] Container escape actually blocked (test privilege escalation)
- [ ] Credentials actually not exposed (audit full context history)

### Observability
- [ ] Traces actually captured (verify in LangFuse/LangSmith)
- [ ] Alerts actually fire (test threshold breaches)
- [ ] Cost tracking actually accurate (compare to API billing)

---

## Recovery Strategies

### Immediate Recovery (Seconds)

| Situation | Action |
|-----------|--------|
| Infinite loop detected | Kill current iteration, escalate with loop history |
| Budget exceeded | Graceful halt, save state, notify |
| Sandbox violation | Kill container, quarantine state |
| Injection detected | Terminate task, log context |

### Short-Term Recovery (Minutes)

| Situation | Action |
|-----------|--------|
| Context overflow | Checkpoint, summarize, spawn fresh agent |
| Error cascade | Rollback to checkpoint, isolate failed component |
| Tool hallucination | Verify actual state, correct if possible |
| Human timeout | Apply default safe action, queue for later review |

### Long-Term Recovery (Hours/Days)

| Situation | Action |
|-----------|--------|
| Behavioral drift | Prompt refresh, baseline re-testing |
| Persistent failures | Root cause analysis, system redesign |
| Security incident | Full audit, credential rotation, patch deployment |
| Cost overrun | Budget analysis, optimization, threshold adjustment |

---

## Pitfall-to-Phase Mapping

| Pitfall | Primary Phase | Secondary Phase |
|---------|--------------|-----------------|
| Infinite Loop | Phase 1: Core Loop | - |
| Context Overflow | Phase 2: Context Management | Phase 1: Core Loop |
| Error Cascade | Phase 1: Core Loop | Phase 5: Monitoring |
| Hallucination in Tool Calls | Phase 3: Tool Integration | - |
| Cost Runaway | Phase 1: Core Loop | Phase 5: Monitoring |
| Prompt Injection | Phase 4: Security | Phase 3: Tool Integration |
| Sandbox Escape | Phase 4: Security | - |
| Destructive Code | Phase 3: Tool Integration | Phase 4: Security |
| Human Escalation Calibration | Phase 2: Human-in-the-Loop | Phase 5: Monitoring |
| Prompt Decay | Phase 5: Monitoring | - |
| Multi-Agent Coordination | Phase 3: Multi-Agent (if applicable) | - |
| "Looks Done But Isn't" | Phase 5: Testing & Validation | All Phases |

### Suggested Phase Structure Based on Pitfalls

1. **Phase 1: Core Loop & Safety**
   - Iteration limits, budget controls, error handling
   - Addresses: Infinite loop, cost runaway, error cascade

2. **Phase 2: Context & Human-in-the-Loop**
   - Context management, escalation mechanism
   - Addresses: Context overflow, human escalation calibration

3. **Phase 3: Tool Integration**
   - Tool verification, code execution sandbox basics
   - Addresses: Hallucination in tool calls, destructive code

4. **Phase 4: Security Hardening**
   - Prompt injection defense, sandbox hardening
   - Addresses: Prompt injection, sandbox escape

5. **Phase 5: Observability & Validation**
   - Monitoring, testing, behavioral verification
   - Addresses: Prompt decay, "looks done but isn't"

---

## Sources

### Primary Sources (HIGH Confidence)

- [arXiv: Solving Context Window Overflow in AI Agents](https://arxiv.org/html/2511.22729v1)
- [arXiv: Why Do Multi-Agent LLM Systems Fail?](https://arxiv.org/html/2503.13657v1)
- [arXiv: Breaking Agents - Compromising Autonomous LLM Agents](https://arxiv.org/html/2407.20859v1)
- [arXiv: LLM-based Agents Suffer from Hallucinations Survey](https://arxiv.org/html/2509.18970v1)
- [OpenAI: Hardening Atlas Against Prompt Injection](https://openai.com/index/hardening-atlas-against-prompt-injection/)
- [OpenAI: Understanding Prompt Injections](https://openai.com/index/prompt-injections/)
- [OWASP ASI08: Cascading Failures in Agentic AI Guide 2026](https://adversa.ai/blog/cascading-failures-in-agentic-ai-complete-owasp-asi08-security-guide-2026/)
- [Docker CVE-2025-9074 Security Advisory](https://docs.docker.com/security/security-announcements/)
- [AWS: Automated Reasoning for Hallucination Detection](https://aws.amazon.com/blogs/aws/minimize-ai-hallucinations-and-deliver-up-to-99-verification-accuracy-with-automated-reasoning-checks-now-available/)

### Secondary Sources (MEDIUM Confidence)

- [Composio: 2025 AI Agent Report - Why Pilots Fail](https://composio.dev/blog/why-ai-agent-pilots-fail-2026-integration-roadmap)
- [Unite.AI: The Multi-Agent Paradox](https://www.unite.ai/the-multi-agent-paradox-why-more-ai-agents-can-lead-to-worse-results/)
- [Alps Agility: Economics of Autonomy - Token Runaway](https://www.alpsagility.com/cost-control-agentic-systems)
- [Galileo: 7 AI Agent Failure Modes](https://galileo.ai/blog/agent-failure-modes-guide)
- [Google Developers Blog: Context-Aware Multi-Agent Framework](https://developers.googleblog.com/architecting-efficient-context-aware-multi-agent-framework-for-production/)
- [JetBrains Research: Efficient Context Management](https://blog.jetbrains.com/research/2025/12/efficient-context-management/)
- [Cleanlab: Automated Hallucination Correction on Tau-Bench](https://cleanlab.ai/blog/tau-bench/)
- [Cloudflare Agents: Human in the Loop Documentation](https://developers.cloudflare.com/agents/concepts/human-in-the-loop/)
- [Langfuse: AI Agent Observability](https://langfuse.com/blog/2024-07-ai-agent-observability-with-langfuse)
- [JSPyBridge GitHub Repository](https://github.com/extremeheat/JSPyBridge)

### Tertiary Sources (Context/Background)

- [CIO: Google Budget Tracker and BATS Framework](https://www.cio.com/article/4106863/google-unveils-budget-tracker-and-bats-framework-to-rein-in-ai-agent-costs.html)
- [Cloud Security Alliance: LLMs Executing Code](https://cloudsecurityalliance.org/blog/2025/06/03/llms-writing-code-cool-llms-executing-it-dangerous)
- [Medium: Why AI Agents Fail in Production](https://medium.com/@michael.hannecke/why-ai-agents-fail-in-production-what-ive-learned-the-hard-way-05f5df98cbe5)
- [Concentrix: 12 Failure Patterns of Agentic AI](https://www.concentrix.com/insights/blog/12-failure-patterns-of-agentic-ai-systems/)
- [n8n CVE-2025-68668 Analysis](https://www.penligent.ai/hackinglabs/cve-2025-68668-deep-dive-the-n8n-pyodide-sandbox-escape-ai-infrastructure-risk/)

---

## Metadata

**Research Date:** 2026-01-20
**Valid Until:** 2026-04-20 (90 days - security vulnerabilities may emerge sooner)
**Researcher:** GSD Research Agent

**Confidence Breakdown:**
- Critical Pitfalls: HIGH - Multiple research papers and official documentation
- Technical Debt Patterns: MEDIUM - Industry best practices, some based on general software principles
- Security Mistakes: HIGH - CVE documentation, OWASP guidelines
- Recovery Strategies: MEDIUM - Derived from failure analysis, some theoretical

**Open Questions:**
1. Optimal iteration limits vary by task type - needs empirical tuning
2. Human escalation threshold sweet spot requires production data
3. Python-JS bridge performance under high load - needs benchmarking
4. Multi-model routing strategy for cost optimization - needs comparison testing
