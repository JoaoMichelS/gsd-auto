# Stack Research: Python Multi-LLM Orchestration

**Researched:** 2026-01-20
**Domain:** Multi-LLM orchestration, async Python, Python-Node.js interop
**Overall Confidence:** HIGH

## Executive Summary

For a Python orchestration layer wrapping a Node.js GSD system with multiple LLM providers (Anthropic Claude, Google Gemini), the standard 2025-2026 stack centers on:

1. **Direct SDK usage** over abstraction frameworks (anthropic + google-genai)
2. **asyncio with aiohttp backend** for high-concurrency LLM calls
3. **subprocess/stdin-stdout JSON IPC** for Node.js communication
4. **pydantic for validation**, pydantic-settings for configuration
5. **Docker SDK** for sandboxed test execution

**Primary recommendation:** Use native async SDKs directly with aiohttp backend. Avoid LangChain/LlamaIndex complexity for orchestration-only use cases. Consider pydantic-ai only if you need structured agent abstractions beyond simple LLM calls.

---

## Core Technologies

| Library | Version | Purpose | Rationale | Confidence |
|---------|---------|---------|-----------|------------|
| **Python** | 3.12+ | Runtime | Stable asyncio, good library support. 3.13 has experimental free-threading but 3.12 is production-safe. | HIGH |
| **anthropic** | ^0.76.0 | Claude API SDK | Official Anthropic SDK. Native async support via AsyncAnthropic. Use aiohttp backend for high concurrency. | HIGH |
| **google-genai** | ^1.56.0 | Gemini API SDK | Unified Google GenAI SDK (GA May 2025). Replaces deprecated google-generativeai. Async via `client.aio`. | HIGH |
| **pydantic** | ^2.12.5 | Data validation | Industry standard. Used by both Anthropic and Google SDKs internally. Type-safe schemas for LLM responses. | HIGH |
| **pydantic-settings** | ^2.12.0 | Configuration | Environment variables, .env files, secrets. Integrates with pydantic models. | HIGH |
| **aiohttp** | ^3.11.0 | HTTP client (async) | Superior concurrency performance vs httpx for parallel LLM calls. Use as backend for anthropic SDK. | HIGH |
| **docker** | ^7.1.0 | Container management | Official Docker SDK. Programmatic container lifecycle for sandboxed test execution. | HIGH |

### Installation (Core)

```bash
pip install "anthropic>=0.76.0" "google-genai>=1.56.0" "pydantic>=2.12" "pydantic-settings>=2.12" "aiohttp>=3.11" "docker>=7.1"
```

---

## Supporting Libraries

| Library | Version | Purpose | When to Use | Confidence |
|---------|---------|---------|-------------|------------|
| **aiofiles** | ^25.1.0 | Async file I/O | Reading/writing context files without blocking event loop | HIGH |
| **structlog** | ^25.1.0 | Structured logging | Async-native logging with `ainfo()` methods. Context variables for request tracing. | HIGH |
| **tenacity** | ^9.0.0 | Retry logic | Exponential backoff for LLM API calls. Already a google-genai dependency. | HIGH |
| **httpx** | ^0.28.0 | HTTP client (sync/async) | Fallback for HTTP/2 needs. Note: Use aiohttp for high-concurrency LLM calls. | MEDIUM |
| **anyio** | ^4.8.0 | Async compatibility | Already a dependency of both SDKs. Useful for structured concurrency. | HIGH |

### Installation (Supporting)

```bash
pip install "aiofiles>=25.1" "structlog>=25.1" "tenacity>=9.0"
```

---

## Development Tools

| Library | Version | Purpose | Rationale | Confidence |
|---------|---------|---------|-----------|------------|
| **pytest** | ^8.3.0 | Testing framework | Standard Python testing | HIGH |
| **pytest-asyncio** | ^1.3.0 | Async test support | Required for testing async LLM code | HIGH |
| **pytest-docker** | ^3.2.0 | Docker test fixtures | Spin up containers in tests | MEDIUM |
| **ruff** | ^0.9.0 | Linting + formatting | Fast, replaces flake8/black/isort | HIGH |
| **mypy** | ^1.14.0 | Type checking | Catch type errors. Pydantic has mypy plugin. | HIGH |
| **pre-commit** | ^4.0.0 | Git hooks | Run ruff/mypy before commits | HIGH |

### Installation (Dev)

```bash
pip install --dev "pytest>=8.3" "pytest-asyncio>=1.3" "pytest-docker>=3.2" "ruff>=0.9" "mypy>=1.14" "pre-commit>=4.0"
```

---

## Python-Node.js Interoperability

### Recommended Approach: subprocess with JSON over stdin/stdout

**Confidence:** HIGH

For wrapping the existing JS GSD system, use Python's `subprocess` module with JSON message passing over stdin/stdout.

