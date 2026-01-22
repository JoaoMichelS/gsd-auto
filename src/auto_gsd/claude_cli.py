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
import subprocess
from dataclasses import dataclass, field, asdict
from typing import Any

import anyio

from .error_classifier import classify_error
from .exceptions import TimeoutError as GSDTimeoutError
from .logging import get_logger

logger = get_logger(__name__)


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
        usage_dict = self.usage.to_dict() if self.usage else ClaudeCLIUsage().to_dict()
        return {
            "content": self.content,
            "messages": self.messages,
            "usage": usage_dict,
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


# Default timeouts
_DEFAULT_TIMEOUT = 300.0  # 5 minutes default


class ClaudeCLIWrapper:
    """Wrapper for executing Claude Code CLI commands.

    Builds and executes `claude -p` commands with JSON output, parsing
    responses into ClaudeCLIResponse objects.

    Usage:
        wrapper = ClaudeCLIWrapper(model="sonnet", max_turns=10)
        response = await wrapper.execute("Write a hello world function")
        print(response.content)
        print(f"Used {response.usage.total_tokens} tokens")

    Attributes:
        model: Claude model to use (e.g., "sonnet", "opus").
        max_turns: Maximum conversation turns.
        timeout: Default timeout in seconds.
        allowed_tools: List of allowed tools (optional).
        skip_permissions: Whether to skip permission prompts.
    """

    def __init__(
        self,
        model: str = "sonnet",
        max_turns: int = 10,
        timeout: float = _DEFAULT_TIMEOUT,
        allowed_tools: list[str] | None = None,
        skip_permissions: bool = True,
    ) -> None:
        """Initialize ClaudeCLIWrapper.

        Args:
            model: Claude model to use (default: "sonnet").
            max_turns: Maximum conversation turns (default: 10).
            timeout: Default timeout in seconds (default: 300).
            allowed_tools: List of allowed tools (optional).
            skip_permissions: Skip permission prompts (default: True).
        """
        self._model = model
        self._max_turns = max_turns
        self._timeout = timeout
        self._allowed_tools = allowed_tools
        self._skip_permissions = skip_permissions

    @property
    def model(self) -> str:
        """Get the configured model."""
        return self._model

    @property
    def max_turns(self) -> int:
        """Get the maximum turns."""
        return self._max_turns

    @property
    def timeout(self) -> float:
        """Get the default timeout."""
        return self._timeout

    def _build_command(self, prompt: str) -> list[str]:
        """Build the CLI command array.

        Args:
            prompt: The prompt to send to Claude.

        Returns:
            Command array for subprocess execution.
        """
        cmd = ["claude", "-p", "--output-format", "json"]

        # Add model (use --model flag)
        if self._model:
            cmd.extend(["--model", self._model])

        # Add max turns
        if self._max_turns:
            cmd.extend(["--max-turns", str(self._max_turns)])

        # Add skip permissions flag
        if self._skip_permissions:
            cmd.append("--dangerously-skip-permissions")

        # Add allowed tools
        if self._allowed_tools:
            cmd.extend(["--allowedTools", ",".join(self._allowed_tools)])

        # Add the prompt as the last argument
        cmd.append(prompt)

        return cmd

    async def execute(
        self,
        prompt: str,
        timeout: float | None = None,
    ) -> ClaudeCLIResponse:
        """Execute a prompt and return structured response.

        Runs the Claude CLI with the given prompt and parses the JSON output.
        Uses anyio.fail_after for timeout handling.

        Args:
            prompt: The prompt to send to Claude.
            timeout: Timeout in seconds (defaults to instance timeout).

        Returns:
            ClaudeCLIResponse with parsed content and usage.

        Raises:
            GSDTimeoutError: If the CLI times out.
            TransientError: If a transient CLI error occurs (retry recommended).
            PermanentError: If a permanent CLI error occurs (do not retry).
            ValueError: If CLI output cannot be parsed as JSON.
        """
        effective_timeout = timeout or self._timeout
        cmd = self._build_command(prompt)
        cmd_str = " ".join(cmd[:4]) + "..."  # For logging

        logger.debug(
            "Executing Claude CLI",
            command=cmd_str,
            timeout=effective_timeout,
            model=self._model,
        )

        try:
            # Execute subprocess with timeout using anyio.fail_after
            with anyio.fail_after(effective_timeout):
                result = await anyio.run_process(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
        except TimeoutError as e:
            logger.error(
                "Claude CLI timed out",
                timeout=effective_timeout,
                model=self._model,
            )
            raise GSDTimeoutError(
                f"Claude CLI timed out after {effective_timeout}s",
                details={"timeout": effective_timeout, "model": self._model},
            ) from e

        stdout = result.stdout.decode("utf-8", errors="replace")
        stderr = result.stderr.decode("utf-8", errors="replace")

        logger.debug(
            "Claude CLI completed",
            returncode=result.returncode,
            stdout_bytes=len(result.stdout),
            stderr_bytes=len(result.stderr),
        )

        # Check for non-zero exit code and classify error
        if result.returncode != 0:
            logger.error(
                "Claude CLI failed",
                returncode=result.returncode,
                stderr=stderr[:200] if stderr else None,
            )
            # Use error classifier to determine transient vs permanent
            error = classify_error(stderr, result.returncode, cmd_str)
            raise error

        # Parse JSON response
        response = ClaudeCLIResponse.from_json(stdout)

        logger.info(
            "Claude CLI response parsed",
            content_length=len(response.content),
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )

        return response

    async def execute_with_retry(
        self,
        prompt: str,
        timeout: float | None = None,
        max_retries: int = 3,
        base_delay: float = 1.0,
    ) -> ClaudeCLIResponse:
        """Execute with automatic retry on transient errors.

        Wraps execute() with retry logic for transient errors like rate limits
        and timeouts. Uses exponential backoff between retries.

        Args:
            prompt: The prompt to send to Claude.
            timeout: Timeout in seconds (defaults to instance timeout).
            max_retries: Maximum number of retry attempts (default: 3).
            base_delay: Base delay in seconds for exponential backoff (default: 1.0).

        Returns:
            ClaudeCLIResponse with parsed content and usage.

        Raises:
            GSDTimeoutError: If the CLI times out after all retries.
            PermanentError: If a permanent CLI error occurs.
            ValueError: If CLI output cannot be parsed as JSON.
        """
        from .exceptions import TransientError

        last_error: Exception | None = None

        for attempt in range(max_retries + 1):
            try:
                return await self.execute(prompt, timeout)
            except TransientError as e:
                last_error = e

                if attempt >= max_retries:
                    logger.warning(
                        "Max retries exceeded for Claude CLI",
                        attempt=attempt + 1,
                        max_retries=max_retries,
                        error=str(e),
                    )
                    raise

                # Calculate exponential backoff delay
                delay = base_delay * (2**attempt)

                # Respect retry_after hint if available
                retry_after = getattr(e, "retry_after", None)
                if retry_after is not None:
                    delay = max(delay, retry_after)

                logger.info(
                    "Retrying Claude CLI after transient error",
                    attempt=attempt + 1,
                    delay_seconds=delay,
                    error=str(e),
                )

                await anyio.sleep(delay)

        # Should never reach here, but satisfy type checker
        if last_error is not None:
            raise last_error
        raise RuntimeError("Unexpected retry loop exit")
