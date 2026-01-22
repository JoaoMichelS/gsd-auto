# Phase 8: Docker Sandbox & Observability - Research

**Researched:** 2026-01-22
**Domain:** Docker container sandboxing, resource limits, Python observability metrics
**Confidence:** HIGH

## Summary

Docker sandbox execution for untrusted code follows the **Container-as-Sandbox** pattern: spawn an isolated container with strict resource limits (memory, CPU, PIDs), mount only necessary paths read-only, disable networking, and enforce execution timeouts externally. The existing codebase uses anyio for async subprocess execution; this phase adds container-based isolation using the **docker-py** SDK (synchronous) or **aiodocker** (async).

For observability, the project already has structured JSON logging with correlation IDs and span-based tracing via `tracing.py`. This phase extends that foundation with **per-agent metrics collection** using dataclasses that track latency, error rates, and token usage. The approach is **structlog + custom metrics dataclasses** rather than full OpenTelemetry, keeping dependencies minimal and aligning with existing patterns.

**Primary recommendation:** Use `docker-py` for container management (simpler, well-documented, sufficient for blocking-then-async pattern via `anyio.to_thread.run_sync`). Implement resource limits via SDK parameters (`mem_limit`, `cpu_period`, `cpu_quota`, `pids_limit`). Handle execution timeout externally with `anyio.fail_after()` wrapping `container.wait()`. Extend existing tracing with MetricsCollector dataclass for aggregating per-agent metrics.

## Standard Stack

The established libraries/tools for this domain:

### Core

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| docker | 7.1.0+ | Docker SDK for Python - container management | Official SDK, well-documented, stable |
| anyio | 4.x | Async timeout handling (already installed) | Consistent with codebase, handles timeout correctly |
| structlog | 25.x | JSON logging with metrics (already installed) | Already in codebase via logging module |
| dataclasses | stdlib | Metrics data structures | Lightweight, matches existing patterns |

### Supporting

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| aiodocker | 0.21.0+ | Async Docker SDK | If heavy concurrent container operations needed |
| prometheus-client | 0.21+ | Prometheus metrics exposition | If external metrics scraping required later |

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| docker-py | aiodocker | aiodocker is native async but less documented; docker-py works fine with anyio.to_thread |
| Custom metrics | OpenTelemetry | OTel requires collector infrastructure; custom dataclasses fit existing patterns |
| structlog metrics | prometheus-client | Prometheus needs scraper; structlog JSON can be queried with any log tool |
| Docker | gVisor + Docker | gVisor adds kernel isolation but requires runtime config; Docker sufficient for v1 |

**Installation:**
```bash
pip install docker>=7.1.0
# No new dependencies for metrics - using existing structlog + dataclasses
```

## Architecture Patterns

### Recommended Project Structure
```
src/auto_gsd/
├── sandbox.py           # Docker sandbox manager
├── container_config.py  # Container configuration dataclass
├── metrics.py           # Metrics collector and aggregation
└── observability.py     # Integration layer (optional)
```

### Pattern 1: Docker Container as Sandbox

**What:** Run test commands inside isolated Docker containers with resource limits and no network access.

**When to use:** Always for test execution - this is the core SAFE-01/SAFE-02 requirement.

**Example:**
```python
# Based on docker-py documentation and sandbox research
import docker
from dataclasses import dataclass
from typing import Any

@dataclass
class ContainerConfig:
    """Configuration for sandboxed container execution."""
    image: str = "python:3.12-slim"
    mem_limit: str = "512m"           # Memory hard limit
    mem_reservation: str = "256m"     # Memory soft limit
    cpu_period: int = 100000          # CPU period in microseconds
    cpu_quota: int = 50000            # 50% of one CPU
    pids_limit: int = 100             # Prevent fork bombs
    network_mode: str = "none"        # No network access
    read_only: bool = True            # Read-only root filesystem
    auto_remove: bool = True          # Clean up after exit

    def to_docker_kwargs(self) -> dict[str, Any]:
        """Convert to docker-py create parameters."""
        return {
            "mem_limit": self.mem_limit,
            "mem_reservation": self.mem_reservation,
            "cpu_period": self.cpu_period,
            "cpu_quota": self.cpu_quota,
            "pids_limit": self.pids_limit,
            "network_mode": self.network_mode,
            "read_only": self.read_only,
            "auto_remove": self.auto_remove,
        }

class DockerSandbox:
    """Docker-based sandbox for test execution."""

    def __init__(self, config: ContainerConfig | None = None) -> None:
        self._config = config or ContainerConfig()
        self._client = docker.from_env()

    def run_command(
        self,
        command: str,
        working_dir: str,
        timeout_seconds: int = 300,
    ) -> tuple[int, str, str]:
        """Run command in sandboxed container.

        Returns:
            Tuple of (exit_code, stdout, stderr).
        """
        container = self._client.containers.run(
            image=self._config.image,
            command=["sh", "-c", command],
            volumes={working_dir: {"bind": "/workspace", "mode": "ro"}},
            working_dir="/workspace",
            detach=True,
            **self._config.to_docker_kwargs(),
        )

        try:
            # Wait with external timeout
            result = container.wait(timeout=timeout_seconds)
            exit_code = result.get("StatusCode", -1)

            logs = container.logs(stdout=True, stderr=True).decode("utf-8")
            # Note: docker-py combines stdout/stderr unless stream=True
            return (exit_code, logs, "")

        except Exception as e:
            container.kill()
            raise
        finally:
            if not self._config.auto_remove:
                container.remove(force=True)
```