```python
import asyncio
import json
import sys
from asyncio.subprocess import Process

async def call_gsd_command(command: str, args: dict) -> dict:
    """Execute GSD command via Node.js subprocess."""
    proc: Process = await asyncio.create_subprocess_exec(
        "node",
        "/path/to/gsd/cli.js",
        command,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    # Send JSON input
    input_data = json.dumps(args).encode()
    stdout, stderr = await proc.communicate(input=input_data)

    if proc.returncode != 0:
        raise RuntimeError(f"GSD command failed: {stderr.decode()}")

    return json.loads(stdout.decode())
```

### Key Patterns

1. **JSON delimiter**: Use `\n` (newline) as message delimiter for streaming responses
2. **Flush stdout in Python**: Always call `sys.stdout.flush()` when Python is the child process
3. **Error channel**: Use stderr for errors, stdout for JSON data only
4. **Timeout handling**: Use `asyncio.wait_for()` with reasonable timeouts

### Alternative: python-shell npm package (if Node.js is parent)

If Node.js spawns Python:
```javascript
// Node.js side
const { PythonShell } = require('python-shell');
const pyshell = new PythonShell('orchestrator.py', { mode: 'json' });
pyshell.send({ command: 'run_task', task_id: '123' });
pyshell.on('message', (message) => console.log(message));
```

### What NOT to Use

| Approach | Why to Avoid |
|----------|--------------|
| **ZeroMQ** | Overkill for local IPC. Adds complexity without benefit for single-machine orchestration. |
| **Redis pub/sub** | External dependency. Only needed for distributed multi-machine setups. |
| **HTTP REST between processes** | Unnecessary overhead. stdin/stdout is faster for local communication. |
| **Shared memory** | Complex, error-prone. JSON over pipes is simpler and sufficient for orchestration messages. |

---

## Async Patterns for Concurrent LLM Calls

### Pattern 1: asyncio.gather() for Parallel Calls

```python
import asyncio
from anthropic import AsyncAnthropic, DefaultAioHttpClient
from google.genai import Client

async def parallel_llm_calls():
    # Initialize clients with aiohttp for better concurrency
    anthropic = AsyncAnthropic(http_client=DefaultAioHttpClient())
    gemini = Client()

    # Run multiple LLM calls in parallel
    results = await asyncio.gather(
        anthropic.messages.create(
            model="claude-3-5-haiku-20241022",
            max_tokens=1024,
            messages=[{"role": "user", "content": "Classify this task..."}]
        ),
        gemini.aio.models.generate_content(
            model="gemini-1.5-pro",
            contents="Analyze this UI design..."
        ),
        return_exceptions=True  # Don't fail all if one fails
    )
    return results
```

### Pattern 2: Semaphore for Rate Limiting

```python
import asyncio

class LLMOrchestrator:
    def __init__(self):
        # Limit concurrent calls per provider
        self.anthropic_semaphore = asyncio.Semaphore(5)
        self.gemini_semaphore = asyncio.Semaphore(3)

    async def call_anthropic(self, prompt: str):
        async with self.anthropic_semaphore:
            return await self.client.messages.create(...)
```

### Pattern 3: Structured Concurrency with TaskGroup (Python 3.11+)

```python
async def process_batch(tasks: list[Task]):
    async with asyncio.TaskGroup() as tg:
        for task in tasks:
            tg.create_task(process_task(task))
    # All tasks complete or exception raised
```

### Critical: Use aiohttp Backend for Anthropic SDK

The default httpx backend has poor performance for concurrent requests. Always configure aiohttp:

```python
from anthropic import AsyncAnthropic, DefaultAioHttpClient

# GOOD: aiohttp backend for high concurrency
client = AsyncAnthropic(http_client=DefaultAioHttpClient())

# BAD: default httpx backend struggles with 20+ concurrent requests
client = AsyncAnthropic()  # Don't do this for high concurrency
```

---

## Alternatives Considered

### LLM Frameworks

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| Direct SDKs | **LangChain** | Massive ecosystem but high complexity, 300MB+ dependencies, deprecated abstractions. Overkill for orchestration-only. |
| Direct SDKs | **LlamaIndex** | Great for RAG, but orchestration is not its primary use case. Adds unnecessary complexity. |
| Direct SDKs | **pydantic-ai** | Lightweight, type-safe agents. Good choice IF you need structured tool-calling agents. Consider for v2 if agent complexity grows. |
| Direct SDKs | **LiteLLM** | Unified API across providers. Useful if you need 10+ providers or load balancing. Overkill for 2 providers. |

### Recommendation

For Auto-GSD with only Anthropic + Gemini:
- **Start with direct SDKs** (anthropic + google-genai)
- **Add pydantic-ai** if agent abstractions become valuable
- **Avoid LangChain** unless you need its specific integrations

