# Auto-GSD Architecture Research

**Researched:** 2026-01-20
**Domain:** Multi-agent LLM orchestration with Python-JS interop
**Confidence:** HIGH (established patterns, production-proven frameworks)

---

## Executive Summary

Multi-agent LLM systems in 2025-2026 have converged on proven architectural patterns: **state machines for control flow**, **event-driven runtimes**, and **hierarchical agent coordination**. Auto-GSD should leverage these patterns while respecting its unique constraint of wrapping an existing JS system.

**Primary recommendation:** Use a **deterministic backbone with intelligent routing** - the Python super-orchestrator runs a state machine that manages the autonomous loop, delegates to specialized agents (including JS GSD), and escalates to humans based on explicit failure thresholds.

---

## System Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        AUTO-GSD ARCHITECTURE                            │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │                    PYTHON SUPER-ORCHESTRATOR                     │   │
│  │                                                                  │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │   │
│  │  │ State Machine│  │ Task Router  │  │   Context Manager    │  │   │
│  │  │  (Loop Ctrl) │  │ (Haiku)      │  │  (File-based)        │  │   │
│  │  └──────┬───────┘  └──────┬───────┘  └──────────┬───────────┘  │   │
│  │         │                 │                      │              │   │
│  │         └─────────────────┼──────────────────────┘              │   │
│  │                           │                                     │   │
│  └───────────────────────────┼─────────────────────────────────────┘   │
│                              │                                          │
│  ┌───────────────────────────┼─────────────────────────────────────┐   │
│  │                    AGENT LAYER                                   │   │
│  │                           │                                      │   │
│  │  ┌────────────┐    ┌─────┴─────┐    ┌────────────┐              │   │
│  │  │  Design    │    │   Coder   │    │     QA     │              │   │
│  │  │  Agent     │    │   Agent   │    │   Agent    │              │   │
│  │  │ (Gemini)   │    │(JS GSD)   │    │ (Claude)   │              │   │
│  │  └─────┬──────┘    └─────┬─────┘    └─────┬──────┘              │   │
│  │        │                 │                │                      │   │
│  └────────┼─────────────────┼────────────────┼──────────────────────┘   │
│           │                 │                │                          │
│  ┌────────┼─────────────────┼────────────────┼──────────────────────┐   │
│  │        │      EXECUTION LAYER             │                      │   │
│  │        │                 │                │                      │   │
│  │  ┌─────┴──────┐    ┌─────┴─────┐    ┌─────┴──────┐              │   │
│  │  │  Gemini    │    │  Node.js  │    │  Docker    │              │   │
│  │  │    API     │    │   (GSD)   │    │  Sandbox   │              │   │
│  │  └────────────┘    └───────────┘    └────────────┘              │   │
│  │                                                                  │   │
│  └──────────────────────────────────────────────────────────────────┘   │
│                                                                         │
│  ┌──────────────────────────────────────────────────────────────────┐   │
│  │                    PERSISTENCE LAYER                              │   │
│  │                                                                   │   │
│  │  .planning/                                                       │   │
│  │  ├── context.md         # Shared context file                    │   │
│  │  ├── design_specs.md    # Design Agent output                    │   │
│  │  ├── loop_state.json    # Autonomous loop state                  │   │
│  │  ├── escalation.log     # Human escalation history               │   │
│  │  └── phases/            # Existing GSD structure                 │   │
│  │                                                                   │   │
│  └──────────────────────────────────────────────────────────────────┘   │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Component Responsibilities

