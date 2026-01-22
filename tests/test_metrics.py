"""Tests for metrics collection infrastructure.

Tests AgentMetrics, MetricsCollector, and track_operation context manager.
"""
import json
import pytest
from pathlib import Path
from unittest.mock import patch

from auto_gsd.metrics import AgentMetrics, MetricsCollector, track_operation
from auto_gsd.exceptions import TransientError, PermanentError


# ============================================================================
# AgentMetrics Tests
# ============================================================================


class TestAgentMetrics:
    """Test AgentMetrics dataclass."""

    def test_initial_state_has_zero_values(self) -> None:
        """New AgentMetrics has zero values for all metrics."""
        metrics = AgentMetrics(agent_type="qa", agent_id="qa-001")

        assert metrics.agent_type == "qa"
        assert metrics.agent_id == "qa-001"
        assert metrics.total_latency_ms == 0.0
        assert metrics.operation_count == 0
        assert metrics.min_latency_ms == float("inf")
        assert metrics.max_latency_ms == 0.0
        assert metrics.total_errors == 0
        assert metrics.transient_errors == 0
        assert metrics.permanent_errors == 0
        assert metrics.total_input_tokens == 0
        assert metrics.total_output_tokens == 0
        assert metrics.total_cache_read_tokens == 0
        assert metrics.total_cache_write_tokens == 0
        assert metrics.first_operation is None
        assert metrics.last_operation is None

    def test_record_latency_updates_all_fields(self) -> None:
        """record_latency updates count, total, min, max, and timestamps."""
        metrics = AgentMetrics(agent_type="coder", agent_id="coder-001")

        metrics.record_latency(100.0)
        assert metrics.operation_count == 1
        assert metrics.total_latency_ms == 100.0
        assert metrics.min_latency_ms == 100.0
        assert metrics.max_latency_ms == 100.0
        assert metrics.first_operation is not None
        assert metrics.last_operation is not None

        metrics.record_latency(50.0)
        assert metrics.operation_count == 2
        assert metrics.total_latency_ms == 150.0
        assert metrics.min_latency_ms == 50.0
        assert metrics.max_latency_ms == 100.0

        metrics.record_latency(200.0)
        assert metrics.operation_count == 3
        assert metrics.total_latency_ms == 350.0
        assert metrics.min_latency_ms == 50.0
        assert metrics.max_latency_ms == 200.0

    def test_record_error_increments_transient_counter(self) -> None:
        """record_error with is_transient=True increments transient counter."""
        metrics = AgentMetrics(agent_type="router", agent_id="router-001")

        metrics.record_error(is_transient=True)
        assert metrics.total_errors == 1
        assert metrics.transient_errors == 1
        assert metrics.permanent_errors == 0

        metrics.record_error(is_transient=True)
        assert metrics.total_errors == 2
        assert metrics.transient_errors == 2
        assert metrics.permanent_errors == 0

    def test_record_error_increments_permanent_counter(self) -> None:
        """record_error with is_transient=False increments permanent counter."""
        metrics = AgentMetrics(agent_type="design", agent_id="design-001")

        metrics.record_error(is_transient=False)
        assert metrics.total_errors == 1
        assert metrics.transient_errors == 0
        assert metrics.permanent_errors == 1

        metrics.record_error(is_transient=False)
        assert metrics.total_errors == 2
        assert metrics.transient_errors == 0
        assert metrics.permanent_errors == 2

    def test_record_error_mixed(self) -> None:
        """record_error correctly tracks mixed transient and permanent errors."""
        metrics = AgentMetrics(agent_type="qa", agent_id="qa-002")

        metrics.record_error(is_transient=True)
        metrics.record_error(is_transient=False)
        metrics.record_error(is_transient=True)

        assert metrics.total_errors == 3
        assert metrics.transient_errors == 2
        assert metrics.permanent_errors == 1

    def test_record_tokens_accumulates(self) -> None:
        """record_tokens accumulates all token counts."""
        metrics = AgentMetrics(agent_type="coder", agent_id="coder-002")

        metrics.record_tokens(input_tokens=100, output_tokens=50)
        assert metrics.total_input_tokens == 100
        assert metrics.total_output_tokens == 50
        assert metrics.total_cache_read_tokens == 0
        assert metrics.total_cache_write_tokens == 0

        metrics.record_tokens(input_tokens=200, output_tokens=100, cache_read=50, cache_write=25)
        assert metrics.total_input_tokens == 300
        assert metrics.total_output_tokens == 150
        assert metrics.total_cache_read_tokens == 50
        assert metrics.total_cache_write_tokens == 25

    def test_avg_latency_ms_calculation(self) -> None:
        """avg_latency_ms calculates correctly."""
        metrics = AgentMetrics(agent_type="qa", agent_id="qa-003")

        # No operations - should be 0
        assert metrics.avg_latency_ms == 0.0

        metrics.record_latency(100.0)
        assert metrics.avg_latency_ms == 100.0

        metrics.record_latency(200.0)
        assert metrics.avg_latency_ms == 150.0  # (100 + 200) / 2

        metrics.record_latency(300.0)
        assert metrics.avg_latency_ms == 200.0  # (100 + 200 + 300) / 3

    def test_error_rate_calculation(self) -> None:
        """error_rate calculates correctly as percentage."""
        metrics = AgentMetrics(agent_type="router", agent_id="router-002")

        # No operations - should be 0
        assert metrics.error_rate == 0.0

        # Simulate 10 operations with 2 errors
        for _ in range(10):
            metrics.record_latency(100.0)
        metrics.record_error(is_transient=True)
        metrics.record_error(is_transient=False)

        assert metrics.error_rate == 20.0  # 2 errors / 10 operations * 100

    def test_total_tokens_property(self) -> None:
        """total_tokens returns sum of input and output tokens."""
        metrics = AgentMetrics(agent_type="design", agent_id="design-002")

        assert metrics.total_tokens == 0

        metrics.record_tokens(input_tokens=1000, output_tokens=500)
        assert metrics.total_tokens == 1500

        metrics.record_tokens(input_tokens=500, output_tokens=250, cache_read=100)
        assert metrics.total_tokens == 2250  # cache tokens not included

    def test_to_dict_serializes_all_fields(self) -> None:
        """to_dict serializes all fields correctly."""
        metrics = AgentMetrics(agent_type="qa", agent_id="qa-004")
        metrics.record_latency(100.0)
        metrics.record_latency(200.0)
        metrics.record_error(is_transient=True)
        metrics.record_tokens(input_tokens=1000, output_tokens=500, cache_read=50, cache_write=25)

        result = metrics.to_dict()

        assert result["agent_type"] == "qa"
        assert result["agent_id"] == "qa-004"
        assert result["latency"]["total_ms"] == 300.0
        assert result["latency"]["avg_ms"] == 150.0
        assert result["latency"]["min_ms"] == 100.0
        assert result["latency"]["max_ms"] == 200.0
        assert result["latency"]["operation_count"] == 2
        assert result["errors"]["total"] == 1
        assert result["errors"]["transient"] == 1
        assert result["errors"]["permanent"] == 0
        assert result["errors"]["rate_percent"] == 50.0  # 1 error / 2 operations * 100
        assert result["tokens"]["input"] == 1000
        assert result["tokens"]["output"] == 500
        assert result["tokens"]["cache_read"] == 50
        assert result["tokens"]["cache_write"] == 25
        assert result["tokens"]["total"] == 1500
        assert result["timestamps"]["first_operation"] is not None
        assert result["timestamps"]["last_operation"] is not None

    def test_to_dict_handles_no_operations(self) -> None:
        """to_dict handles case with no operations (min_latency is inf)."""
        metrics = AgentMetrics(agent_type="coder", agent_id="coder-003")

        result = metrics.to_dict()

        assert result["latency"]["min_ms"] is None  # inf converted to None
        assert result["latency"]["operation_count"] == 0
        assert result["errors"]["rate_percent"] == 0.0
        assert result["timestamps"]["first_operation"] is None