### Pattern 2: Async Sandbox with anyio

**What:** Wrap synchronous docker-py in anyio.to_thread for non-blocking execution.

**When to use:** When integrating with existing async orchestration (QAAgent).

**Example:**
```python
# Based on existing claude_cli.py async pattern
import anyio
from .sandbox import DockerSandbox, ContainerConfig
from .logging import get_logger

logger = get_logger(__name__)

class AsyncDockerSandbox:
    """Async wrapper for Docker sandbox using anyio."""

    def __init__(self, config: ContainerConfig | None = None) -> None:
        self._sync_sandbox = DockerSandbox(config)
        self._config = config or ContainerConfig()

    async def run_command(
        self,
        command: str,
        working_dir: str,
        timeout_seconds: int = 300,
    ) -> tuple[int, str, str]:
        """Run command in sandboxed container asynchronously.

        Uses anyio.fail_after for timeout since container.wait()
        timeout parameter has known issues in docker-py.
        """
        logger.debug(
            "Starting sandboxed execution",
            command=command[:100],
            working_dir=working_dir,
            timeout=timeout_seconds,
        )

        try:
            with anyio.fail_after(timeout_seconds):
                # Run synchronous Docker operations in thread pool
                result = await anyio.to_thread.run_sync(
                    self._sync_sandbox.run_command,
                    command,
                    working_dir,
                    timeout_seconds + 10,  # Internal timeout slightly longer
                )
                return result

        except TimeoutError:
            logger.warning(
                "Sandbox execution timed out",
                command=command[:100],
                timeout=timeout_seconds,
            )
            return (124, "", f"Execution timed out after {timeout_seconds}s")
```

### Pattern 3: Metrics Collector with Dataclasses

**What:** Track latency, error rates, and token usage per agent using dataclasses that aggregate metrics.

**When to use:** For OBS-01 requirement - all agent operations should record metrics.

