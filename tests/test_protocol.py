"""Tests for auto_gsd.protocol module."""
import json
import pytest
from datetime import datetime, timezone

from auto_gsd.protocol import (
    MessageType,
    Message,
    TaskRequest,
    TaskResponse,
    ProtocolError,
    _generate_message_id,
    _current_timestamp,
)


class TestMessageType:
    """Test MessageType enum."""

    def test_request_type_value(self):
        """REQUEST type has correct value."""
        assert MessageType.REQUEST.value == "request"

    def test_response_type_value(self):
        """RESPONSE type has correct value."""
        assert MessageType.RESPONSE.value == "response"

    def test_error_type_value(self):
        """ERROR type has correct value."""
        assert MessageType.ERROR.value == "error"

    def test_heartbeat_type_value(self):
        """HEARTBEAT type has correct value."""
        assert MessageType.HEARTBEAT.value == "heartbeat"

    def test_message_type_is_string_enum(self):
        """MessageType inherits from str."""
        assert isinstance(MessageType.REQUEST, str)
        assert MessageType.REQUEST == "request"


class TestMessageIdGeneration:
    """Test message ID generation."""

    def test_generate_message_id_returns_string(self):
        """Generated ID is a string."""
        msg_id = _generate_message_id()
        assert isinstance(msg_id, str)

    def test_generate_message_id_is_uuid_format(self):
        """Generated ID is UUID format."""
        msg_id = _generate_message_id()
        # UUID format: 8-4-4-4-12 hex chars
        parts = msg_id.split("-")
        assert len(parts) == 5
        assert len(parts[0]) == 8
        assert len(parts[1]) == 4
        assert len(parts[2]) == 4
        assert len(parts[3]) == 4
        assert len(parts[4]) == 12

    def test_generate_message_id_is_unique(self):
        """Each generated ID is unique."""
        ids = [_generate_message_id() for _ in range(100)]
        assert len(set(ids)) == 100


class TestTimestampGeneration:
    """Test timestamp generation."""

    def test_current_timestamp_returns_string(self):
        """Generated timestamp is a string."""
        ts = _current_timestamp()
        assert isinstance(ts, str)

    def test_current_timestamp_is_iso_format(self):
        """Generated timestamp is ISO 8601 format."""
        ts = _current_timestamp()
        # Should be parseable as datetime
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        assert dt.tzinfo is not None

    def test_current_timestamp_is_utc(self):
        """Generated timestamp is in UTC."""
        ts = _current_timestamp()
        assert "+00:00" in ts or "Z" in ts