# ============================================================================
# MetricsCollector Tests
# ============================================================================


class TestMetricsCollector:
    """Test MetricsCollector class."""

    def test_get_or_create_returns_same_instance(self) -> None:
        """_get_or_create returns same instance for same key."""
        collector = MetricsCollector()

        metrics1 = collector._get_or_create("qa", "qa-001")
        metrics2 = collector._get_or_create("qa", "qa-001")

        assert metrics1 is metrics2

    def test_get_or_create_different_instances_for_different_keys(self) -> None:
        """_get_or_create returns different instances for different keys."""
        collector = MetricsCollector()

        metrics1 = collector._get_or_create("qa", "qa-001")
        metrics2 = collector._get_or_create("qa", "qa-002")
        metrics3 = collector._get_or_create("coder", "qa-001")

        assert metrics1 is not metrics2
        assert metrics1 is not metrics3
        assert metrics2 is not metrics3

    def test_record_operation_creates_new_metrics(self) -> None:
        """record_operation creates new AgentMetrics if needed."""
        collector = MetricsCollector()

        collector.record_operation("qa", "qa-001", latency_ms=100.0)

        metrics = collector.get_agent_metrics("qa", "qa-001")
        assert metrics is not None
        assert metrics.operation_count == 1

    def test_record_operation_updates_existing_metrics(self) -> None:
        """record_operation updates existing AgentMetrics."""
        collector = MetricsCollector()

        collector.record_operation("coder", "coder-001", latency_ms=100.0)
        collector.record_operation("coder", "coder-001", latency_ms=200.0, input_tokens=500)

        metrics = collector.get_agent_metrics("coder", "coder-001")
        assert metrics is not None
        assert metrics.operation_count == 2
        assert metrics.total_latency_ms == 300.0
        assert metrics.total_input_tokens == 500

    def test_record_operation_with_error(self) -> None:
        """record_operation records errors correctly."""
        collector = MetricsCollector()

        collector.record_operation("router", "router-001", latency_ms=100.0, error=True, is_transient=True)
        collector.record_operation("router", "router-001", latency_ms=200.0, error=True, is_transient=False)
        collector.record_operation("router", "router-001", latency_ms=300.0)

        metrics = collector.get_agent_metrics("router", "router-001")
        assert metrics is not None
        assert metrics.total_errors == 2
        assert metrics.transient_errors == 1
        assert metrics.permanent_errors == 1

    def test_record_operation_with_tokens(self) -> None:
        """record_operation records token usage correctly."""
        collector = MetricsCollector()

        collector.record_operation(
            "qa",
            "qa-002",
            latency_ms=100.0,
            input_tokens=1000,
            output_tokens=500,
            cache_read_tokens=50,
            cache_write_tokens=25,
        )

        metrics = collector.get_agent_metrics("qa", "qa-002")
        assert metrics is not None
        assert metrics.total_input_tokens == 1000
        assert metrics.total_output_tokens == 500
        assert metrics.total_cache_read_tokens == 50
        assert metrics.total_cache_write_tokens == 25

    def test_get_agent_metrics_returns_none_for_unknown(self) -> None:
        """get_agent_metrics returns None for unknown agent."""
        collector = MetricsCollector()

        metrics = collector.get_agent_metrics("nonexistent", "unknown")
        assert metrics is None

    def test_get_summary_aggregates_by_agent_type(self) -> None:
        """get_summary aggregates metrics by agent_type."""
        collector = MetricsCollector()

        # QA agents
        collector.record_operation("qa", "qa-001", latency_ms=100.0, input_tokens=500, output_tokens=250)
        collector.record_operation("qa", "qa-002", latency_ms=200.0, input_tokens=500, output_tokens=250, error=True, is_transient=True)

        # Coder agents
        collector.record_operation("coder", "coder-001", latency_ms=300.0, input_tokens=1000, output_tokens=500)

        summary = collector.get_summary()

        assert "timestamp" in summary
        assert "by_agent_type" in summary

        qa_summary = summary["by_agent_type"]["qa"]
        assert qa_summary["total_operations"] == 2
        assert qa_summary["total_latency_ms"] == 300.0
        assert qa_summary["total_errors"] == 1
        assert qa_summary["total_tokens"] == 1500
        assert len(qa_summary["agents"]) == 2

        coder_summary = summary["by_agent_type"]["coder"]
        assert coder_summary["total_operations"] == 1
        assert coder_summary["total_latency_ms"] == 300.0
        assert coder_summary["total_errors"] == 0
        assert coder_summary["total_tokens"] == 1500
        assert len(coder_summary["agents"]) == 1

    def test_export_to_file_creates_valid_json(self, tmp_path: Path) -> None:
        """export_to_file creates valid JSON file."""
        collector = MetricsCollector()
        collector.record_operation("qa", "qa-001", latency_ms=100.0, input_tokens=500, output_tokens=250)

        output_file = tmp_path / "metrics.json"
        collector.export_to_file(output_file)

        assert output_file.exists()

        # Verify it's valid JSON
        content = output_file.read_text()
        data = json.loads(content)

        assert "timestamp" in data
        assert "by_agent_type" in data
        assert "qa" in data["by_agent_type"]

    def test_export_to_file_creates_parent_directories(self, tmp_path: Path) -> None:
        """export_to_file creates parent directories if needed."""
        collector = MetricsCollector()
        collector.record_operation("qa", "qa-001", latency_ms=100.0)

        output_file = tmp_path / "nested" / "dir" / "metrics.json"
        collector.export_to_file(output_file)

        assert output_file.exists()

    def test_clear_resets_all_metrics(self) -> None:
        """clear() resets all metrics."""
        collector = MetricsCollector()
        collector.record_operation("qa", "qa-001", latency_ms=100.0)
        collector.record_operation("coder", "coder-001", latency_ms=200.0)

        collector.clear()

        assert collector.get_agent_metrics("qa", "qa-001") is None
        assert collector.get_agent_metrics("coder", "coder-001") is None
        assert collector.get_summary()["by_agent_type"] == {}