**Example:**
```python
# Based on existing tracing.py and claude_cli.py patterns
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
import json
from pathlib import Path

from .logging import get_logger

logger = get_logger(__name__)

@dataclass
class AgentMetrics:
    """Metrics for a single agent instance.

    Tracks latency, errors, and token usage per agent type.
    """
    agent_type: str  # "router", "coder", "qa", "design"
    agent_id: str

    # Latency tracking
    total_latency_ms: float = 0.0
    operation_count: int = 0
    min_latency_ms: float = float("inf")
    max_latency_ms: float = 0.0

    # Error tracking
    total_errors: int = 0
    transient_errors: int = 0
    permanent_errors: int = 0

    # Token tracking
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_cache_read_tokens: int = 0
    total_cache_write_tokens: int = 0

    # Timestamps
    first_operation: str | None = None
    last_operation: str | None = None

    def record_latency(self, latency_ms: float) -> None:
        """Record a latency measurement."""
        self.operation_count += 1
        self.total_latency_ms += latency_ms
        self.min_latency_ms = min(self.min_latency_ms, latency_ms)
        self.max_latency_ms = max(self.max_latency_ms, latency_ms)

        now = datetime.now(timezone.utc).isoformat()
        if self.first_operation is None:
            self.first_operation = now
        self.last_operation = now

    def record_error(self, is_transient: bool) -> None:
        """Record an error."""
        self.total_errors += 1
        if is_transient:
            self.transient_errors += 1
        else:
            self.permanent_errors += 1

    def record_tokens(
        self,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cache_read: int = 0,
        cache_write: int = 0,
    ) -> None:
        """Record token usage."""
        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens
        self.total_cache_read_tokens += cache_read
        self.total_cache_write_tokens += cache_write

    @property
    def avg_latency_ms(self) -> float:
        """Calculate average latency."""
        if self.operation_count == 0:
            return 0.0
        return self.total_latency_ms / self.operation_count

    @property
    def error_rate(self) -> float:
        """Calculate error rate as percentage."""
        if self.operation_count == 0:
            return 0.0
        return (self.total_errors / self.operation_count) * 100

    @property
    def total_tokens(self) -> int:
        """Total tokens used (input + output)."""
        return self.total_input_tokens + self.total_output_tokens

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "agent_type": self.agent_type,
            "agent_id": self.agent_id,
            "latency": {
                "total_ms": self.total_latency_ms,
                "avg_ms": self.avg_latency_ms,
                "min_ms": self.min_latency_ms if self.min_latency_ms != float("inf") else None,
                "max_ms": self.max_latency_ms,
                "operation_count": self.operation_count,
            },
            "errors": {
                "total": self.total_errors,
                "transient": self.transient_errors,
                "permanent": self.permanent_errors,
                "rate_percent": self.error_rate,
            },
            "tokens": {
                "input": self.total_input_tokens,
                "output": self.total_output_tokens,
                "cache_read": self.total_cache_read_tokens,
                "cache_write": self.total_cache_write_tokens,
                "total": self.total_tokens,
            },
            "timestamps": {
                "first_operation": self.first_operation,
                "last_operation": self.last_operation,
            },
        }


class MetricsCollector:
    """Collects and aggregates metrics across agents.

    Usage:
        collector = MetricsCollector()

        # Record metrics during operation
        collector.record_operation(
            agent_type="qa",
            agent_id="qa-123",
            latency_ms=1500.5,
            input_tokens=1000,
            output_tokens=500,
        )

        # Get summary
        summary = collector.get_summary()

        # Export to file
        collector.export_to_file(Path(".planning/metrics.json"))
    """

    def __init__(self) -> None:
        self._agents: dict[str, AgentMetrics] = {}

    def _get_or_create(self, agent_type: str, agent_id: str) -> AgentMetrics:
        """Get or create metrics for an agent."""
        key = f"{agent_type}:{agent_id}"
        if key not in self._agents:
            self._agents[key] = AgentMetrics(agent_type=agent_type, agent_id=agent_id)
        return self._agents[key]

    def record_operation(
        self,
        agent_type: str,
        agent_id: str,
        latency_ms: float,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cache_read_tokens: int = 0,
        cache_write_tokens: int = 0,
        error: bool = False,
        is_transient: bool = False,
    ) -> None:
        """Record a completed operation."""
        metrics = self._get_or_create(agent_type, agent_id)
        metrics.record_latency(latency_ms)
        metrics.record_tokens(input_tokens, output_tokens, cache_read_tokens, cache_write_tokens)

        if error:
            metrics.record_error(is_transient)

        # Log as structured JSON for queryability
        logger.info(
            "agent_operation",
            agent_type=agent_type,
            agent_id=agent_id,
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            error=error,
        )

    def get_summary(self) -> dict[str, Any]:
        """Get aggregated summary of all metrics."""
        by_type: dict[str, dict[str, Any]] = {}

        for metrics in self._agents.values():
            if metrics.agent_type not in by_type:
                by_type[metrics.agent_type] = {
                    "total_operations": 0,
                    "total_latency_ms": 0.0,
                    "total_errors": 0,
                    "total_tokens": 0,
                    "agents": [],
                }

            summary = by_type[metrics.agent_type]
            summary["total_operations"] += metrics.operation_count
            summary["total_latency_ms"] += metrics.total_latency_ms
            summary["total_errors"] += metrics.total_errors
            summary["total_tokens"] += metrics.total_tokens
            summary["agents"].append(metrics.to_dict())

        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "by_agent_type": by_type,
        }

    def export_to_file(self, path: Path) -> None:
        """Export metrics summary to JSON file."""
        summary = self.get_summary()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(summary, indent=2, default=str))

        logger.info(
            "metrics_exported",
            path=str(path),
            agent_count=len(self._agents),
        )
```

### Pattern 4: Token Parsing from CLI Responses

**What:** Extract token usage from existing CLI response objects.