| Component | Responsibility | Technology | Boundary |
|-----------|----------------|------------|----------|
| **Super-Orchestrator** | Manages autonomous loop, state transitions, retry logic, escalation | Python | Owns loop lifecycle, delegates ALL execution |
| **State Machine** | Tracks loop state, determines next action, enforces retry limits | Python (enum + transitions) | Pure control flow, no LLM calls |
| **Task Router** | Classifies incoming tasks, routes to appropriate agent | Claude Haiku | Fast classification only, no execution |
| **Context Manager** | Reads/writes shared context files, maintains consistency | Python | File I/O, conflict resolution |
| **Design Agent** | Visual/UX reasoning, produces design_specs.md | Gemini API | Input: task + screenshots; Output: specs file |
| **Coder Agent** | Code implementation via existing GSD flow | JS GSD (subprocess) | Full GSD execution, returns success/failure |
| **QA Agent** | Writes tests, executes in sandbox, reports results | Claude + Docker | Input: code; Output: test results + feedback |
| **Docker Sandbox** | Isolated test execution environment | Docker containers | Network-isolated, resource-limited, ephemeral |

---

## Recommended Project Structure

```
auto-gsd/
├── src/
│   ├── __init__.py
│   ├── orchestrator/
│   │   ├── __init__.py
│   │   ├── state_machine.py      # Loop states and transitions
│   │   ├── runner.py             # Main orchestration loop
│   │   └── escalation.py         # Human escalation logic
│   │
│   ├── agents/
│   │   ├── __init__.py
│   │   ├── base.py               # Agent interface/protocol
│   │   ├── router.py             # Task classification (Haiku)
│   │   ├── design.py             # Design Agent (Gemini)
│   │   ├── coder.py              # Coder Agent (wraps JS GSD)
│   │   └── qa.py                 # QA Agent (Claude + Docker)
│   │
│   ├── integrations/
│   │   ├── __init__.py
│   │   ├── gsd_wrapper.py        # Node.js subprocess IPC
│   │   ├── docker_sandbox.py     # Container management
│   │   ├── gemini_client.py      # Gemini API wrapper
│   │   └── anthropic_client.py   # Claude API wrapper
│   │
│   ├── context/
│   │   ├── __init__.py
│   │   ├── manager.py            # File-based context ops
│   │   ├── schemas.py            # Pydantic models for context
│   │   └── files.py              # Context file paths/locations
│   │
│   └── cli/
│       ├── __init__.py
│       └── main.py               # CLI entry point
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
│
├── config/
│   ├── default.yaml              # Default configuration
│   └── docker/
│       └── Dockerfile.sandbox    # Test sandbox image
│
└── .planning/                    # Shared with JS GSD
    ├── context.md
    ├── design_specs.md
    ├── loop_state.json
    └── phases/
```

---

## Architectural Patterns

### Pattern 1: Deterministic Backbone with Intelligent Routing

**What:** The orchestrator follows a fixed state machine for control flow, but uses LLM (Haiku) only for task classification decisions.

**Why:** Production systems need predictable control flow. LLM-driven routing everywhere creates "opaque automation" that's hard to debug. The winning pattern (per CrewAI's analysis of 1.7B workflows) is "deterministic backbone dictating core logic, with intelligence where it matters."

**Implementation:**
```python
# State machine defines the fixed loop structure
class LoopState(Enum):
    IDLE = "idle"
    CLASSIFYING = "classifying"
    DESIGNING = "designing"
    CODING = "coding"
    TESTING = "testing"
    EVALUATING = "evaluating"
    ESCALATING = "escalating"
    COMPLETE = "complete"

# Only the Router uses LLM for decisions
class TaskRouter:
    def classify(self, task: str) -> TaskType:
        # Haiku call - fast, cheap classification
        return TaskType.FRONTEND  # or BACKEND, REFACTOR, etc.
```

### Pattern 2: Sequential Pipeline with Feedback Loops

**What:** Agents execute in sequence (Design -> Code -> Test), but failures trigger refinement loops back to earlier stages.

**Why:** Matches the natural development workflow. Design informs code, code must pass tests. Failed tests provide feedback for code revision.

