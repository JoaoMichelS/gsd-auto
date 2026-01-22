"""Tests for span-based tracing."""
import json
import time
import pytest

from auto_gsd.tracing import (
    Span,
    trace_span,
    get_current_span,
    set_current_span,
)


@pytest.fixture
def anyio_backend():
    return "asyncio"


class TestSpan:
    """Tests for Span dataclass."""

    def test_span_creation_with_defaults(self):
        """Span created with required fields gets proper defaults."""
        span = Span(span_id="abc12345", name="test_op")

        assert span.span_id == "abc12345"
        assert span.name == "test_op"
        assert span.parent_id is None
        assert span.start_time is not None  # Has default
        assert span.end_time is None
        assert span.attributes == {}
        assert span.events == []

    def test_span_creation_with_all_fields(self):
        """Span created with all fields preserves values."""
        span = Span(
            span_id="abc12345",
            name="test_op",
            parent_id="parent01",
            start_time="2026-01-22T01:00:00+00:00",
            attributes={"key": "value"},
        )

        assert span.parent_id == "parent01"
        assert span.start_time == "2026-01-22T01:00:00+00:00"
        assert span.attributes == {"key": "value"}

    def test_add_event(self):
        """add_event appends timestamped event to span."""
        span = Span(span_id="abc12345", name="test_op")

        span.add_event("checkpoint", phase="validation")

        assert len(span.events) == 1
        event = span.events[0]
        assert event["name"] == "checkpoint"
        assert event["phase"] == "validation"
        assert "timestamp" in event

    def test_add_multiple_events(self):
        """Multiple events can be added to span."""
        span = Span(span_id="abc12345", name="test_op")

        span.add_event("start")
        span.add_event("middle", step=2)
        span.add_event("end")

        assert len(span.events) == 3
        assert span.events[0]["name"] == "start"
        assert span.events[1]["name"] == "middle"
        assert span.events[1]["step"] == 2
        assert span.events[2]["name"] == "end"

    def test_end_sets_end_time(self):
        """end() sets the end_time field."""
        span = Span(span_id="abc12345", name="test_op")

        assert span.end_time is None

        span.end()

        assert span.end_time is not None

    def test_duration_ms_before_end_returns_none(self):
        """duration_ms returns None if span is not ended."""
        span = Span(span_id="abc12345", name="test_op")

        assert span.duration_ms() is None

    def test_duration_ms_after_end(self):
        """duration_ms calculates correct duration after end."""
        span = Span(
            span_id="abc12345",
            name="test_op",
            start_time="2026-01-22T01:00:00+00:00",
        )
        span.end_time = "2026-01-22T01:00:01+00:00"  # 1 second later

        duration = span.duration_ms()

        assert duration == 1000.0  # 1000 milliseconds

    def test_duration_ms_small_duration(self):
        """duration_ms handles small durations correctly."""
        span = Span(
            span_id="abc12345",
            name="test_op",
            start_time="2026-01-22T01:00:00.000000+00:00",
        )
        span.end_time = "2026-01-22T01:00:00.050000+00:00"  # 50ms later

        duration = span.duration_ms()

        assert abs(duration - 50.0) < 0.01  # 50 milliseconds

    def test_to_dict_serialization(self):
        """to_dict returns complete dictionary representation."""
        span = Span(
            span_id="abc12345",
            name="test_op",
            parent_id="parent01",
            start_time="2026-01-22T01:00:00+00:00",
            attributes={"key": "value"},
        )
        span.add_event("test_event")
        span.end_time = "2026-01-22T01:00:01+00:00"

        result = span.to_dict()

        assert result["span_id"] == "abc12345"
        assert result["name"] == "test_op"
        assert result["parent_id"] == "parent01"
        assert result["start_time"] == "2026-01-22T01:00:00+00:00"
        assert result["end_time"] == "2026-01-22T01:00:01+00:00"
        assert result["duration_ms"] == 1000.0
        assert result["attributes"] == {"key": "value"}
        assert len(result["events"]) == 1

    def test_to_dict_is_json_serializable(self):
        """to_dict output can be serialized to JSON."""
        span = Span(span_id="abc12345", name="test_op")
        span.add_event("event1")
        span.end()

        result = span.to_dict()
        json_str = json.dumps(result)

        assert isinstance(json_str, str)
        parsed = json.loads(json_str)
        assert parsed["span_id"] == "abc12345"


