"""QA Agent for test execution and failure analysis.

Provides the QA Agent that runs tests via subprocess and uses Claude
to analyze failures and generate fix instructions.

Based on COORD-04 requirement and 06-RESEARCH.md patterns:
- Test execution via subprocess (not via Claude CLI)
- Failure analysis via Claude CLI
- Structured result with verdict, analysis, and fix instructions

Supports optional sandbox isolation (SAFE-01, SAFE-02) and metrics tracking (OBS-01).
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, asdict
from enum import Enum
from string import Template
from typing import TYPE_CHECKING, Any

import anyio

from .claude_cli import ClaudeCLIWrapper
from .logging import get_logger
from .tracing import trace_span
from .async_sandbox import AsyncDockerSandbox, ContainerConfig, SandboxResult
from .metrics import MetricsCollector, track_operation

if TYPE_CHECKING:
    pass

logger = get_logger(__name__)


class QAVerdict(str, Enum):
    """Verdict from QA validation.

    Values are lowercase strings for JSON serialization compatibility.
    """

    PASS = "pass"
    FAIL = "fail"
    ERROR = "error"


@dataclass
class TestResult:
    """Result from test command execution.

    Attributes:
        returncode: Exit code from test command.
        stdout: Standard output from test command.
        stderr: Standard error from test command.
        timed_out: Whether the test command timed out.
    """

    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Convert test result to dictionary for JSON serialization."""
        return asdict(self)


# QA analysis prompt template
# Uses $variable syntax for string.Template safe substitution
QA_ANALYSIS_PROMPT = """You are a QA engineer analyzing test failures for an automated coding system.

## Test Execution Details
Command: $test_command
Exit Code: $exit_code
Working Directory: $working_dir

## Test Output
```
$stdout
```

## Test Errors
```
$stderr
```

## Original Task
$task_description

## Instructions
Analyze the test failure and provide actionable feedback for the developer.

IMPORTANT:
- Focus on the ROOT CAUSE, not symptoms
- Provide SPECIFIC fix instructions, not general advice
- If this looks like a timeout (exit code 124), say so explicitly
- If tests actually passed (exit code 0), confirm success

Respond ONLY with valid JSON in this exact format:
{"verdict": "fail", "failure_summary": "brief summary", "root_cause": "what went wrong", "fix_instructions": "specific steps to fix"}

For passing tests:
{"verdict": "pass", "failure_summary": null, "root_cause": null, "fix_instructions": null}

For timeout errors (exit code 124):
{"verdict": "error", "failure_summary": "Test execution timed out", "root_cause": "timeout", "fix_instructions": "Investigate slow tests or increase timeout"}
"""


def _extract_json(text: str) -> str:
    """Extract JSON object from text that may contain other content.

    Handles:
    - Clean JSON strings
    - JSON embedded in prose
    - JSON inside markdown code blocks
    - Nested braces within the JSON

    Args:
        text: Text that may contain a JSON object.

    Returns:
        Extracted JSON string.

    Raises:
        ValueError: If no valid JSON object found.
    """
    text = text.strip()

    # Try direct parse first (clean JSON)
    if text.startswith("{") and text.endswith("}"):
        return text

    # Remove markdown code blocks if present
    # Handle ```json\n{...}\n``` and ```{...}```
    code_block_pattern = r"```(?:json)?\s*(\{[\s\S]*?\})\s*```"
    code_match = re.search(code_block_pattern, text)
    if code_match:
        return code_match.group(1).strip()

    # Find the JSON object by matching braces
    start_idx = text.find("{")
    if start_idx == -1:
        raise ValueError(f"No JSON object found in text: {text[:100]}...")

    # Track brace depth to find matching closing brace
    depth = 0
    in_string = False
    escape = False
    end_idx = start_idx

    for i, char in enumerate(text[start_idx:], start=start_idx):
        if escape:
            escape = False
            continue

        if char == "\\":
            escape = True
            continue

        if char == '"' and not escape:
            in_string = not in_string
            continue

        if in_string:
            continue

        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                end_idx = i
                break

    if depth != 0:
        raise ValueError(f"Unbalanced braces in JSON: {text[:100]}...")

    return text[start_idx : end_idx + 1]