**Implementation:**
```
                    ┌─────────────┐
                    │   START     │
                    └──────┬──────┘
                           │
                    ┌──────▼──────┐
                    │  CLASSIFY   │
                    └──────┬──────┘
                           │
              ┌────────────┼────────────┐
              │            │            │
       ┌──────▼──────┐     │     ┌──────▼──────┐
       │   DESIGN    │     │     │ SKIP DESIGN │
       │  (Gemini)   │     │     │ (non-UI)    │
       └──────┬──────┘     │     └──────┬──────┘
              │            │            │
              └────────────┼────────────┘
                           │
                    ┌──────▼──────┐
                    │    CODE     │◄──────────┐
                    │  (JS GSD)   │           │
                    └──────┬──────┘           │
                           │                  │
                    ┌──────▼──────┐           │
                    │    TEST     │           │
                    │  (Docker)   │           │
                    └──────┬──────┘           │
                           │                  │
                    ┌──────▼──────┐    FAIL   │
                    │  EVALUATE   ├───────────┘
                    └──────┬──────┘  (retry < max)
                           │
              ┌────────────┼────────────┐
              │            │            │
       ┌──────▼──────┐     │     ┌──────▼──────┐
       │   SUCCESS   │     │     │  ESCALATE   │
       │  (COMPLETE) │     │     │  (to human) │
       └─────────────┘     │     └─────────────┘
                           │
                    (retry >= max)
```

### Pattern 3: Generator-Critic with Explicit Thresholds

**What:** QA Agent acts as "critic" evaluating Coder Agent's output. Loop continues until tests pass OR retry limit reached.

**Why:** Self-correcting loops are essential for autonomous operation, but must have explicit termination conditions to prevent infinite loops.

**Implementation:**
```python
class EvaluationResult:
    passed: bool
    test_output: str
    suggestions: list[str]
    retry_recommended: bool

async def evaluate_and_refine(code_result, max_retries=3):
    for attempt in range(max_retries):
        eval_result = await qa_agent.evaluate(code_result)

        if eval_result.passed:
            return Success(code_result)

        if not eval_result.retry_recommended:
            return Escalate(reason="QA determined manual intervention needed")

        # Feed critique back to coder
        code_result = await coder_agent.refine(
            previous=code_result,
            feedback=eval_result.suggestions
        )

    return Escalate(reason=f"Failed after {max_retries} attempts")
```

### Pattern 4: File-Based State Sharing

**What:** All agents share state through files in `.planning/`, not in-memory or database.

**Why:**
1. JS GSD already uses this pattern
2. Human-readable/debuggable
3. Survives process crashes
4. Easy to inspect and manually fix

**Implementation:**
```python
# Context files as shared state
CONTEXT_FILES = {
    "context": ".planning/context.md",
    "design_specs": ".planning/design_specs.md",
    "loop_state": ".planning/loop_state.json",
    "current_task": ".planning/current_task.json",
}

class ContextManager:
    def read_design_specs(self) -> DesignSpecs:
        """Coder reads this to know what to build."""

    def write_test_feedback(self, feedback: TestFeedback):
        """QA writes this for Coder to read on retry."""

    def checkpoint_loop_state(self, state: LoopState):
        """Persist state for crash recovery."""
```

### Anti-Patterns to Avoid

| Anti-Pattern | Problem | Do Instead |
|--------------|---------|------------|
| LLM-driven control flow | Unpredictable, hard to debug | Fixed state machine, LLM only for decisions |
| In-memory shared state | Lost on crash, invisible to humans | File-based persistence |
| Unbounded retries | Runaway costs, infinite loops | Explicit max_retries with escalation |
| Monolithic agent | Can't evolve or debug | Specialized agents with clear boundaries |
| Synchronous everything | Blocks on slow operations | Async where beneficial, sync for simplicity |

---

## Data Flow Diagrams

### Flow 1: Task Execution (Happy Path)

