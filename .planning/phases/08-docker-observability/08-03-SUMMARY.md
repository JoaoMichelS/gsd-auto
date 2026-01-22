---
phase: 08
plan: 03
title: Metrics Collection Infrastructure
subsystem: observability
tags: [metrics, monitoring, dataclass, contextmanager, observability]

dependency_graph:
  requires:
    - 01-01  # Foundation config
    - 01-02  # Structured logging
    - 02-01  # Exception types
  provides:
    - MetricsCollector class for agent metrics aggregation
    - AgentMetrics dataclass for per-agent tracking
    - track_operation context manager for automatic metrics
  affects:
    - Future agent integrations (qa_agent, design_agent)
    - Dashboard/monitoring tools

tech_stack:
  added: []
  patterns:
    - Dataclass with computed properties
    - Context manager for resource tracking
    - JSON export for persistence

key_files:
  created:
    - src/auto_gsd/metrics.py
    - tests/test_metrics.py
  modified: []

decisions:
  - id: "min_latency_default"
    choice: "Use float('inf') as default min_latency"
    reason: "First record_latency will always update min; serialize to None in to_dict"
  - id: "agent_key_format"
    choice: "Use 'agent_type:agent_id' as collector key"
    reason: "Simple unique key, human-readable for debugging"
  - id: "error_classification_scope"
    choice: "Only TransientError/PermanentError count as errors"
    reason: "Aligns with retry decorator behavior; other exceptions are caller bugs"
  - id: "token_accumulation"
    choice: "Track cache tokens separately from input/output"
    reason: "Supports Claude and Gemini CLI token structures"

metrics:
  duration: ~8 minutes
  completed: 2026-01-22
---

# Phase 8 Plan 3: Metrics Collection Infrastructure Summary

**One-liner:** MetricsCollector aggregates latency/error/token metrics per agent with JSON export and track_operation context manager.

## What Was Built

### Core Components

1. **AgentMetrics dataclass** (metrics.py)
   - Tracks per-agent: latency (total/avg/min/max), errors (transient/permanent), tokens (input/output/cache)
   - Methods: record_latency(), record_error(), record_tokens()
   - Properties: avg_latency_ms, error_rate, total_tokens
   - to_dict() for JSON serialization

2. **MetricsCollector class** (metrics.py)
   - Aggregates metrics across all agent instances
   - Key format: "agent_type:agent_id"
   - record_operation() with structured JSON logging
   - get_summary() with by_agent_type breakdown
   - export_to_file() for JSON persistence
   - clear() to reset all metrics

3. **track_operation context manager** (metrics.py)
   - Automatic latency tracking via start/end timestamps
   - Yields context dict for token population
   - Handles TransientError/PermanentError classification
   - Always records in finally block (even on exception)

### Test Coverage

- 11 AgentMetrics tests
- 11 MetricsCollector tests
- 8 track_operation tests
- 2 integration tests
- **Total: 32 tests passing**

## Files Changed

| File | Lines | Purpose |
|------|-------|---------|
| src/auto_gsd/metrics.py | 428 | Core metrics infrastructure |
| tests/test_metrics.py | 570 | Comprehensive test suite |

## Key Patterns

### track_operation Usage
```python
from auto_gsd.metrics import MetricsCollector, track_operation

collector = MetricsCollector()

with track_operation(collector, "qa", "qa-123") as ctx:
    response = await cli.execute(prompt)
    ctx["input_tokens"] = response.usage.input_tokens
    ctx["output_tokens"] = response.usage.output_tokens
# Latency and tokens automatically recorded
```

### Summary Export
```python
summary = collector.get_summary()
# Returns:
# {
#   "timestamp": "2026-01-22T...",
#   "by_agent_type": {
#     "qa": {"total_operations": N, "total_latency_ms": N, ...}
#   }
# }

collector.export_to_file(Path(".planning/metrics.json"))
```

## Decisions Made

| Decision | Choice | Rationale |
|----------|--------|-----------|
| min_latency default | float("inf") | First record always updates min; None in JSON |
| Agent key format | "agent_type:agent_id" | Simple, human-readable, unique |
| Error classification | Only TransientError/PermanentError | Aligns with retry behavior |
| Token tracking | Separate cache tokens | Supports Claude + Gemini structures |

## Integration Points

### Imports from existing modules:
- `logging.get_logger` for structured JSON logging
- `exceptions.TransientError/PermanentError` for error classification

### Ready for integration with:
- `claude_cli.py` - ClaudeCLIUsage maps to tokens
- `gemini_cli.py` - GeminiCLIUsage maps to tokens
- `qa_agent.py` - Can wrap validate calls
- `design_agent.py` - Can wrap design generation

## Deviations from Plan

None - plan executed exactly as written.

## Verification Results

- [x] All 32 tests pass
- [x] All imports work without error
- [x] export_to_file produces valid JSON
- [x] track_operation correctly classifies TransientError vs PermanentError

## OBS-01 Requirement Status

**OBS-01: Metrics Collection** - SATISFIED

MetricsCollector tracks:
- Latency per agent (total, avg, min, max)
- Error rates (transient vs permanent)
- Token usage (input, output, cache)

Ready for integration with existing agents.

## Next Phase Readiness

Metrics infrastructure complete. Ready for:
1. Integration with QA Agent (wrap validate calls)
2. Integration with Design Agent (wrap generation calls)
3. Dashboard/CLI for metrics visualization (if needed)

---
*Summary generated: 2026-01-22 after 08-03 completion*