class TestMessage:
    """Test Message dataclass."""

    def test_create_message_with_type(self):
        """Create message with type."""
        msg = Message(type=MessageType.HEARTBEAT)
        assert msg.type == MessageType.HEARTBEAT

    def test_message_has_auto_generated_id(self):
        """Message auto-generates ID."""
        msg = Message(type=MessageType.HEARTBEAT)
        assert msg.id is not None
        assert len(msg.id) > 0

    def test_message_has_auto_generated_timestamp(self):
        """Message auto-generates timestamp."""
        msg = Message(type=MessageType.HEARTBEAT)
        assert msg.timestamp is not None
        assert len(msg.timestamp) > 0

    def test_message_correlation_id_optional(self):
        """Correlation ID defaults to None."""
        msg = Message(type=MessageType.HEARTBEAT)
        assert msg.correlation_id is None

    def test_message_with_correlation_id(self):
        """Can set correlation ID."""
        msg = Message(type=MessageType.HEARTBEAT, correlation_id="abc123")
        assert msg.correlation_id == "abc123"

    def test_to_dict_converts_type_to_string(self):
        """to_dict converts MessageType to string."""
        msg = Message(type=MessageType.HEARTBEAT)
        data = msg.to_dict()
        assert data["type"] == "heartbeat"

    def test_to_dict_includes_all_fields(self):
        """to_dict includes all fields."""
        msg = Message(
            type=MessageType.HEARTBEAT,
            id="test-id",
            timestamp="2024-01-01T00:00:00Z",
            correlation_id="corr-123",
        )
        data = msg.to_dict()
        assert data["type"] == "heartbeat"
        assert data["id"] == "test-id"
        assert data["timestamp"] == "2024-01-01T00:00:00Z"
        assert data["correlation_id"] == "corr-123"

    def test_from_dict_creates_message(self):
        """from_dict creates Message from dictionary."""
        data = {
            "type": "heartbeat",
            "id": "test-id",
            "timestamp": "2024-01-01T00:00:00Z",
            "correlation_id": "corr-123",
        }
        msg = Message.from_dict(data)
        assert msg.type == MessageType.HEARTBEAT
        assert msg.id == "test-id"
        assert msg.timestamp == "2024-01-01T00:00:00Z"
        assert msg.correlation_id == "corr-123"

    def test_from_dict_raises_on_invalid_type(self):
        """from_dict raises ProtocolError on invalid type."""
        data = {
            "type": "invalid_type",
            "id": "test-id",
            "timestamp": "2024-01-01T00:00:00Z",
        }
        with pytest.raises(ProtocolError) as exc_info:
            Message.from_dict(data)
        assert "Invalid message data" in str(exc_info.value)

    def test_to_json_returns_string(self):
        """to_json returns JSON string."""
        msg = Message(type=MessageType.HEARTBEAT)
        json_str = msg.to_json()
        assert isinstance(json_str, str)

    def test_to_json_is_valid_json(self):
        """to_json produces valid JSON."""
        msg = Message(type=MessageType.HEARTBEAT, correlation_id="abc")
        json_str = msg.to_json()
        data = json.loads(json_str)
        assert data["type"] == "heartbeat"
        assert data["correlation_id"] == "abc"

    def test_from_json_parses_string(self):
        """from_json parses JSON string."""
        json_str = '{"type": "heartbeat", "id": "123", "timestamp": "2024-01-01T00:00:00Z"}'
        msg = Message.from_json(json_str)
        assert msg.type == MessageType.HEARTBEAT
        assert msg.id == "123"

    def test_from_json_raises_on_invalid_json(self):
        """from_json raises ProtocolError on malformed JSON."""
        with pytest.raises(ProtocolError) as exc_info:
            Message.from_json("not valid json {")
        assert "Invalid JSON" in str(exc_info.value)

    def test_round_trip_serialization(self):
        """Message survives to_json -> from_json round trip."""
        original = Message(
            type=MessageType.HEARTBEAT,
            id="round-trip-id",
            timestamp="2024-01-15T10:30:00Z",
            correlation_id="corr-round",
        )
        json_str = original.to_json()
        restored = Message.from_json(json_str)
        assert restored.type == original.type
        assert restored.id == original.id
        assert restored.timestamp == original.timestamp
        assert restored.correlation_id == original.correlation_id


class TestTaskRequest:
    """Test TaskRequest dataclass."""

    def test_default_type_is_request(self):
        """TaskRequest defaults to REQUEST type."""
        req = TaskRequest()
        assert req.type == MessageType.REQUEST

    def test_task_type_field(self):
        """Can set task_type field."""
        req = TaskRequest(task_type="execute")
        assert req.task_type == "execute"

    def test_payload_field(self):
        """Can set payload field."""
        payload = {"key": "value", "number": 42}
        req = TaskRequest(payload=payload)
        assert req.payload == payload

    def test_payload_defaults_to_empty_dict(self):
        """Payload defaults to empty dict."""
        req = TaskRequest()
        assert req.payload == {}

    def test_to_dict_includes_task_fields(self):
        """to_dict includes task-specific fields."""
        req = TaskRequest(
            task_type="execute",
            payload={"prompt": "hello"},
        )
        data = req.to_dict()
        assert data["type"] == "request"
        assert data["task_type"] == "execute"
        assert data["payload"] == {"prompt": "hello"}

    def test_from_dict_creates_task_request(self):
        """from_dict creates TaskRequest."""
        data = {
            "type": "request",
            "id": "req-123",
            "timestamp": "2024-01-01T00:00:00Z",
            "task_type": "status",
            "payload": {"task_id": "abc"},
        }
        req = TaskRequest.from_dict(data)
        assert isinstance(req, TaskRequest)
        assert req.task_type == "status"
        assert req.payload == {"task_id": "abc"}

    def test_from_json_parses_request(self):
        """from_json parses TaskRequest."""
        json_str = '{"type": "request", "id": "123", "timestamp": "2024-01-01T00:00:00Z", "task_type": "execute", "payload": {"x": 1}}'
        req = TaskRequest.from_json(json_str)
        assert req.type == MessageType.REQUEST
        assert req.task_type == "execute"
        assert req.payload == {"x": 1}

    def test_from_json_raises_on_malformed(self):
        """from_json raises ProtocolError on malformed JSON."""
        with pytest.raises(ProtocolError):
            TaskRequest.from_json("not json")

    def test_round_trip_with_complex_payload(self):
        """TaskRequest with complex payload survives round trip."""
        original = TaskRequest(
            task_type="execute",
            payload={
                "prompt": "Write a function",
                "options": {"timeout": 30, "model": "claude-3"},
                "tags": ["code", "python"],
            },
            correlation_id="complex-123",
        )
        json_str = original.to_json()
        restored = TaskRequest.from_json(json_str)
        assert restored.task_type == original.task_type
        assert restored.payload == original.payload
        assert restored.correlation_id == original.correlation_id