### HTTP Clients

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| aiohttp | **httpx** | Simpler API, sync+async, HTTP/2. But 50% slower for high concurrency LLM calls. |
| aiohttp | **requests** | Sync only. Not suitable for async orchestration. |

---

## What NOT to Use

| Technology | Why to Avoid | Use Instead |
|------------|--------------|-------------|
| **google-generativeai** | Deprecated Nov 2025. No new features. | google-genai |
| **LangChain (for simple orchestration)** | Massive dependency, complex abstractions, deprecated APIs coexisting with new ones. | Direct SDKs |
| **OpenAI SDK** | Project constraint: no OpenAI for v1 | anthropic, google-genai |
| **Celery** | Heavy task queue. Overkill for LLM orchestration where you need immediate results. | asyncio.TaskGroup |
| **multiprocessing** | GIL workaround not needed for I/O-bound LLM calls. Adds memory overhead. | asyncio |
| **threading** | GIL limits parallelism. asyncio is cleaner for I/O-bound work. | asyncio |
| **FastAPI** | Not needed for CLI orchestrator. Only add if exposing HTTP API later. | Direct CLI |
| **httpx (as primary for high-concurrency LLM)** | Poor performance at 20+ concurrent requests | aiohttp |

---

## Version Compatibility Matrix

| Component | Minimum | Recommended | Maximum Tested | Notes |
|-----------|---------|-------------|----------------|-------|
| Python | 3.10 | 3.12 | 3.13 | 3.12 for stability; 3.13 experimental free-threading |
| anthropic SDK | 0.70.0 | 0.76.0 | latest | aiohttp support added in ~0.70 |
| google-genai SDK | 1.0.0 | 1.56.0 | latest | GA since May 2025 |
| pydantic | 2.0.0 | 2.12.5 | latest | v1 not compatible |
| Docker Engine | 24.0 | 27.0 | latest | SDK 7.1 works with all recent |

### pyproject.toml Example

```toml
[project]
name = "gsd-auto"
version = "0.1.0"
requires-python = ">=3.12"

dependencies = [
    "anthropic>=0.76.0",
    "google-genai>=1.56.0",
    "pydantic>=2.12",
    "pydantic-settings>=2.12",
    "aiohttp>=3.11",
    "aiofiles>=25.1",
    "structlog>=25.1",
    "tenacity>=9.0",
    "docker>=7.1",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.3",
    "pytest-asyncio>=1.3",
    "pytest-docker>=3.2",
    "ruff>=0.9",
    "mypy>=1.14",
    "pre-commit>=4.0",
]
```

---

## Open Questions

1. **MCP Integration**: Should Auto-GSD expose tools via Model Context Protocol for Claude Code integration? (Defer to phase research)

2. **Streaming vs Batch**: For agent responses, prefer streaming for UX or batch for simplicity? (Likely streaming for interactive, batch for autonomous)

3. **State Persistence**: File-based context sharing specified, but format TBD (JSON? SQLite? YAML?)

---

## Sources

### Primary (HIGH Confidence)
- [Anthropic Python SDK GitHub](https://github.com/anthropics/anthropic-sdk-python) - v0.76.0 release, async patterns, aiohttp backend
- [Google GenAI SDK PyPI](https://pypi.org/project/google-genai/) - v1.56.0, GA status, async support
- [Pydantic Settings Docs](https://docs.pydantic.dev/latest/concepts/pydantic_settings/) - v2.12.0, environment configuration
- [Docker SDK for Python](https://docker-py.readthedocs.io/) - v7.1.0, container management
- [pytest-asyncio Docs](https://pytest-asyncio.readthedocs.io/) - v1.3.0, async testing

### Secondary (MEDIUM Confidence)
- [Python asyncio for LLM Concurrency](https://www.newline.co/@zaoyang/python-asyncio-for-llm-concurrency-best-practices--bc079176) - Best practices article
- [httpx vs aiohttp Performance](https://github.com/openai/openai-python/issues/1596) - GitHub issue documenting httpx concurrency problems
- [LangChain vs PydanticAI Comparison](https://medium.com/@finndersen/langchain-vs-pydanticai-for-building-an-ai-agent-e0a059435e9d) - Framework comparison
- [Python-Node.js IPC](https://dev.to/besworks/inter-process-communication-between-nodejs-and-python-djf) - IPC patterns

### Tertiary (LOW Confidence - for validation)
- [LLM Orchestration Frameworks Survey](https://research.aimultiple.com/llm-orchestration/) - Market overview
- [AI Agent Orchestration Frameworks 2025](https://www.kubiya.ai/blog/ai-agent-orchestration-frameworks) - Framework comparison

---

## Metadata

**Research date:** 2026-01-20
**Valid until:** 2026-02-20 (30 days - relatively stable ecosystem)
**Researcher notes:** SDK versions verified via PyPI and GitHub releases. Performance claims for httpx vs aiohttp verified via multiple sources including OpenAI SDK issue tracker.