class TestSpanContext:
    """Tests for span context management."""

    def test_get_current_span_returns_none_initially(self):
        """get_current_span returns None when not in a span."""
        # Reset context for clean test
        set_current_span(None)

        result = get_current_span()

        assert result is None

    def test_set_current_span(self):
        """set_current_span updates the context."""
        span = Span(span_id="abc12345", name="test_op")

        set_current_span(span)

        assert get_current_span() is span

        # Cleanup
        set_current_span(None)


class TestTraceSpan:
    """Tests for trace_span context manager."""

    def test_trace_span_sets_current_span(self):
        """trace_span sets the span as current within context."""
        with trace_span("test_operation") as span:
            current = get_current_span()
            assert current is span
            assert span.name == "test_operation"

    def test_trace_span_restores_after_exit(self):
        """trace_span restores previous span on exit."""
        # Start with no span
        set_current_span(None)

        with trace_span("test_operation"):
            assert get_current_span() is not None

        # After exit, should be restored to None
        assert get_current_span() is None

    def test_trace_span_creates_unique_span_id(self):
        """Each trace_span creates a unique span_id."""
        span_ids = []

        for _ in range(5):
            with trace_span("test") as span:
                span_ids.append(span.span_id)

        # All span IDs should be unique
        assert len(set(span_ids)) == 5

    def test_trace_span_attributes(self):
        """trace_span passes attributes to span."""
        with trace_span("test", task_id="123", agent="coder") as span:
            assert span.attributes["task_id"] == "123"
            assert span.attributes["agent"] == "coder"

    def test_nested_trace_span_creates_parent_child(self):
        """Nested trace_span creates parent-child relationship."""
        with trace_span("parent") as parent_span:
            parent_id = parent_span.span_id

            with trace_span("child") as child_span:
                assert child_span.parent_id == parent_id

                with trace_span("grandchild") as grandchild_span:
                    assert grandchild_span.parent_id == child_span.span_id

    def test_trace_span_ends_span_on_exit(self):
        """trace_span calls span.end() on context exit."""
        with trace_span("test") as span:
            assert span.end_time is None

        # After context exit, end_time should be set
        assert span.end_time is not None

    def test_trace_span_duration_tracked(self):
        """trace_span tracks duration via end_time."""
        with trace_span("test") as span:
            time.sleep(0.01)  # 10ms

        duration = span.duration_ms()
        assert duration is not None
        assert duration >= 10  # At least 10ms

    def test_trace_span_logs_start_and_end(self, capfd):
        """trace_span logs span_start and span_end."""
        # Note: Logs go to stderr, use capfd
        from auto_gsd.logging import setup_logging
        setup_logging("INFO")

        with trace_span("logged_operation", test_attr="value"):
            pass

        captured = capfd.readouterr()

        # Should have both start and end logs
        assert "span_start" in captured.err
        assert "span_end" in captured.err
        assert "logged_operation" in captured.err

    def test_trace_span_restores_after_exception(self):
        """trace_span restores context even on exception."""
        set_current_span(None)

        with pytest.raises(ValueError):
            with trace_span("failing"):
                raise ValueError("test error")

        # Context should be restored to None
        assert get_current_span() is None

    def test_nested_spans_restore_correctly(self):
        """Nested spans restore parent correctly on exit."""
        with trace_span("outer") as outer:
            assert get_current_span() is outer

            with trace_span("inner") as inner:
                assert get_current_span() is inner

            # After inner exits, should be back to outer
            assert get_current_span() is outer

        # After outer exits, should be None
        assert get_current_span() is None