```
User                Orchestrator       Router        Design         Coder          QA
  │                      │               │            │               │             │
  │   submit task        │               │            │               │             │
  ├─────────────────────►│               │            │               │             │
  │                      │   classify    │            │               │             │
  │                      ├──────────────►│            │               │             │
  │                      │   FRONTEND    │            │               │             │
  │                      │◄──────────────┤            │               │             │
  │                      │               │            │               │             │
  │                      │ design task   │            │               │             │
  │                      ├───────────────────────────►│               │             │
  │                      │  design_specs.md           │               │             │
  │                      │◄───────────────────────────┤               │             │
  │                      │               │            │               │             │
  │                      │      code task (via IPC)   │               │             │
  │                      ├────────────────────────────────────────────►│             │
  │                      │      code complete         │               │             │
  │                      │◄────────────────────────────────────────────┤             │
  │                      │               │            │               │             │
  │                      │                                  test      │             │
  │                      ├────────────────────────────────────────────────────────────►
  │                      │                                  PASS      │             │
  │                      │◄────────────────────────────────────────────────────────────
  │                      │               │            │               │             │
  │   task complete      │               │            │               │             │
  │◄─────────────────────┤               │            │               │             │
```

### Flow 2: Retry Loop (Failure Path)

```
Orchestrator         Coder            QA            Orchestrator
     │                 │               │                 │
     │   code task     │               │                 │
     ├────────────────►│               │                 │
     │   code v1       │               │                 │
     │◄────────────────┤               │                 │
     │                 │               │                 │
     │                    test v1      │                 │
     ├─────────────────────────────────►                 │
     │                    FAIL + feedback                │
     │◄─────────────────────────────────                 │
     │                 │               │                 │
     │ retry_count < max?              │                 │
     ├─────────────────────────────────────────────────►│
     │                 │               │         YES     │
     │◄─────────────────────────────────────────────────┤
     │                 │               │                 │
     │   refine(feedback)              │                 │
     ├────────────────►│               │                 │
     │   code v2       │               │                 │
     │◄────────────────┤               │                 │
     │                 │               │                 │
     │                    test v2      │                 │
     ├─────────────────────────────────►                 │
     │                    PASS         │                 │
     │◄─────────────────────────────────                 │
```

### Flow 3: Human Escalation

```
Orchestrator         QA          Escalation        Human
     │                │               │               │
     │  test v3 FAIL  │               │               │
     │◄───────────────┤               │               │
     │                │               │               │
     │  retry_count >= max            │               │
     │                │               │               │
     │            escalate            │               │
     ├────────────────────────────────►               │
     │                │               │  notify       │
     │                │               ├──────────────►│
     │                │               │               │
     │                │               │  intervention │
     │                │               │◄──────────────┤
     │                │               │               │
     │  resume with human input       │               │
     │◄───────────────────────────────┤               │
```

---

## State Machine for Autonomous Loop

### States

```python
class LoopState(Enum):
    """
    Auto-GSD Autonomous Loop States

    The loop is a finite state machine with explicit transitions.
    Each state has defined entry/exit conditions and next-state logic.
    """

    # Initial state - waiting for task
    IDLE = "idle"

    # Classifying task to determine agent routing
    CLASSIFYING = "classifying"

    # Design Agent producing specs (UI/UX tasks only)
    DESIGNING = "designing"

    # Coder Agent implementing via JS GSD
    CODING = "coding"

    # QA Agent running tests in Docker sandbox
    TESTING = "testing"

    # Evaluating test results, deciding next action
    EVALUATING = "evaluating"

    # Waiting for human intervention
    ESCALATING = "escalating"

    # Task successfully completed
    COMPLETE = "complete"

    # Unrecoverable error
    ERROR = "error"
```

### Transitions

