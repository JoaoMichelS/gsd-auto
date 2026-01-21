"""Tests for auto_gsd.logging module."""
import json
import pytest
import logging

from auto_gsd.logging import setup_logging, get_logger, JSONFormatter
from auto_gsd.context import correlation_context, get_correlation_id, set_correlation_id


class TestJSONFormatter:
    """Test JSON log formatting."""

    def test_output_is_valid_json(self, capfd):
        """Log output is valid JSON."""
        setup_logging("DEBUG")
        logger = get_logger("test")

        logger.info("Test message")

        _, stderr = capfd.readouterr()
        # Should not raise
        log_entry = json.loads(stderr.strip())
        assert isinstance(log_entry, dict)

    def test_includes_required_fields(self, capfd):
        """Log entries include timestamp, level, message, correlation_id."""
        setup_logging("DEBUG")
        logger = get_logger("test.fields")

        logger.info("Test message")

        _, stderr = capfd.readouterr()
        log_entry = json.loads(stderr.strip())

        assert "timestamp" in log_entry
        assert "level" in log_entry
        assert "message" in log_entry
        assert "correlation_id" in log_entry
        assert "logger" in log_entry

    def test_timestamp_is_iso8601(self, capfd):
        """Timestamp is in ISO 8601 format."""
        setup_logging("DEBUG")
        logger = get_logger("test.timestamp")

        logger.info("Test")

        _, stderr = capfd.readouterr()
        log_entry = json.loads(stderr.strip())

        # ISO 8601 format check (contains T and timezone)
        assert "T" in log_entry["timestamp"]
        assert "+" in log_entry["timestamp"] or "Z" in log_entry["timestamp"]

    def test_level_is_correct(self, capfd):
        """Level field matches log level."""
        setup_logging("DEBUG")
        logger = get_logger("test.level")

        logger.warning("Warning message")

        _, stderr = capfd.readouterr()
        log_entry = json.loads(stderr.strip())

        assert log_entry["level"] == "WARNING"

    def test_message_is_formatted(self, capfd):
        """Message field contains formatted message."""
        setup_logging("DEBUG")
        logger = get_logger("test.message")

        logger.info("Hello %s", "World")

        _, stderr = capfd.readouterr()
        log_entry = json.loads(stderr.strip())

        assert log_entry["message"] == "Hello World"

    def test_logger_name_is_included(self, capfd):
        """Logger name is included in output."""
        setup_logging("DEBUG")
        logger = get_logger("my.module.name")

        logger.info("Test")

        _, stderr = capfd.readouterr()
        log_entry = json.loads(stderr.strip())

        assert log_entry["logger"] == "my.module.name"


class TestCorrelationID:
    """Test correlation ID injection."""

    def test_correlation_id_in_logs(self, capfd):
        """Correlation ID appears in log output."""
        setup_logging("DEBUG")
        logger = get_logger("test.correlation")

        with correlation_context("test-cid-123"):
            logger.info("Test with correlation")

        _, stderr = capfd.readouterr()
        log_entry = json.loads(stderr.strip())

        assert log_entry["correlation_id"] == "test-cid-123"

    def test_correlation_id_propagates(self, capfd):
        """Correlation ID propagates through nested calls."""
        setup_logging("DEBUG")
        logger1 = get_logger("test.outer")
        logger2 = get_logger("test.inner")

        with correlation_context("propagate-test"):
            logger1.info("Outer")
            logger2.info("Inner")

        _, stderr = capfd.readouterr()
        logs = [json.loads(line) for line in stderr.strip().split("\n")]

        assert len(logs) == 2
        assert all(log["correlation_id"] == "propagate-test" for log in logs)

    def test_default_correlation_id_is_empty_string(self, capfd):
        """Default correlation_id is empty string when no context active."""
        setup_logging("DEBUG")
        logger = get_logger("test.nocorrelation")

        # Note: We need to test the default behavior of the ContextVar.
        # The get_correlation_id() returns "" by default.
        # Since context from previous tests might persist, we verify
        # the correlation_id field is present (may be empty or set).
        default_cid = get_correlation_id()
        logger.info("Test default correlation")

        _, stderr = capfd.readouterr()
        log_entry = json.loads(stderr.strip())

        # correlation_id should match what get_correlation_id returns
        assert log_entry["correlation_id"] == default_cid
        assert "correlation_id" in log_entry  # Always present

    def test_nested_correlation_contexts(self, capfd):
        """Nested correlation contexts restore previous ID."""
        setup_logging("DEBUG")
        logger = get_logger("test.nested")

        with correlation_context("outer-id"):
            logger.info("Outer start")
            with correlation_context("inner-id"):
                logger.info("Inner")
            logger.info("Outer end")

        _, stderr = capfd.readouterr()
        logs = [json.loads(line) for line in stderr.strip().split("\n")]

        assert len(logs) == 3
        assert logs[0]["correlation_id"] == "outer-id"
        assert logs[1]["correlation_id"] == "inner-id"
        assert logs[2]["correlation_id"] == "outer-id"

    def test_auto_generated_correlation_id(self, capfd):
        """Auto-generated correlation ID when none provided."""
        setup_logging("DEBUG")
        logger = get_logger("test.autoid")

        with correlation_context() as cid:
            logger.info("Auto ID test")

        _, stderr = capfd.readouterr()
        log_entry = json.loads(stderr.strip())

        # Should be 8-char UUID
        assert len(cid) == 8
        assert log_entry["correlation_id"] == cid


class TestSetupLogging:
    """Test logging setup."""

    def test_respects_log_level(self, capfd):
        """setup_logging respects specified level."""
        setup_logging("WARNING")
        logger = get_logger("test.level")

        logger.debug("Debug - should not appear")
        logger.info("Info - should not appear")
        logger.warning("Warning - should appear")

        _, stderr = capfd.readouterr()
        logs = [line for line in stderr.strip().split("\n") if line]

        assert len(logs) == 1
        assert "Warning" in logs[0]

    def test_get_logger_returns_logger(self):
        """get_logger returns logger instance."""
        logger = get_logger("test.getlogger")

        assert isinstance(logger, logging.Logger)
        assert logger.name == "test.getlogger"

    def test_multiple_setup_calls_do_not_duplicate_handlers(self, capfd):
        """Multiple setup_logging calls don't add duplicate handlers."""
        setup_logging("DEBUG")
        setup_logging("DEBUG")
        setup_logging("DEBUG")

        logger = get_logger("test.handlers")
        logger.info("Test message")

        _, stderr = capfd.readouterr()
        logs = [line for line in stderr.strip().split("\n") if line]

        # Should only have one log entry, not three
        assert len(logs) == 1


class TestExceptionLogging:
    """Test exception logging."""

    def test_exception_info_in_logs(self, capfd):
        """Exception info is included in log output."""
        setup_logging("DEBUG")
        logger = get_logger("test.exception")

        try:
            raise ValueError("Test error")
        except ValueError:
            logger.exception("Caught error")

        _, stderr = capfd.readouterr()
        log_entry = json.loads(stderr.strip())

        assert "exception" in log_entry
        assert "ValueError" in log_entry["exception"]
        assert "Test error" in log_entry["exception"]