# ============================================================================
# track_operation Tests
# ============================================================================


class TestTrackOperation:
    """Test track_operation context manager."""

    def test_records_latency_automatically(self) -> None:
        """track_operation records latency automatically."""
        collector = MetricsCollector()

        with track_operation(collector, "qa", "qa-001"):
            pass  # Minimal operation

        metrics = collector.get_agent_metrics("qa", "qa-001")
        assert metrics is not None
        assert metrics.operation_count == 1
        assert metrics.total_latency_ms > 0  # Should have some latency

    def test_yields_context_dict_for_token_population(self) -> None:
        """track_operation yields context dict for caller to populate."""
        collector = MetricsCollector()

        with track_operation(collector, "coder", "coder-001") as ctx:
            ctx["input_tokens"] = 1000
            ctx["output_tokens"] = 500
            ctx["cache_read_tokens"] = 50
            ctx["cache_write_tokens"] = 25

        metrics = collector.get_agent_metrics("coder", "coder-001")
        assert metrics is not None
        assert metrics.total_input_tokens == 1000
        assert metrics.total_output_tokens == 500
        assert metrics.total_cache_read_tokens == 50
        assert metrics.total_cache_write_tokens == 25

    def test_records_transient_error(self) -> None:
        """track_operation records TransientError as transient."""
        collector = MetricsCollector()

        with pytest.raises(TransientError):
            with track_operation(collector, "router", "router-001"):
                raise TransientError("Rate limit exceeded")

        metrics = collector.get_agent_metrics("router", "router-001")
        assert metrics is not None
        assert metrics.total_errors == 1
        assert metrics.transient_errors == 1
        assert metrics.permanent_errors == 0

    def test_records_permanent_error(self) -> None:
        """track_operation records PermanentError as permanent."""
        collector = MetricsCollector()

        with pytest.raises(PermanentError):
            with track_operation(collector, "design", "design-001"):
                raise PermanentError("Invalid API key")

        metrics = collector.get_agent_metrics("design", "design-001")
        assert metrics is not None
        assert metrics.total_errors == 1
        assert metrics.transient_errors == 0
        assert metrics.permanent_errors == 1

    def test_records_in_finally_even_on_exception(self) -> None:
        """track_operation records metrics even when exception raised."""
        collector = MetricsCollector()

        with pytest.raises(TransientError):
            with track_operation(collector, "qa", "qa-002") as ctx:
                ctx["input_tokens"] = 500
                ctx["output_tokens"] = 250
                raise TransientError("Timeout")

        metrics = collector.get_agent_metrics("qa", "qa-002")
        assert metrics is not None
        assert metrics.operation_count == 1
        assert metrics.total_input_tokens == 500
        assert metrics.total_output_tokens == 250
        assert metrics.total_errors == 1

    def test_successful_operation_recorded_correctly(self) -> None:
        """track_operation records successful operation with no error."""
        collector = MetricsCollector()

        with track_operation(collector, "coder", "coder-002") as ctx:
            ctx["input_tokens"] = 2000
            ctx["output_tokens"] = 1000

        metrics = collector.get_agent_metrics("coder", "coder-002")
        assert metrics is not None
        assert metrics.operation_count == 1
        assert metrics.total_errors == 0
        assert metrics.total_input_tokens == 2000
        assert metrics.total_output_tokens == 1000

    def test_multiple_operations_accumulate(self) -> None:
        """Multiple track_operation calls accumulate metrics."""
        collector = MetricsCollector()

        with track_operation(collector, "qa", "qa-003") as ctx:
            ctx["input_tokens"] = 500

        with track_operation(collector, "qa", "qa-003") as ctx:
            ctx["input_tokens"] = 500

        with pytest.raises(TransientError):
            with track_operation(collector, "qa", "qa-003"):
                raise TransientError("Error")

        metrics = collector.get_agent_metrics("qa", "qa-003")
        assert metrics is not None
        assert metrics.operation_count == 3
        assert metrics.total_input_tokens == 1000
        assert metrics.total_errors == 1

    def test_non_auto_gsd_exceptions_not_marked_as_error(self) -> None:
        """Non-AutoGSD exceptions are not marked as errors in context."""
        collector = MetricsCollector()

        with pytest.raises(ValueError):
            with track_operation(collector, "qa", "qa-004"):
                raise ValueError("Some other error")

        metrics = collector.get_agent_metrics("qa", "qa-004")
        assert metrics is not None
        assert metrics.total_errors == 0  # Only TransientError/PermanentError count