class TestTaskResponse:
    """Test TaskResponse dataclass."""

    def test_default_type_is_response(self):
        """TaskResponse defaults to RESPONSE type."""
        resp = TaskResponse()
        assert resp.type == MessageType.RESPONSE

    def test_success_field(self):
        """Can set success field."""
        resp = TaskResponse(success=True)
        assert resp.success is True

    def test_success_defaults_to_false(self):
        """Success defaults to False."""
        resp = TaskResponse()
        assert resp.success is False

    def test_result_field(self):
        """Can set result field."""
        resp = TaskResponse(result={"output": "hello"})
        assert resp.result == {"output": "hello"}

    def test_result_defaults_to_empty_dict(self):
        """Result defaults to empty dict."""
        resp = TaskResponse()
        assert resp.result == {}

    def test_error_field(self):
        """Can set error field."""
        resp = TaskResponse(error="Something went wrong")
        assert resp.error == "Something went wrong"

    def test_error_details_field(self):
        """Can set error_details field."""
        resp = TaskResponse(error_details={"code": 500, "trace": "..."})
        assert resp.error_details == {"code": 500, "trace": "..."}

    def test_to_dict_includes_response_fields(self):
        """to_dict includes response-specific fields."""
        resp = TaskResponse(
            success=True,
            result={"value": 42},
        )
        data = resp.to_dict()
        assert data["type"] == "response"
        assert data["success"] is True
        assert data["result"] == {"value": 42}

    def test_from_dict_creates_success_response(self):
        """from_dict creates successful TaskResponse."""
        data = {
            "type": "response",
            "id": "resp-123",
            "timestamp": "2024-01-01T00:00:00Z",
            "success": True,
            "result": {"output": "done"},
        }
        resp = TaskResponse.from_dict(data)
        assert isinstance(resp, TaskResponse)
        assert resp.success is True
        assert resp.result == {"output": "done"}

    def test_from_dict_creates_error_response(self):
        """from_dict creates error TaskResponse."""
        data = {
            "type": "response",
            "id": "resp-456",
            "timestamp": "2024-01-01T00:00:00Z",
            "success": False,
            "error": "Task failed",
            "error_details": {"reason": "timeout"},
        }
        resp = TaskResponse.from_dict(data)
        assert resp.success is False
        assert resp.error == "Task failed"
        assert resp.error_details == {"reason": "timeout"}

    def test_from_json_parses_response(self):
        """from_json parses TaskResponse."""
        json_str = '{"type": "response", "id": "123", "timestamp": "2024-01-01T00:00:00Z", "success": true, "result": {"data": 1}}'
        resp = TaskResponse.from_json(json_str)
        assert resp.type == MessageType.RESPONSE
        assert resp.success is True
        assert resp.result == {"data": 1}

    def test_from_json_raises_on_malformed(self):
        """from_json raises ProtocolError on malformed JSON."""
        with pytest.raises(ProtocolError):
            TaskResponse.from_json("{broken")

    def test_success_response_factory(self):
        """success_response creates successful response."""
        resp = TaskResponse.success_response(
            result={"output": "completed"},
            correlation_id="req-123",
        )
        assert resp.success is True
        assert resp.result == {"output": "completed"}
        assert resp.correlation_id == "req-123"
        assert resp.type == MessageType.RESPONSE

    def test_success_response_with_empty_result(self):
        """success_response works with no result."""
        resp = TaskResponse.success_response()
        assert resp.success is True
        assert resp.result == {}

    def test_error_response_factory(self):
        """error_response creates error response."""
        resp = TaskResponse.error_response(
            error="Something failed",
            error_details={"code": 500},
            correlation_id="req-456",
        )
        assert resp.success is False
        assert resp.error == "Something failed"
        assert resp.error_details == {"code": 500}
        assert resp.correlation_id == "req-456"
        assert resp.type == MessageType.RESPONSE

    def test_round_trip_success_response(self):
        """Success response survives round trip."""
        original = TaskResponse.success_response(
            result={"data": [1, 2, 3], "status": "ok"},
            correlation_id="round-trip",
        )
        json_str = original.to_json()
        restored = TaskResponse.from_json(json_str)
        assert restored.success == original.success
        assert restored.result == original.result
        assert restored.correlation_id == original.correlation_id

    def test_round_trip_error_response(self):
        """Error response survives round trip."""
        original = TaskResponse.error_response(
            error="Failed to execute",
            error_details={"stack": "...", "code": 42},
            correlation_id="error-trip",
        )
        json_str = original.to_json()
        restored = TaskResponse.from_json(json_str)
        assert restored.success == original.success
        assert restored.error == original.error
        assert restored.error_details == original.error_details


