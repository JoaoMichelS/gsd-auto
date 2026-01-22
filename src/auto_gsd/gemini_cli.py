"""Gemini CLI wrapper with subprocess management and response parsing.

Provides a wrapper for executing Gemini CLI commands from Python,
parsing JSON responses, and handling errors and timeouts.

This module handles:
- GeminiCLIUsage and GeminiCLIResponse dataclasses for structured output
- GeminiCLIWrapper for executing Gemini CLI commands with timeout
- Error classification using the existing error_classifier module
- Process-level timeout using anyio.fail_after (NOT Gemini's --timeout flag)

Based on 07-RESEARCH.md:
- Uses `gemini -p --output-format json --yolo` for structured output
- Handles rate limits, timeouts, and authentication errors
- Parses usage tracking fields for token metrics
- JSON structure: response/stats/error (differs from Claude's messages/result/usage)

Pattern based on claude_cli.py dataclass serialization.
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
class GeminiCLIUsage:
    """Token usage statistics from Gemini CLI response.

    Based on Gemini CLI JSON output structure:
    stats.models[model_name].tokens

    Attributes:
        prompt_tokens: Input/prompt tokens processed.
        candidates_tokens: Tokens generated in response (output).
        total_tokens: Total tokens used (prompt + candidates).
        cached_tokens: Tokens read from cache.
    """

    prompt_tokens: int = 0
    candidates_tokens: int = 0
    total_tokens: int = 0
    cached_tokens: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Convert usage to dictionary for JSON serialization."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GeminiCLIUsage:
        """Create usage from dictionary.

        Args:
            data: Dictionary with usage fields. Missing fields default to 0.

        Returns:
            GeminiCLIUsage instance.
        """
        return cls(
            prompt_tokens=data.get("prompt_tokens", 0),
            candidates_tokens=data.get("candidates_tokens", 0),
            total_tokens=data.get("total_tokens", 0),
            cached_tokens=data.get("cached_tokens", 0),
        )

    @classmethod
    def from_stats(cls, stats: dict[str, Any]) -> GeminiCLIUsage:
        """Parse usage from Gemini stats field.

        Gemini stats structure:
        ```json
        {
          "models": {
            "gemini-2.5-flash": {
              "tokens": {"prompt": N, "candidates": N, "total": N, "cached": N}
            }
          }
        }
        ```

        Args:
            stats: Stats dictionary from Gemini CLI response.

        Returns:
            GeminiCLIUsage instance with parsed token counts.
        """
        # Find model tokens (structure: models.{model_name}.tokens)
        models = stats.get("models", {})
        for model_name, model_data in models.items():
            if isinstance(model_data, dict):
                tokens = model_data.get("tokens", {})
                if isinstance(tokens, dict):
                    return cls(
                        prompt_tokens=tokens.get("prompt", 0),
                        candidates_tokens=tokens.get("candidates", 0),
                        total_tokens=tokens.get("total", 0),
                        cached_tokens=tokens.get("cached", 0),
                    )
        # No model data found - return defaults
        return cls()


@dataclass
class GeminiCLIResponse:
    """Structured response from Gemini CLI JSON output.

    Parses the JSON output from `gemini -p --output-format json` command.

    JSON structure from CLI:
    ```json
    {
      "response": "AI-generated content",
      "stats": {
        "models": {"gemini-2.5-flash": {"tokens": {...}}}
      },
      "error": null
    }
    ```

    Key differences from ClaudeCLIResponse:
    - content comes from "response" field (not result.content[0].text)
    - token fields use prompt/candidates/total (not input_tokens/output_tokens)
    - stats nested under models[model_name].tokens
    - error field in JSON body (not just stderr)

    Attributes:
        content: Extracted text from response field.
        usage: Token usage statistics.
        raw: Full JSON response for debugging.
        error: Error dict from JSON body (if any).
    """

    content: str = ""
    usage: GeminiCLIUsage = field(default_factory=GeminiCLIUsage)
    raw: dict[str, Any] = field(default_factory=dict)
    error: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Convert response to dictionary for JSON serialization."""
        usage_dict = self.usage.to_dict() if self.usage else GeminiCLIUsage().to_dict()
        return {
            "content": self.content,
            "usage": usage_dict,
            "raw": self.raw,
            "error": self.error,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GeminiCLIResponse:
        """Create response from dictionary.

        Args:
            data: Dictionary with response fields.

        Returns:
            GeminiCLIResponse instance.
        """
        # Extract content from response field
        content = data.get("response", "")

        # Parse usage from stats
        stats = data.get("stats", {})
        usage = GeminiCLIUsage.from_stats(stats) if stats else GeminiCLIUsage()

        # Get error field (may be None or dict)
        error = data.get("error")

        return cls(
            content=content,
            usage=usage,
            raw=data,
            error=error,
        )

    @classmethod
    def from_json(cls, json_str: str) -> GeminiCLIResponse:
        """Parse CLI JSON output into response.

        Handles potential non-JSON lines (debug output) by finding the JSON line.

        Args:
            json_str: JSON string from CLI stdout (may include debug lines).

        Returns:
            GeminiCLIResponse instance.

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


class GeminiCLIWrapper:
    """Wrapper for executing Gemini CLI commands.

    Builds and executes `gemini -p` commands with JSON output, parsing
    responses into GeminiCLIResponse objects.

    Usage:
        wrapper = GeminiCLIWrapper(model="gemini-2.5-flash")
        response = await wrapper.execute("Analyze this UI design")
        print(response.content)
        print(f"Used {response.usage.total_tokens} tokens")

    Key differences from ClaudeCLIWrapper:
    - Uses --yolo flag instead of --dangerously-skip-permissions
    - No --max-turns equivalent (single-shot execution)
    - Model default is gemini-2.5-flash (not sonnet)
    - Uses process-level timeout (anyio.fail_after), NOT Gemini's --timeout flag
      (Gemini's --timeout has documented bugs with MCP servers)

    Attributes:
        model: Gemini model to use (e.g., "gemini-2.5-flash", "gemini-2.5-pro").
        timeout: Default timeout in seconds.
        auto_approve: Whether to use --yolo flag for automatic tool approval.
    """

    def __init__(
        self,
        model: str = "gemini-2.5-flash",
        timeout: float = _DEFAULT_TIMEOUT,
        auto_approve: bool = True,
    ) -> None:
        """Initialize GeminiCLIWrapper.

        Args:
            model: Gemini model to use (default: "gemini-2.5-flash").
            timeout: Default timeout in seconds (default: 300).
            auto_approve: Use --yolo flag for auto tool approval (default: True).
                         REQUIRED for automation - without it CLI prompts for approval.
        """
        self._model = model
        self._timeout = timeout
        self._auto_approve = auto_approve

    @property
    def model(self) -> str:
        """Get the configured model."""
        return self._model

    @property
    def timeout(self) -> float:
        """Get the default timeout."""
        return self._timeout

    @property
    def auto_approve(self) -> bool:
        """Get the auto_approve setting."""
        return self._auto_approve

    def _build_command(self, prompt: str) -> list[str]:
        """Build the CLI command array.

        Args:
            prompt: The prompt to send to Gemini.

        Returns:
            Command array for subprocess execution.
        """
        cmd = ["gemini", "-p", "--output-format", "json"]

        # Add model (use --model flag)
        if self._model:
            cmd.extend(["--model", self._model])

        # Add yolo flag for automation (REQUIRED - without it CLI blocks on tool approvals)
        if self._auto_approve:
            cmd.append("--yolo")

        # Add the prompt as the last argument
        cmd.append(prompt)

        return cmd

    async def execute(
        self,
        prompt: str,
        timeout: float | None = None,
    ) -> GeminiCLIResponse:
        """Execute a prompt and return structured response.

        Runs the Gemini CLI with the given prompt and parses the JSON output.
        Uses anyio.fail_after for timeout handling (NOT Gemini's --timeout flag).

        Args:
            prompt: The prompt to send to Gemini.
            timeout: Timeout in seconds (defaults to instance timeout).

        Returns:
            GeminiCLIResponse with parsed content and usage.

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
            "Executing Gemini CLI",
            command=cmd_str,
            timeout=effective_timeout,
            model=self._model,
        )

        try:
            # Execute subprocess with timeout using anyio.fail_after
            # DO NOT use Gemini's --timeout flag - it has bugs with MCP servers
            with anyio.fail_after(effective_timeout):
                result = await anyio.run_process(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
        except TimeoutError as e:
            logger.error(
                "Gemini CLI timed out",
                timeout=effective_timeout,
                model=self._model,
            )
            raise GSDTimeoutError(
                f"Gemini CLI timed out after {effective_timeout}s",
                details={"timeout": effective_timeout, "model": self._model},
            ) from e

        stdout = result.stdout.decode("utf-8", errors="replace")
        stderr = result.stderr.decode("utf-8", errors="replace")

        logger.debug(
            "Gemini CLI completed",
            returncode=result.returncode,
            stdout_bytes=len(result.stdout),
            stderr_bytes=len(result.stderr),
        )

        # Check for non-zero exit code and classify error
        if result.returncode != 0:
            logger.error(
                "Gemini CLI failed",
                returncode=result.returncode,
                stderr=stderr[:200] if stderr else None,
            )
            # Use error classifier to determine transient vs permanent
            error = classify_error(stderr, result.returncode, cmd_str)
            raise error

        # Parse JSON response
        response = GeminiCLIResponse.from_json(stdout)

        # Check for error in response body (Gemini returns errors in JSON body too)
        if response.error:
            error_msg = response.error.get("message", str(response.error))
            logger.error(
                "Gemini CLI error in response",
                error=error_msg,
                model=self._model,
            )
            error = classify_error(error_msg, result.returncode, cmd_str)
            raise error

        logger.info(
            "Gemini CLI response parsed",
            content_length=len(response.content),
            prompt_tokens=response.usage.prompt_tokens,
            candidates_tokens=response.usage.candidates_tokens,
        )

        return response

    async def execute_with_retry(
        self,
        prompt: str,
        timeout: float | None = None,
        max_retries: int = 3,
        base_delay: float = 1.0,
    ) -> GeminiCLIResponse:
        """Execute with automatic retry on transient errors.

        Wraps execute() with retry logic for transient errors like rate limits
        and timeouts. Uses exponential backoff between retries.

        Args:
            prompt: The prompt to send to Gemini.
            timeout: Timeout in seconds (defaults to instance timeout).
            max_retries: Maximum number of retry attempts (default: 3).
            base_delay: Base delay in seconds for exponential backoff (default: 1.0).

        Returns:
            GeminiCLIResponse with parsed content and usage.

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
                        "Max retries exceeded for Gemini CLI",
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
                    "Retrying Gemini CLI after transient error",
                    attempt=attempt + 1,
                    delay_seconds=delay,
                    error=str(e),
                )

                await anyio.sleep(delay)

        # Should never reach here, but satisfy type checker
        if last_error is not None:
            raise last_error
        raise RuntimeError("Unexpected retry loop exit")