```
┌─────────────────────────────────────────────────────────────────┐
│                    STATE TRANSITION DIAGRAM                      │
└─────────────────────────────────────────────────────────────────┘

                         ┌─────────┐
                         │  IDLE   │◄────────────────────────┐
                         └────┬────┘                         │
                              │ task_received                │
                              ▼                              │
                         ┌─────────┐                         │
                         │CLASSIFY │                         │
                         └────┬────┘                         │
                              │                              │
              ┌───────────────┼───────────────┐              │
              │ needs_design  │ no_design     │              │
              ▼               ▼               │              │
         ┌─────────┐    ┌─────────┐           │              │
         │DESIGNING│    │ CODING  │◄──────────┘              │
         └────┬────┘    └────┬────┘                          │
              │              │                               │
              │ specs_ready  │ code_complete                 │
              └──────┬───────┘                               │
                     ▼                                       │
                ┌─────────┐                                  │
                │ TESTING │                                  │
                └────┬────┘                                  │
                     │ tests_complete                        │
                     ▼                                       │
                ┌─────────────┐                              │
                │ EVALUATING  │                              │
                └──────┬──────┘                              │
                       │                                     │
       ┌───────────────┼───────────────┐                     │
       │ pass          │ fail          │ fail               │
       │               │ retry < max   │ retry >= max       │
       ▼               ▼               ▼                     │
  ┌─────────┐    ┌─────────┐    ┌───────────┐               │
  │COMPLETE │    │ CODING  │    │ ESCALATING│               │
  └────┬────┘    └─────────┘    └─────┬─────┘               │
       │                              │                      │
       │                              │ human_resolved       │
       │                              ▼                      │
       │                        ┌─────────┐                  │
       │                        │ CODING  │                  │
       │                        └─────────┘                  │
       │                                                     │
       └─────────────────────────────────────────────────────┘
                           next_task
```

### State Persistence

```python
@dataclass
class LoopStateData:
    """Persisted to .planning/loop_state.json"""

    current_state: LoopState
    current_task: Optional[str]
    retry_count: int
    max_retries: int
    started_at: datetime
    last_transition: datetime
    history: list[StateTransition]

    # For crash recovery
    checkpoint_version: int
    recoverable: bool

# Example persisted state
{
    "current_state": "testing",
    "current_task": "Implement user login form",
    "retry_count": 1,
    "max_retries": 3,
    "started_at": "2026-01-20T10:30:00Z",
    "last_transition": "2026-01-20T10:45:00Z",
    "history": [
        {"from": "idle", "to": "classifying", "at": "..."},
        {"from": "classifying", "to": "designing", "at": "..."},
        {"from": "designing", "to": "coding", "at": "..."},
        {"from": "coding", "to": "testing", "at": "..."}
    ],
    "checkpoint_version": 4,
    "recoverable": true
}
```

---

## Integration Points

### Integration 1: Python <-> JS GSD (IPC)

**Pattern:** stdin/stdout JSON message passing with subprocess

**Why this pattern:**
- Node.js `fork()` IPC only works between Node processes
- Named pipes have Windows compatibility issues
- TCP sockets require port management
- stdin/stdout is universal, simple, and sufficient

**Implementation:**

```python
# Python side (gsd_wrapper.py)
import subprocess
import json
import sys

class GSDWrapper:
    def __init__(self, gsd_path: str):
        self.process = subprocess.Popen(
            ["node", f"{gsd_path}/src/cli.js", "--ipc-mode"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1  # Line buffered
        )

    def send_command(self, command: dict) -> dict:
        """Send command, receive response."""
        # Send JSON + newline
        message = json.dumps(command) + "\n"
        self.process.stdin.write(message)
        self.process.stdin.flush()

        # Read response (newline-delimited JSON)
        response_line = self.process.stdout.readline()
        return json.loads(response_line)

    def execute_task(self, task: str, context: dict) -> ExecutionResult:
        response = self.send_command({
            "type": "execute",
            "task": task,
            "context": context,
            "config": {
                "mode": "yolo",
                "skip_confirmations": True
            }
        })
        return ExecutionResult(**response)
```

```javascript
// JS side (modifications to GSD for IPC mode)
// In src/cli.js or new src/ipc.js

const readline = require('readline');

if (process.argv.includes('--ipc-mode')) {
    const rl = readline.createInterface({
        input: process.stdin,
        output: process.stdout,
        terminal: false
    });

    rl.on('line', async (line) => {
        try {
            const command = JSON.parse(line);
            const result = await handleCommand(command);
            console.log(JSON.stringify(result));
        } catch (error) {
            console.log(JSON.stringify({
                success: false,
                error: error.message
            }));
        }
    });
}

async function handleCommand(command) {
    switch (command.type) {
        case 'execute':
            return await executeTask(command.task, command.context);
        case 'status':
            return { status: 'ready' };
        default:
            return { error: 'Unknown command type' };
    }
}
```