class TestProtocolError:
    """Test ProtocolError exception."""

    def test_protocol_error_is_auto_gsd_error(self):
        """ProtocolError inherits from AutoGSDError."""
        from auto_gsd.exceptions import AutoGSDError
        err = ProtocolError("test")
        assert isinstance(err, AutoGSDError)

    def test_protocol_error_has_message(self):
        """ProtocolError has message attribute."""
        err = ProtocolError("Invalid message format")
        assert err.message == "Invalid message format"

    def test_protocol_error_has_details(self):
        """ProtocolError has details attribute."""
        err = ProtocolError("Bad JSON", details={"line": 10})
        assert err.details == {"line": 10}

    def test_protocol_error_str_includes_details(self):
        """ProtocolError string includes details."""
        err = ProtocolError("Error", details={"key": "value"})
        assert "key" in str(err)
        assert "value" in str(err)


class TestEdgeCases:
    """Test edge cases and error handling."""

    def test_empty_correlation_id_preserved(self):
        """Empty string correlation_id is preserved (not converted to None)."""
        msg = Message(type=MessageType.HEARTBEAT, correlation_id="")
        json_str = msg.to_json()
        restored = Message.from_json(json_str)
        assert restored.correlation_id == ""

    def test_unicode_in_payload(self):
        """Unicode characters in payload survive round trip."""
        req = TaskRequest(
            task_type="execute",
            payload={"text": "Hello, world!"},
        )
        json_str = req.to_json()
        restored = TaskRequest.from_json(json_str)
        assert restored.payload["text"] == "Hello, world!"

    def test_special_chars_in_error_message(self):
        """Special characters in error message survive round trip."""
        resp = TaskResponse.error_response(
            error='Error: "quotes" and \\backslashes\\',
        )
        json_str = resp.to_json()
        restored = TaskResponse.from_json(json_str)
        assert '"quotes"' in restored.error
        assert "\\backslashes\\" in restored.error

    def test_nested_payload_structure(self):
        """Deeply nested payload structure survives round trip."""
        req = TaskRequest(
            task_type="complex",
            payload={
                "level1": {
                    "level2": {
                        "level3": {
                            "value": [1, 2, {"nested": True}],
                        }
                    }
                }
            },
        )
        json_str = req.to_json()
        restored = TaskRequest.from_json(json_str)
        assert restored.payload["level1"]["level2"]["level3"]["value"][2]["nested"] is True

    def test_from_dict_does_not_mutate_input(self):
        """from_dict should not mutate the input dictionary."""
        data = {
            "type": "heartbeat",
            "id": "test-id",
            "timestamp": "2024-01-01T00:00:00Z",
        }
        original_data = data.copy()
        Message.from_dict(data)
        assert data == original_data
