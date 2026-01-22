"""Claude Code CLI wrapper with subprocess management and response parsing.

Provides a wrapper for executing Claude Code CLI commands from Python,
parsing JSON responses, and handling errors and timeouts.

This module handles:
- ClaudeCLIUsage and ClaudeCLIResponse dataclasses for structured output
- ClaudeCLIWrapper for executing Claude CLI commands with timeout
- Error classification using the existing error_classifier module
- Automatic retry on transient errors

Based on CLI-CAPABILITIES-RESEARCH.md:
- Uses `claude -p --output-format json` for structured output
- Handles rate limits, timeouts, and authentication errors
- Parses usage tracking fields for token metrics

Pattern based on gsd_wrapper.py and protocol.py dataclass serialization.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class ClaudeCLIUsage:
    """Token usage statistics from Claude CLI response.

    Based on Claude Agent SDK usage fields documented in CLI-CAPABILITIES-RESEARCH.md.

    Attributes:
        input_tokens: Base input tokens processed.
        output_tokens: Tokens generated in response.
        cache_creation_input_tokens: Tokens for cache creation.
        cache_read_input_tokens: Tokens read from cache.
    """

    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Convert usage to dictionary for JSON serialization."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ClaudeCLIUsage:
        """Create usage from dictionary.

        Args:
            data: Dictionary with usage fields. Missing fields default to 0.

        Returns:
            ClaudeCLIUsage instance.
        """
        return cls(
            input_tokens=data.get("input_tokens", 0),
            output_tokens=data.get("output_tokens", 0),
            cache_creation_input_tokens=data.get("cache_creation_input_tokens", 0),
            cache_read_input_tokens=data.get("cache_read_input_tokens", 0),
        )

    @property
    def total_tokens(self) -> int:
        """Total tokens used (input + output)."""
        return self.input_tokens + self.output_tokens


@dataclass
class ClaudeCLIResponse:
    """Structured response from Claude CLI JSON output.

    Parses the JSON output from `claude -p --output-format json` command.

    JSON structure from CLI:
    ```json
    {
      "messages": [...],
      "result": {
        "content": [{"type": "text", "text": "..."}],
        "structured_output": {...}
      },
      "usage": {
        "input_tokens": 4,
        "cache_creation_input_tokens": 26313,
        "cache_read_input_tokens": 0,
        "output_tokens": ...
      }
    }
    ```

    Attributes:
        content: Extracted text from result.content[0].text.
        messages: Raw messages array from response.
        usage: Token usage statistics.
        raw: Full JSON response for debugging.
    """

    content: str = ""
    messages: list[dict[str, Any]] = field(default_factory=list)
    usage: ClaudeCLIUsage = field(default_factory=ClaudeCLIUsage)
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert response to dictionary for JSON serialization."""
        return {
            "content": self.content,
            "messages": self.messages,
            "usage": self.usage.to_dict(),
            "raw": self.raw,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ClaudeCLIResponse:
        """Create response from dictionary.

        Args:
            data: Dictionary with response fields.

        Returns:
            ClaudeCLIResponse instance.
        """
        # Extract content from result.content[0].text if present
        content = ""
        result = data.get("result", {})
        if isinstance(result, dict):
            content_list = result.get("content", [])
            if content_list and isinstance(content_list, list):
                first_content = content_list[0]
                if isinstance(first_content, dict):
                    content = first_content.get("text", "")

        # Parse usage
        usage_data = data.get("usage", {})
        usage = ClaudeCLIUsage.from_dict(usage_data) if usage_data else ClaudeCLIUsage()

        return cls(
            content=content,
            messages=data.get("messages", []),
            usage=usage,
            raw=data,
        )

    @classmethod
    def from_json(cls, json_str: str) -> ClaudeCLIResponse:
        """Parse CLI JSON output into response.

        Handles potential non-JSON lines (debug output) by finding the JSON line.

        Args:
            json_str: JSON string from CLI stdout (may include debug lines).

        Returns:
            ClaudeCLIResponse instance.

        Raises:
            ValueError: If no valid JSON found in output.
        """
        # Handle multi-line output: find the JSON line (starts with '{')
        lines = json_str.strip().split("\n")

        for line in lines:
            line = line.strip()
            if line.startswith("{"):
                try:
                    data = json.loads(line)
                    return cls.from_dict(data)
                except json.JSONDecodeError:
                    continue

        # No valid JSON found
        raise ValueError(
            f"No valid JSON found in CLI output: {json_str[:200]}..."
            if len(json_str) > 200
            else f"No valid JSON found in CLI output: {json_str}"
        )

    def to_json(self) -> str:
        """Serialize response to JSON string.

        Returns:
            JSON string representation.
        """
        return json.dumps(self.to_dict(), default=str)