**Message Protocol:**

```json
// Python -> JS: Execute task
{
    "type": "execute",
    "task": "Implement user login form with email/password",
    "context": {
        "design_specs": "...",
        "previous_feedback": "..."
    },
    "config": {
        "mode": "yolo",
        "skip_confirmations": true
    }
}

// JS -> Python: Success response
{
    "success": true,
    "files_changed": ["src/components/LoginForm.tsx"],
    "commit_sha": "abc123",
    "output": "Task completed successfully"
}

// JS -> Python: Failure response
{
    "success": false,
    "error": "TypeScript compilation failed",
    "details": "Property 'email' does not exist on type...",
    "partial_changes": []
}
```

### Integration 2: LLM API Clients

**Pattern:** Thin wrappers with retry logic and structured outputs

```python
# Anthropic client (for Haiku routing, Claude coding/QA)
from anthropic import Anthropic

class AnthropicClient:
    def __init__(self, api_key: str):
        self.client = Anthropic(api_key=api_key)

    async def classify_task(self, task: str) -> TaskType:
        """Use Haiku for fast, cheap classification."""
        response = await self.client.messages.create(
            model="claude-3-5-haiku-20241022",
            max_tokens=100,
            messages=[{
                "role": "user",
                "content": f"Classify this task: {task}\n\nRespond with one of: FRONTEND, BACKEND, REFACTOR, DOCS, TEST"
            }]
        )
        return TaskType(response.content[0].text.strip())

    async def run_qa_evaluation(self, code: str, tests: str) -> EvaluationResult:
        """Use Sonnet/Opus for deeper QA reasoning."""
        # ...

# Gemini client (for Design Agent)
import google.generativeai as genai

class GeminiClient:
    def __init__(self, api_key: str):
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel('gemini-1.5-pro')

    async def generate_design_specs(
        self,
        task: str,
        screenshots: list[bytes] = None
    ) -> DesignSpecs:
        """Use Gemini's visual reasoning for design tasks."""
        parts = [task]
        if screenshots:
            for img in screenshots:
                parts.append({"mime_type": "image/png", "data": img})

        response = await self.model.generate_content_async(parts)
        return DesignSpecs.parse(response.text)
```

### Integration 3: Docker Sandbox

**Pattern:** Container pool with resource limits and ephemeral execution

```python
import docker
from dataclasses import dataclass

@dataclass
class SandboxConfig:
    image: str = "auto-gsd-sandbox:latest"
    memory_limit: str = "512m"
    cpu_quota: int = 50000  # 50% of one CPU
    network_mode: str = "none"  # Network isolated
    timeout_seconds: int = 300

class DockerSandbox:
    def __init__(self, config: SandboxConfig):
        self.client = docker.from_env()
        self.config = config

    def run_tests(self, project_path: str, test_command: str) -> TestResult:
        """Run tests in isolated container."""
        container = self.client.containers.run(
            self.config.image,
            command=test_command,
            volumes={
                project_path: {"bind": "/workspace", "mode": "ro"}
            },
            mem_limit=self.config.memory_limit,
            cpu_quota=self.config.cpu_quota,
            network_mode=self.config.network_mode,
            detach=True,
            remove=False  # Keep for log retrieval
        )

        try:
            result = container.wait(timeout=self.config.timeout_seconds)
            logs = container.logs().decode()

            return TestResult(
                passed=result["StatusCode"] == 0,
                output=logs,
                exit_code=result["StatusCode"]
            )
        finally:
            container.remove()
```

**Sandbox Dockerfile:**

```dockerfile
# config/docker/Dockerfile.sandbox
FROM node:20-slim

# Install test runners
RUN npm install -g jest vitest playwright

# Install Python for Python projects
RUN apt-get update && apt-get install -y python3 python3-pip
RUN pip3 install pytest pytest-cov

# Security: Run as non-root
RUN useradd -m sandbox
USER sandbox
WORKDIR /workspace

# No network access (enforced by network_mode: none)
# Read-only project mount (enforced by mode: ro)
```