# ============================================================================
# Integration Tests
# ============================================================================


class TestMetricsIntegration:
    """Integration tests for metrics system."""

    def test_full_workflow(self, tmp_path: Path) -> None:
        """Test complete workflow: record operations, get summary, export."""
        collector = MetricsCollector()

        # Simulate QA agent operations
        for i in range(5):
            with track_operation(collector, "qa", "qa-001") as ctx:
                ctx["input_tokens"] = 100
                ctx["output_tokens"] = 50

        # Simulate one QA error
        with pytest.raises(TransientError):
            with track_operation(collector, "qa", "qa-001"):
                raise TransientError("Rate limit")

        # Simulate Coder agent operations
        for i in range(3):
            with track_operation(collector, "coder", "coder-001") as ctx:
                ctx["input_tokens"] = 500
                ctx["output_tokens"] = 250

        # Get summary
        summary = collector.get_summary()

        qa = summary["by_agent_type"]["qa"]
        assert qa["total_operations"] == 6  # 5 + 1 error
        assert qa["total_errors"] == 1
        assert qa["total_tokens"] == 750  # (100+50) * 5

        coder = summary["by_agent_type"]["coder"]
        assert coder["total_operations"] == 3
        assert coder["total_errors"] == 0
        assert coder["total_tokens"] == 2250  # (500+250) * 3

        # Export
        output_file = tmp_path / "full_metrics.json"
        collector.export_to_file(output_file)

        # Verify export
        data = json.loads(output_file.read_text())
        assert "qa" in data["by_agent_type"]
        assert "coder" in data["by_agent_type"]

    def test_collector_with_multiple_agent_types(self) -> None:
        """Test collector handles all agent types."""
        collector = MetricsCollector()

        agent_types = ["router", "coder", "qa", "design"]

        for agent_type in agent_types:
            collector.record_operation(
                agent_type,
                f"{agent_type}-001",
                latency_ms=100.0,
                input_tokens=500,
            )

        summary = collector.get_summary()

        assert len(summary["by_agent_type"]) == 4
        for agent_type in agent_types:
            assert agent_type in summary["by_agent_type"]