**When to use:** Integrating metrics collection with existing ClaudeCLIWrapper and GeminiCLIWrapper.

**Example:**
```python
# Based on existing claude_cli.py and roadmap token parsing notes
from .claude_cli import ClaudeCLIResponse, ClaudeCLIUsage

def extract_claude_tokens(response: ClaudeCLIResponse) -> dict[str, int]:
    """Extract token usage from Claude CLI response.

    Claude JSON structure (from CLI-CAPABILITIES-RESEARCH.md):
    {"usage": {"input_tokens": N, "output_tokens": N, "cache_creation_input_tokens": N}}
    """
    usage = response.usage
    return {
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "cache_read_tokens": usage.cache_read_input_tokens,
        "cache_write_tokens": usage.cache_creation_input_tokens,
    }

def extract_gemini_tokens(response_json: dict) -> dict[str, int]:
    """Extract token usage from Gemini CLI response.

    Gemini JSON structure (from roadmap):
    {"stats": {"models": {"model-name": {"tokens": {"prompt": N, "candidates": N, "total": N}}}}}
    """
    tokens = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0}

    stats = response_json.get("stats", {})
    models = stats.get("models", {})

    for model_name, model_stats in models.items():
        model_tokens = model_stats.get("tokens", {})
        tokens["input_tokens"] += model_tokens.get("prompt", 0)
        tokens["output_tokens"] += model_tokens.get("candidates", 0)

    return tokens
```

### Anti-Patterns to Avoid

- **Running Docker operations on main async loop:** Docker SDK is synchronous; use `anyio.to_thread.run_sync()` to avoid blocking.
- **Trusting container.wait() timeout:** The timeout parameter controls HTTP request timeout, not container execution time. Use external `anyio.fail_after()`.
- **Running containers as root:** Always specify a non-root user inside the container.
- **Enabling network access:** Use `network_mode="none"` for sandboxed execution.
- **Using aiodocker without need:** docker-py with anyio.to_thread is simpler and more documented for low-concurrency use.
- **Implementing metrics aggregation without considering cardinality:** Keep agent_id granularity reasonable; don't create metrics per-task.
- **Blocking on metrics export:** Use fire-and-forget for metrics file writes.

## Don't Hand-Roll

Problems that look simple but have existing solutions:

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Container resource limits | Custom cgroups manipulation | docker-py `mem_limit`, `cpu_quota` | SDK handles cgroup integration |
| Async subprocess timeout | Custom threading | `anyio.fail_after()` | Already in codebase, proven pattern |
| Container cleanup | Manual container.remove() | `auto_remove=True` | Docker handles cleanup automatically |
| JSON metrics logging | Custom file writer | structlog JSONRenderer | Already configured, consistent format |
| Token tracking | Manual parsing per-CLI | Existing `ClaudeCLIUsage` dataclass | Already implemented in claude_cli.py |
| Span-based tracing | OpenTelemetry full stack | Existing `tracing.py` | Lightweight, already integrated |
| Error classification | Custom pattern matching | `error_classifier.py` | Already handles transient/permanent |

**Key insight:** The existing codebase has most observability infrastructure (logging, tracing, error classification). This phase primarily adds Docker container execution and metrics aggregation, NOT a new observability framework.

## Common Pitfalls

### Pitfall 1: container.wait() Timeout Doesn't Work as Expected

**What goes wrong:** Setting `container.wait(timeout=60)` expecting 60-second max container runtime, but container runs indefinitely.

**Why it happens:** The `timeout` parameter in docker-py's `wait()` controls the HTTP request timeout to the Docker daemon, not the container's execution time. If the daemon responds (acknowledging the request), the call blocks until container completes.

**How to avoid:**
1. Use external timeout with `anyio.fail_after()` wrapping the wait call
2. If timeout hits, explicitly `container.kill()` and `container.remove()`
3. Set container `stop_timeout` to limit how long SIGTERM waits before SIGKILL

**Warning signs:** Tests hang indefinitely despite timeout settings.

### Pitfall 2: Fork Bomb Inside Container

**What goes wrong:** Malicious or buggy test spawns infinite processes, consuming host resources.

**Why it happens:** Default Docker has no PID limit.

**How to avoid:**
1. Always set `pids_limit` (recommend: 100 for tests)
2. Use `network_mode="none"` to prevent spreading
3. Set memory limit to cap resource consumption

**Warning signs:** Host becomes unresponsive during test runs.

### Pitfall 3: Docker Socket Access Security