class QAAgent:
    """QA Agent that validates code via test execution.

    Runs tests via subprocess, then uses Claude to analyze failures
    and generate fix instructions.

    Supports:
    - Sandbox mode: Isolated test execution in Docker containers (SAFE-01, SAFE-02)
    - Metrics tracking: Records latency, errors, and token usage (OBS-01)

    Usage:
        cli = ClaudeCLIWrapper(model="sonnet")
        qa = QAAgent(cli, max_test_timeout=300)
        result = await qa.validate(
            task_id="123",
            task_description="Implement user login",
            test_command="pytest tests/test_auth.py",
            working_dir="/path/to/project",
        )
        if result["verdict"] == "pass":
            # Tests passed
        else:
            # Use result["fix_instructions"] for retry

    Sandbox mode:
        qa = QAAgent(cli, use_sandbox=True)  # Uses default container config
        # or
        sandbox = AsyncDockerSandbox(ContainerConfig(mem_limit="1g"))
        qa = QAAgent(cli, use_sandbox=True, sandbox=sandbox)

    Metrics mode:
        collector = MetricsCollector()
        qa = QAAgent(cli, metrics=collector, agent_id="qa-123")
    """

    def __init__(
        self,
        cli: ClaudeCLIWrapper,
        max_test_timeout: int = 300,
        use_sandbox: bool = False,
        sandbox: AsyncDockerSandbox | None = None,
        metrics: MetricsCollector | None = None,
        agent_id: str = "qa-default",
    ) -> None:
        """Initialize QAAgent.

        Args:
            cli: ClaudeCLIWrapper instance for failure analysis.
            max_test_timeout: Maximum timeout for test execution in seconds (default: 300).
            use_sandbox: If True, run tests in Docker container for isolation.
            sandbox: Optional AsyncDockerSandbox instance. If use_sandbox=True and
                    sandbox is None, creates a default sandbox.
            metrics: Optional MetricsCollector for recording operation metrics.
            agent_id: Identifier for this agent instance (for metrics tracking).
        """
        self._cli = cli
        self._max_test_timeout = max_test_timeout
        self._analysis_template = Template(QA_ANALYSIS_PROMPT)
        self._use_sandbox = use_sandbox
        self._sandbox = sandbox
        self._metrics = metrics
        self._agent_id = agent_id
        self._owns_sandbox = False

        # Create default sandbox if needed
        if use_sandbox and sandbox is None:
            self._sandbox = AsyncDockerSandbox()
            self._owns_sandbox = True

    @property
    def max_test_timeout(self) -> int:
        """Get the maximum test timeout."""
        return self._max_test_timeout

    @property
    def use_sandbox(self) -> bool:
        """Get whether sandbox mode is enabled."""
        return self._use_sandbox

    @property
    def agent_id(self) -> str:
        """Get the agent identifier."""
        return self._agent_id

    async def cleanup(self) -> None:
        """Clean up resources.

        Closes the sandbox if this agent owns it (created internally).
        Should be called when done with the agent.
        """
        if self._owns_sandbox and self._sandbox is not None:
            await self._sandbox.cleanup()
            self._sandbox = None
            self._owns_sandbox = False

    async def __aenter__(self) -> "QAAgent":
        """Async context manager entry."""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Async context manager exit - ensures cleanup."""
        await self.cleanup()

    async def _run_tests(
        self,
        command: str,
        cwd: str,
        timeout: int,
    ) -> TestResult:
        """Execute test command with timeout.

        Uses sandbox if enabled, otherwise runs directly via subprocess.

        Args:
            command: Test command to execute (e.g., "pytest tests/").
            cwd: Working directory for test execution.
            timeout: Timeout in seconds.

        Returns:
            TestResult with exit code, stdout, stderr, and timeout flag.
        """
        logger.debug(
            "Running tests",
            command=command,
            cwd=cwd,
            timeout=timeout,
            use_sandbox=self._use_sandbox,
        )

        # Use sandbox if enabled
        if self._use_sandbox and self._sandbox is not None:
            return await self._run_tests_sandboxed(command, cwd, timeout)

        # Direct execution via subprocess
        return await self._run_tests_direct(command, cwd, timeout)

    async def _run_tests_sandboxed(
        self,
        command: str,
        cwd: str,
        timeout: int,
    ) -> TestResult:
        """Execute test command in Docker sandbox.

        Args:
            command: Test command to execute.
            cwd: Working directory (mounted as /workspace in container).
            timeout: Timeout in seconds.

        Returns:
            TestResult with exit code, stdout, stderr, and timeout flag.
        """
        assert self._sandbox is not None, "Sandbox must be initialized"

        result: SandboxResult = await self._sandbox.run_command(
            command=command,
            working_dir=cwd,
            timeout_seconds=timeout,
        )

        logger.debug(
            "Sandboxed test execution completed",
            returncode=result.exit_code,
            timed_out=result.timed_out,
            duration_ms=result.duration_ms,
        )

        return TestResult(
            returncode=result.exit_code,
            stdout=result.stdout,
            stderr=result.stderr,
            timed_out=result.timed_out,
        )

    async def _run_tests_direct(
        self,
        command: str,
        cwd: str,
        timeout: int,
    ) -> TestResult:
        """Execute test command directly via subprocess.

        Args:
            command: Test command to execute.
            cwd: Working directory for test execution.
            timeout: Timeout in seconds.

        Returns:
            TestResult with exit code, stdout, stderr, and timeout flag.
        """
        # Build shell command - anyio.run_process doesn't support shell=True
        # so we use /bin/sh -c to execute shell commands
        shell_cmd = ["/bin/sh", "-c", command]

        try:
            with anyio.fail_after(timeout):
                result = await anyio.run_process(
                    shell_cmd,
                    cwd=cwd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    check=False,  # Don't raise on non-zero exit - we handle it
                )

                stdout = result.stdout.decode("utf-8", errors="replace")
                stderr = result.stderr.decode("utf-8", errors="replace")

                logger.debug(
                    "Test execution completed",
                    returncode=result.returncode,
                    stdout_lines=stdout.count("\n"),
                    stderr_lines=stderr.count("\n"),
                )

                return TestResult(
                    returncode=result.returncode,
                    stdout=stdout,
                    stderr=stderr,
                    timed_out=False,
                )

        except TimeoutError:
            logger.warning(
                "Test execution timed out",
                command=command,
                timeout=timeout,
            )
            return TestResult(
                returncode=124,  # Standard timeout exit code
                stdout="",
                stderr=f"Test execution timed out after {timeout}s",
                timed_out=True,
            )

    async def _analyze_failure(
        self,
        test_command: str,
        exit_code: int,
        stdout: str,
        stderr: str,
        task_description: str,
        working_dir: str,
    ) -> dict[str, Any]:
        """Analyze test failure using Claude CLI.

        Records metrics via track_operation if metrics collector is configured.

        Args:
            test_command: The test command that was executed.
            exit_code: Exit code from test execution.
            stdout: Standard output from test execution.
            stderr: Standard error from test execution.
            task_description: Description of the task being tested.
            working_dir: Working directory for test execution.

        Returns:
            Dictionary with failure_summary, root_cause, and fix_instructions.
        """
        # Truncate stdout/stderr to avoid token limits
        max_output_chars = 4000
        stdout_truncated = stdout[:max_output_chars]
        if len(stdout) > max_output_chars:
            stdout_truncated += f"\n... (truncated {len(stdout) - max_output_chars} chars)"

        stderr_truncated = stderr[:max_output_chars]
        if len(stderr) > max_output_chars:
            stderr_truncated += f"\n... (truncated {len(stderr) - max_output_chars} chars)"

        # Format the analysis prompt
        prompt = self._analysis_template.safe_substitute(
            test_command=test_command,
            exit_code=str(exit_code),
            working_dir=working_dir,
            stdout=stdout_truncated or "(empty)",
            stderr=stderr_truncated or "(empty)",
            task_description=task_description,
        )

        logger.debug(
            "Analyzing failure with Claude",
            test_command=test_command,
            exit_code=exit_code,
        )

        try:
            # Use metrics tracking if configured
            if self._metrics:
                with track_operation(self._metrics, "qa", self._agent_id) as ctx:
                    response = await self._cli.execute(prompt)
                    # Record token usage from response
                    ctx["input_tokens"] = response.usage.input_tokens
                    ctx["output_tokens"] = response.usage.output_tokens
                    ctx["cache_read_tokens"] = response.usage.cache_read_input_tokens
                    ctx["cache_write_tokens"] = response.usage.cache_creation_input_tokens
            else:
                response = await self._cli.execute(prompt)

            # Extract JSON from response
            json_str = _extract_json(response.content)
            analysis = json.loads(json_str)

            logger.info(
                "Failure analysis complete",
                verdict=analysis.get("verdict"),
                has_fix_instructions=bool(analysis.get("fix_instructions")),
            )

            return {
                "failure_summary": analysis.get("failure_summary"),
                "root_cause": analysis.get("root_cause"),
                "fix_instructions": analysis.get("fix_instructions"),
            }

        except (ValueError, json.JSONDecodeError) as e:
            logger.error(
                "Failed to parse analysis response",
                error=str(e),
            )
            # Return generic analysis on parse failure
            return {
                "failure_summary": f"Test failed with exit code {exit_code}",
                "root_cause": "Unable to parse failure analysis",
                "fix_instructions": "Review test output manually",
            }

        except Exception as e:
            logger.error(
                "Error during failure analysis",
                error=str(e),
            )
            # Return error analysis
            return {
                "failure_summary": f"Test failed with exit code {exit_code}",
                "root_cause": f"Analysis error: {str(e)}",
                "fix_instructions": "Review test output manually and retry",
            }

    async def validate(
        self,
        task_id: str,
        task_description: str,
        test_command: str,
        working_dir: str,
        timeout: int = 300,
    ) -> dict[str, Any]:
        """Run tests and validate results.

        Args:
            task_id: Unique identifier for the task.
            task_description: Description of the task being validated.
            test_command: Test command to execute.
            working_dir: Working directory for test execution.
            timeout: Timeout for test execution in seconds (default: 300).

        Returns:
            Dictionary matching QAOutput schema structure:
            - task_id: str
            - verdict: "pass" | "fail" | "error"
            - test_exit_code: int
            - test_stdout: str
            - test_stderr: str
            - failure_analysis: str | None
            - fix_instructions: str | None
        """
        # Enforce max timeout
        effective_timeout = min(timeout, self._max_test_timeout)

        with trace_span("qa_validation", task_id=task_id):
            # Run tests
            test_result = await self._run_tests(
                command=test_command,
                cwd=working_dir,
                timeout=effective_timeout,
            )

            # Handle timeout
            if test_result.timed_out:
                logger.warning(
                    "Test validation failed: timeout",
                    task_id=task_id,
                    timeout=effective_timeout,
                )
                return {
                    "task_id": task_id,
                    "verdict": QAVerdict.ERROR.value,
                    "test_exit_code": test_result.returncode,
                    "test_stdout": test_result.stdout,
                    "test_stderr": test_result.stderr,
                    "failure_analysis": "Test execution timed out",
                    "fix_instructions": f"Tests exceeded {effective_timeout}s timeout. Investigate slow tests or increase timeout.",
                }

            # Handle passing tests
            if test_result.returncode == 0:
                logger.info(
                    "Test validation passed",
                    task_id=task_id,
                    exit_code=0,
                )
                return {
                    "task_id": task_id,
                    "verdict": QAVerdict.PASS.value,
                    "test_exit_code": 0,
                    "test_stdout": test_result.stdout,
                    "test_stderr": test_result.stderr,
                    "failure_analysis": None,
                    "fix_instructions": None,
                }

            # Handle failing tests - analyze with Claude
            logger.info(
                "Test validation failed, analyzing",
                task_id=task_id,
                exit_code=test_result.returncode,
            )

            analysis = await self._analyze_failure(
                test_command=test_command,
                exit_code=test_result.returncode,
                stdout=test_result.stdout,
                stderr=test_result.stderr,
                task_description=task_description,
                working_dir=working_dir,
            )

            return {
                "task_id": task_id,
                "verdict": QAVerdict.FAIL.value,
                "test_exit_code": test_result.returncode,
                "test_stdout": test_result.stdout,
                "test_stderr": test_result.stderr,
                "failure_analysis": analysis.get("failure_summary"),
                "fix_instructions": analysis.get("fix_instructions"),
            }
