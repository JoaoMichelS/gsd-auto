"""Protocol types for GSD IPC communication.

Defines the message protocol for communication between the Python orchestrator
and the JS GSD subprocess via stdin/stdout with newline-delimited JSON (NDJSON).

Message format:
- All messages are JSON objects on a single line
- Each message has a type, id, timestamp, and optional correlation_id
- Request messages specify task type and payload
- Response messages indicate success/failure with result or error

This module follows the dataclass pattern from state.py with to_dict/from_dict
for JSON serialization.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from .exceptions import AutoGSDError


class MessageType(str, Enum):
    """Message types for GSD IPC protocol."""
    REQUEST = "request"
    RESPONSE = "response"
    ERROR = "error"
    HEARTBEAT = "heartbeat"


class ProtocolError(AutoGSDError):
    """Error in message protocol (malformed, invalid, etc.).

    This is a permanent error - retrying won't help if the message format is wrong.
    """
    pass


def _generate_message_id() -> str:
    """Generate a unique message ID."""
    return str(uuid.uuid4())


def _current_timestamp() -> str:
    """Generate current ISO 8601 timestamp."""
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Message:
    """Base message for GSD IPC protocol.

    All messages have:
    - type: Message type (request, response, error, heartbeat)
    - id: Unique message identifier (UUID)
    - timestamp: When message was created (ISO 8601)
    - correlation_id: Optional ID to correlate requests with responses

    Attributes:
        type: The message type.
        id: Unique message identifier.
        timestamp: ISO 8601 timestamp of message creation.
        correlation_id: Optional correlation ID for request/response pairing.
    """
    type: MessageType
    id: str = field(default_factory=_generate_message_id)
    timestamp: str = field(default_factory=_current_timestamp)
    correlation_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Convert message to dictionary for JSON serialization."""
        data = asdict(self)
        data["type"] = self.type.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Message:
        """Create message from dictionary.

        Args:
            data: Dictionary with message fields.

        Returns:
            Message instance.

        Raises:
            ProtocolError: If data is invalid.
        """
        try:
            data = data.copy()
            if "type" in data:
                data["type"] = MessageType(data["type"])
            return cls(**data)
        except (KeyError, ValueError, TypeError) as e:
            raise ProtocolError(
                f"Invalid message data: {e}",
                details={"data": data, "error": str(e)},
            ) from e

    def to_json(self) -> str:
        """Serialize message to JSON string (without newline).

        Returns:
            JSON string representation.
        """
        return json.dumps(self.to_dict(), default=str)

    @classmethod
    def from_json(cls, json_str: str) -> Message:
        """Deserialize message from JSON string.

        Args:
            json_str: JSON string to parse.

        Returns:
            Message instance.

        Raises:
            ProtocolError: If JSON is invalid or message structure is wrong.
        """
        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as e:
            raise ProtocolError(
                f"Invalid JSON: {e}",
                details={"json": json_str[:200], "error": str(e)},
            ) from e

        return cls.from_dict(data)


@dataclass
class TaskRequest(Message):
    """Request message for GSD task execution.

    Extends Message with task-specific fields:
    - task_type: Type of task (execute, status, cancel, etc.)
    - payload: Task-specific payload data

    Attributes:
        type: Always REQUEST for task requests.
        task_type: The type of task to perform.
        payload: Task-specific data dictionary.
    """
    type: MessageType = field(default=MessageType.REQUEST)
    task_type: str = ""
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert request to dictionary for JSON serialization."""
        data = asdict(self)
        data["type"] = self.type.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskRequest:
        """Create task request from dictionary.

        Args:
            data: Dictionary with request fields.

        Returns:
            TaskRequest instance.

        Raises:
            ProtocolError: If data is invalid.
        """
        try:
            data = data.copy()
            if "type" in data:
                data["type"] = MessageType(data["type"])
            return cls(**data)
        except (KeyError, ValueError, TypeError) as e:
            raise ProtocolError(
                f"Invalid task request data: {e}",
                details={"data": data, "error": str(e)},
            ) from e

    @classmethod
    def from_json(cls, json_str: str) -> TaskRequest:
        """Deserialize task request from JSON string.

        Args:
            json_str: JSON string to parse.

        Returns:
            TaskRequest instance.

        Raises:
            ProtocolError: If JSON is invalid or structure is wrong.
        """
        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as e:
            raise ProtocolError(
                f"Invalid JSON: {e}",
                details={"json": json_str[:200], "error": str(e)},
            ) from e

        return cls.from_dict(data)


@dataclass
class TaskResponse(Message):
    """Response message from GSD task execution.

    Extends Message with response-specific fields:
    - success: Whether the task succeeded
    - result: Task result data (if success)
    - error: Error message (if failure)
    - error_details: Additional error context (if failure)

    Attributes:
        type: Always RESPONSE for task responses.
        success: True if task succeeded, False otherwise.
        result: Task result data dictionary (on success).
        error: Error message string (on failure).
        error_details: Additional error context (on failure).
    """
    type: MessageType = field(default=MessageType.RESPONSE)
    success: bool = False
    result: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    error_details: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Convert response to dictionary for JSON serialization."""
        data = asdict(self)
        data["type"] = self.type.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskResponse:
        """Create task response from dictionary.

        Args:
            data: Dictionary with response fields.

        Returns:
            TaskResponse instance.

        Raises:
            ProtocolError: If data is invalid.
        """
        try:
            data = data.copy()
            if "type" in data:
                data["type"] = MessageType(data["type"])
            return cls(**data)
        except (KeyError, ValueError, TypeError) as e:
            raise ProtocolError(
                f"Invalid task response data: {e}",
                details={"data": data, "error": str(e)},
            ) from e

    @classmethod
    def from_json(cls, json_str: str) -> TaskResponse:
        """Deserialize task response from JSON string.

        Args:
            json_str: JSON string to parse.

        Returns:
            TaskResponse instance.

        Raises:
            ProtocolError: If JSON is invalid or structure is wrong.
        """
        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as e:
            raise ProtocolError(
                f"Invalid JSON: {e}",
                details={"json": json_str[:200], "error": str(e)},
            ) from e

        return cls.from_dict(data)

    @classmethod
    def success_response(
        cls,
        result: dict[str, Any] | None = None,
        correlation_id: str | None = None,
    ) -> TaskResponse:
        """Create a success response.

        Args:
            result: Task result data.
            correlation_id: Optional correlation ID from request.

        Returns:
            TaskResponse with success=True.
        """
        return cls(
            type=MessageType.RESPONSE,
            success=True,
            result=result or {},
            correlation_id=correlation_id,
        )

    @classmethod
    def error_response(
        cls,
        error: str,
        error_details: dict[str, Any] | None = None,
        correlation_id: str | None = None,
    ) -> TaskResponse:
        """Create an error response.

        Args:
            error: Error message.
            error_details: Additional error context.
            correlation_id: Optional correlation ID from request.

        Returns:
            TaskResponse with success=False.
        """
        return cls(
            type=MessageType.RESPONSE,
            success=False,
            error=error,
            error_details=error_details,
            correlation_id=correlation_id,
        )