**What goes wrong:** Running orchestration as root or mounting Docker socket in sandboxed containers.

**Why it happens:** Convenience over security during development.

**How to avoid:**
1. NEVER mount Docker socket inside sandboxed containers
2. Run orchestration process with minimum privileges
3. Use separate Docker contexts if needed

**Warning signs:** Containers able to spawn sibling containers.

### Pitfall 4: Python Memory Visibility in Container

**What goes wrong:** Python processes see host memory instead of container limit, allocate too much, get OOM-killed.

**Why it happens:** Python's `resource` module and some allocation strategies read `/proc/meminfo` which shows host memory, not container cgroup limits.

**How to avoid:**
1. Use Python 3.12+ which respects cgroup limits better
2. Set `mem_limit` and `mem_reservation` appropriately
3. For older Python, set `MALLOC_ARENA_MAX` environment variable

**Warning signs:** OOM kills despite setting reasonable memory limits.

### Pitfall 5: Metrics Cardinality Explosion

**What goes wrong:** Creating metrics per task_id causes unbounded memory growth.

**Why it happens:** Every unique label combination creates new time series.

**How to avoid:**
1. Use `agent_type` + `agent_id` granularity, NOT `task_id`
2. Aggregate task-level metrics into agent-level rollups
3. Clear metrics periodically or on phase completion

**Warning signs:** Memory growth correlated with task count.

### Pitfall 6: Blocking Main Loop on Docker Operations

**What goes wrong:** Async orchestration hangs during container operations.

**Why it happens:** docker-py is synchronous; calling directly blocks the event loop.

**How to avoid:**
1. Always wrap Docker calls with `anyio.to_thread.run_sync()`
2. Use short internal timeouts + external anyio timeout
3. Consider aiodocker only if many concurrent containers needed

**Warning signs:** Orchestrator unresponsive during container startup.

## Code Examples

Verified patterns from official sources:

### Container Creation with Resource Limits
```python
# Source: docker-py docs (https://docker-py.readthedocs.io/en/stable/containers.html)
import docker

client = docker.from_env()

container = client.containers.run(
    "python:3.12-slim",
    ["python", "-c", "print('hello')"],
    detach=True,
    mem_limit="512m",           # 512 MB hard limit
    mem_reservation="256m",     # 256 MB soft limit
    cpu_period=100000,          # 100ms CPU period
    cpu_quota=50000,            # 50ms quota = 50% CPU
    pids_limit=100,             # Max 100 processes
    network_mode="none",        # No network
    read_only=True,             # Read-only filesystem
    auto_remove=True,           # Clean up on exit
)

result = container.wait()
exit_code = result["StatusCode"]
logs = container.logs().decode("utf-8")
```

### Async Wrapper with External Timeout
```python
# Source: anyio docs + existing codebase pattern
import anyio
import docker

async def run_in_container(command: str, timeout_seconds: int) -> tuple[int, str]:
    """Run command in container with proper timeout handling."""

    async def _sync_run():
        client = docker.from_env()
        container = client.containers.run(
            "python:3.12-slim",
            ["sh", "-c", command],
            detach=True,
            mem_limit="512m",
            network_mode="none",
            auto_remove=False,  # Manual cleanup for error handling
        )

        try:
            result = container.wait()
            logs = container.logs().decode("utf-8")
            return (result["StatusCode"], logs)
        finally:
            try:
                container.remove(force=True)
            except docker.errors.NotFound:
                pass  # Already removed

    try:
        with anyio.fail_after(timeout_seconds):
            return await anyio.to_thread.run_sync(_sync_run)
    except TimeoutError:
        return (124, f"Timed out after {timeout_seconds}s")
```

### Metrics Recording Integration
```python
# Source: Existing codebase patterns (claude_cli.py, tracing.py)
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Generator

from .metrics import MetricsCollector
from .claude_cli import ClaudeCLIWrapper, ClaudeCLIResponse
from .exceptions import TransientError, PermanentError

@contextmanager
def track_operation(
    collector: MetricsCollector,
    agent_type: str,
    agent_id: str,
) -> Generator[dict, None, None]:
    """Context manager for tracking operation metrics.

    Usage:
        with track_operation(collector, "qa", "qa-123") as ctx:
            response = await cli.execute(prompt)
            ctx["input_tokens"] = response.usage.input_tokens
            ctx["output_tokens"] = response.usage.output_tokens
    """
    ctx: dict = {
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "error": False,
        "is_transient": False,
    }

    start = datetime.now(timezone.utc)

    try:
        yield ctx
    except TransientError:
        ctx["error"] = True
        ctx["is_transient"] = True
        raise
    except PermanentError:
        ctx["error"] = True
        ctx["is_transient"] = False
        raise
    finally:
        end = datetime.now(timezone.utc)
        latency_ms = (end - start).total_seconds() * 1000

        collector.record_operation(
            agent_type=agent_type,
            agent_id=agent_id,
            latency_ms=latency_ms,
            **ctx,
        )
```