---

## Build Order Implications

Based on component dependencies, here's the recommended build order:

### Phase 1: Foundation (No agents yet)
1. **Project structure** - Set up Python package structure
2. **Configuration** - Config loading, environment variables
3. **Context Manager** - File-based context reading/writing
4. **State Machine** - Loop states and transitions (no execution)

**Rationale:** These have no external dependencies and establish the foundation.

### Phase 2: Single Integration
5. **GSD Wrapper** - Python subprocess IPC to JS GSD
6. **Basic orchestrator** - Can run JS GSD in autonomous mode

**Rationale:** Validate Python-JS interop before adding complexity.

### Phase 3: LLM Integration
7. **Anthropic Client** - Haiku for routing, Claude for QA
8. **Task Router** - Classification using Haiku
9. **QA Agent** - Test writing and evaluation

**Rationale:** Add LLM capabilities incrementally, starting with simpler uses.

### Phase 4: Design Pipeline
10. **Gemini Client** - API wrapper
11. **Design Agent** - Specs generation
12. **Design-to-Code flow** - Full pipeline integration

**Rationale:** Design Agent is optional for non-UI tasks, so deprioritize.

### Phase 5: Sandbox & Safety
13. **Docker Sandbox** - Isolated test execution
14. **Escalation System** - Human notification and intervention

**Rationale:** Safety features can be stubbed initially, hardened later.

### Phase 6: Polish
15. **CLI** - User-facing interface
16. **Crash recovery** - State restoration from checkpoints
17. **Observability** - Logging, metrics, tracing

---

## Sources

### Primary (HIGH confidence)
- [Google ADK Multi-Agent Patterns](https://developers.googleblog.com/developers-guide-to-multi-agent-patterns-in-adk/) - Sequential Pipeline, Coordinator, Generator-Critic patterns
- [AWS Evaluator Reflect-Refine Patterns](https://docs.aws.amazon.com/prescriptive-guidance/latest/agentic-ai-patterns/evaluator-reflect-refine-loop-patterns.html) - Loop structure, escalation criteria
- [LangGraph State Machine Architecture](https://dev.to/jamesli/langgraph-state-machines-managing-complex-agent-task-flows-in-production-36f4) - State machine patterns for agents
- [Node.js Child Process Documentation](https://nodejs.org/api/child_process.html) - Subprocess IPC reference

### Secondary (MEDIUM confidence)
- [CrewAI Framework 2025 Review](https://latenode.com/blog/ai-frameworks-technical-infrastructure/crewai-framework/crewai-framework-2025-complete-review-of-the-open-source-multi-agent-ai-platform) - Production architecture insights ("deterministic backbone")
- [AutoGen Architecture Documentation](https://microsoft.github.io/autogen/dev//user-guide/core-user-guide/core-concepts/architecture.html) - Runtime environments, agent types
- [OpenAI Agents SDK Review](https://mem0.ai/blog/openai-agents-sdk-review) - Handoffs, guardrails, provider-agnostic design
- [Python-Node.js IPC Patterns](https://dev.to/besworks/inter-process-communication-between-nodejs-and-python-djf) - JSON message passing implementation

### Tertiary (LOW confidence - needs validation)
- [LLM Orchestration Frameworks Survey](https://research.aimultiple.com/llm-orchestration/) - Market overview
- [Docker Python Sandbox](https://github.com/cohere-ai/cohere-terrarium) - Sandbox implementation reference

---

## Metadata

**Confidence breakdown:**
- System structure: HIGH - Well-established patterns from multiple frameworks
- State machine: HIGH - Direct from LangGraph and ADK documentation
- Python-JS IPC: HIGH - Standard subprocess patterns, verified with Node.js docs
- Docker sandboxing: MEDIUM - Multiple implementations exist, specific config needs testing
- Build order: MEDIUM - Logical dependencies clear, actual timing depends on team

**Research date:** 2026-01-20
**Valid until:** 2026-04-20 (3 months - multi-agent patterns evolving but core stable)