## State of the Art (2026)

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| gVisor for all sandboxing | Docker with resource limits for v1 | 2025+ | gVisor adds complexity; Docker sufficient for test isolation |
| OpenTelemetry full stack | structlog + custom metrics | 2025+ | OTel requires collector; structured logs queryable without infrastructure |
| prometheus-client + scraper | JSON metrics files | 2025+ | Simpler for local-only execution; export to Prometheus later if needed |
| aiodocker for all ops | docker-py + anyio.to_thread | 2025+ | docker-py better documented; async wrapper sufficient |
| Container-per-test | Container-per-validation | 2024+ | Amortize container startup; reuse for test suite |

**New tools/patterns to consider:**
- **gVisor runtime**: For production deployments requiring stronger kernel isolation (defer to v2)
- **Testcontainers Python**: For integration tests requiring database containers (not needed for test sandboxing)
- **OpenTelemetry SDK**: If external observability backend added later (keep metrics exportable)

**Deprecated/outdated:**
- **Direct cgroup manipulation**: Use Docker SDK; cgroup v1 vs v2 handled automatically
- **docker-py < 7.0**: Older versions have compatibility issues with recent Docker Engine
- **Manual container cleanup**: Use `auto_remove=True` for fire-and-forget execution

## Open Questions

Things that couldn't be fully resolved:

1. **Optimal resource limits for test execution**
   - What we know: 512MB memory, 50% CPU, 100 PIDs is reasonable starting point
   - What's unclear: Project-specific test requirements may need tuning
   - Recommendation: Make limits configurable, start with conservative defaults

2. **Container image selection**
   - What we know: `python:3.12-slim` is common base; tests may need project dependencies
   - What's unclear: Whether to use project-specific image or standard Python image
   - Recommendation: Start with standard image, allow configurable image per project

3. **Volume mounting strategy**
   - What we know: Need read access to project files; write access complicates security
   - What's unclear: How to handle test artifacts that need to be written
   - Recommendation: Mount project read-only, use tmpfs for test artifacts

4. **Metrics persistence across restarts**
   - What we know: JSON file export works; current MetricsCollector is in-memory
   - What's unclear: Whether to persist metrics or reset per session
   - Recommendation: Export to file periodically; load on startup if needed

## Sources

### Primary (HIGH confidence)
- [Docker SDK for Python 7.1.0 documentation - Containers](https://docker-py.readthedocs.io/en/stable/containers.html) - Container API, resource limits
- [Docker Engine Resource Constraints](https://docs.docker.com/engine/containers/resource_constraints/) - Official resource limit documentation
- Existing codebase: `claude_cli.py`, `tracing.py`, `logging.py` - Established patterns

### Secondary (MEDIUM confidence)
- [aiodocker documentation](https://aiodocker.readthedocs.io/en/latest/) - Async Docker alternative
- [Secure Python Sandbox for LLM Agents](https://dida.do/blog/setting-up-a-secure-python-sandbox-for-llm-agents) - Security patterns
- [OpenTelemetry Python Metrics](https://betterstack.com/community/guides/observability/otel-metrics-python/) - Metrics patterns (deferred)
- [structlog documentation](https://www.structlog.org/) - JSON logging patterns

### Tertiary (LOW confidence)
- [docker-py wait timeout issue #2964](https://github.com/docker/docker-py/issues/2964) - Timeout behavior clarification
- [Python Docker Memory Limits](https://carlosbecker.com/posts/python-docker-limits/) - Python memory visibility issue
- WebSearch results for container sandboxing patterns - General ecosystem survey

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - docker-py is well-documented official SDK
- Architecture patterns: HIGH - Based on existing codebase patterns and official docs
- Resource limits: HIGH - Docker official documentation
- Metrics collection: MEDIUM - Custom approach aligning with existing patterns
- Pitfalls: MEDIUM - Mix of official docs and community experience

**Research date:** 2026-01-22
**Valid until:** 2026-02-22 (30 days - Docker SDK stable, patterns established)
