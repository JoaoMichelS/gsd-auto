"""Auto-GSD Runner - Main entry point for autonomous execution.

This module provides the main orchestration loop that coordinates all agents:
- Task Router (Claude Haiku) - classifies tasks
- Design Agent (Gemini) - handles UI/UX tasks
- Coder Agent (via JS GSD) - implements code
- QA Agent (Claude) - validates and tests

Usage:
    # As a script
    python -m auto_gsd.runner --task "Add dark mode toggle"

    # As a library
    from auto_gsd.runner import AutoGSD

    async def main():
        gsd = AutoGSD()
        await gsd.run("Add dark mode toggle to settings")
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .async_sandbox import AsyncDockerSandbox
from .claude_cli import ClaudeCLIWrapper
from .config import get_settings
from .context import set_correlation_id
from .design_agent import DesignAgent
from .design_handoff import DesignHandoff
from .escalation import EscalationHandler
from .exceptions import PermanentError, TransientError
from .exceptions import TimeoutError as GSDTimeoutError
from .feedback import FeedbackLoopController
from .gemini_cli import GeminiCLIWrapper
from .gsd_wrapper import GSDWrapper
from .logging import get_logger
from .metrics import MetricsCollector
from .orchestrator import Orchestrator, OrchestratorState, Task
from .protocol import TaskRequest
from .qa_agent import QAAgent
from .queue import Priority, PriorityTaskQueue
from .router import TaskCategory, TaskRouter
from .state import StateManager
from .tracing import trace_span
from .validation import CoderOutput, ValidationGate

logger = get_logger(__name__)


@dataclass
class AutoGSDConfig:
    """Configuration for AutoGSD runner.

    Attributes:
        project_dir: Project directory to work on.
        planning_dir: Directory for planning state files.
        use_sandbox: Enable Docker sandbox for test execution.
        max_retries: Maximum retries before human escalation.
        claude_model: Claude model for routing/QA (haiku, sonnet, opus).
        gemini_model: Gemini model for design (gemini-2.0-flash, etc).
        dry_run: If True, don't execute agents, just log what would happen.
        use_gsd: If True, use JS GSD subprocess for coding tasks.
        gsd_fallback: If True, fallback to Claude CLI if GSD fails.
    """

    project_dir: Path = field(default_factory=Path.cwd)
    planning_dir: Path = field(default_factory=lambda: Path(".planning"))
    use_sandbox: bool = True
    max_retries: int = 3
    claude_model: str = "haiku"
    gemini_model: str = "gemini-2.0-flash"
    dry_run: bool = False
    use_gsd: bool = True
    gsd_fallback: bool = False


class AutoGSD:
    """Main Auto-GSD orchestrator.

    Coordinates all agents for autonomous task execution:
    1. Task submitted → Router classifies
    2. DESIGN tasks → DesignAgent produces spec
    3. CODE tasks → JS GSD executes
    4. TEST tasks → QA Agent validates
    5. Feedback loops until pass or escalation

    Example:
        gsd = AutoGSD()
        await gsd.run("Add user authentication")
    """

    def __init__(self, config: AutoGSDConfig | None = None) -> None:
        """Initialize Auto-GSD with configuration.

        Args:
            config: Optional configuration. Uses defaults if not provided.
        """
        self.config = config or AutoGSDConfig()
        self._settings = get_settings()

        # Core components (lazy initialized)
        self._claude_cli: ClaudeCLIWrapper | None = None
        self._gemini_cli: GeminiCLIWrapper | None = None
        self._router: TaskRouter | None = None
        self._design_agent: DesignAgent | None = None
        self._qa_agent: QAAgent | None = None
        self._orchestrator: Orchestrator | None = None
        self._sandbox: AsyncDockerSandbox | None = None
        self._gsd_wrapper: GSDWrapper | None = None
        self._metrics = MetricsCollector()
        self._state_manager = StateManager(
            state_dir=self.config.planning_dir / "state",
        )
        self._escalation_handler = EscalationHandler(
            escalation_dir=self.config.planning_dir / "escalations",
        )

        # Validation gates (using CoderOutput for code validation)
        self._code_gate = ValidationGate[CoderOutput](CoderOutput, "code_output")

    async def _init_components(self) -> None:
        """Initialize all components (lazy initialization)."""
        if self._claude_cli is not None:
            return  # Already initialized

        logger.info("Initializing Auto-GSD components...")

        # CLI wrappers
        self._claude_cli = ClaudeCLIWrapper(
            model=self.config.claude_model,
            timeout=self._settings.cli_timeout_seconds,
        )
        self._gemini_cli = GeminiCLIWrapper(
            model=self.config.gemini_model,
            timeout=self._settings.cli_timeout_seconds,
        )

        # Router
        self._router = TaskRouter(self._claude_cli)

        # Design Agent
        self._design_agent = DesignAgent(
            cli=self._gemini_cli,
            output_dir=self.config.planning_dir / "designs",
        )

        # Sandbox (optional)
        if self.config.use_sandbox:
            self._sandbox = AsyncDockerSandbox()

        # QA Agent
        self._qa_agent = QAAgent(
            cli=self._claude_cli,
            use_sandbox=self.config.use_sandbox,
            sandbox=self._sandbox,
            metrics=self._metrics,
        )

        # Orchestrator
        queue = PriorityTaskQueue()
        self._orchestrator = Orchestrator(
            queue=queue,
            router=self._router,
            state_manager=self._state_manager,
            max_retries=self.config.max_retries,
        )

        # GSD Wrapper (for coding tasks)
        if self.config.use_gsd:
            gsd_command = self._settings.gsd_command
            self._gsd_wrapper = GSDWrapper(
                command=gsd_command,
                cwd=self.config.project_dir,
                connect_timeout=self._settings.gsd_connect_timeout,
            )
            await self._gsd_wrapper.start()
            logger.info(
                "GSD subprocess started",
                pid=self._gsd_wrapper.pid,
                command=" ".join(gsd_command),
            )

        logger.info(
            "Auto-GSD initialized",
            use_sandbox=self.config.use_sandbox,
            use_gsd=self.config.use_gsd,
            claude_model=self.config.claude_model,
            gemini_model=self.config.gemini_model,
        )

    async def run(
        self,
        task_description: str,
        priority: Priority = Priority.NORMAL,
        context_files: list[str] | None = None,
    ) -> dict[str, Any]:
        """Execute a task through the autonomous pipeline.

        Args:
            task_description: Human-readable description of the task.
            priority: Task priority (HIGH, NORMAL, LOW).
            context_files: Optional list of file paths to include as context.

        Returns:
            Dictionary with execution result:
            - success: bool
            - result: Any (task result if successful)
            - error: str | None (error message if failed)
            - escalated: bool (True if escalated to human)
            - metrics: dict (execution metrics)
        """
        await self._init_components()

        # Generate correlation ID for tracing
        import uuid

        correlation_id = str(uuid.uuid4())[:8]
        set_correlation_id(correlation_id)

        logger.info(
            "Starting task execution",
            task=task_description[:100],
            priority=priority.name,
            correlation_id=correlation_id,
        )

        # Create and submit task
        task = Task(
            id=f"task-{correlation_id}",
            description=task_description,
            priority=priority,
        )

        with trace_span("auto_gsd_run", task_id=task.id):
            try:
                # Dry run mode - simulate the flow without actual execution
                if self.config.dry_run:
                    return await self._execute_dry_run(task, context_files)

                result = await self._execute_task(task, context_files)
                return result
            except Exception as e:
                logger.error("Task execution failed", error=str(e), task_id=task.id)
                return {
                    "success": False,
                    "result": None,
                    "error": str(e),
                    "escalated": False,
                    "metrics": self._metrics.get_summary(),
                }

    async def _execute_dry_run(
        self,
        task: Task,
        context_files: list[str] | None = None,
    ) -> dict[str, Any]:
        """Execute a dry-run simulation of the pipeline.

        Shows what would happen without actually calling LLM CLIs.
        """
        logger.info("[DRY RUN] Starting simulated execution")

        # Simulate classification based on keywords
        description_lower = task.description.lower()
        if any(word in description_lower for word in ["ui", "ux", "design", "style", "css", "layout"]):
            category = TaskCategory.DESIGN
        elif any(word in description_lower for word in ["test", "spec", "coverage", "qa"]):
            category = TaskCategory.TEST
        else:
            category = TaskCategory.CODE

        task.category = category
        logger.info(f"[DRY RUN] Task classified as: {category.value}")

        # Simulate phase execution
        if category == TaskCategory.DESIGN:
            logger.info("[DRY RUN] Would execute: Design Agent (Gemini)")
            logger.info("[DRY RUN]   - Generate design_specs.md")
            logger.info("[DRY RUN]   - Create component specs")
            logger.info("[DRY RUN]   - Define style guide")
            task.result = {"phase": "design", "output": "design_specs.md"}

        elif category == TaskCategory.CODE:
            agent_type = "JS GSD" if self.config.use_gsd else "Claude CLI"
            logger.info(f"[DRY RUN] Would execute: Coder Agent (via {agent_type})")
            logger.info("[DRY RUN]   - Analyze task requirements")
            logger.info("[DRY RUN]   - Generate implementation")
            logger.info("[DRY RUN]   - Create/modify files")
            task.result = {"phase": "coding", "output": "code changes", "via": agent_type}

        elif category == TaskCategory.TEST:
            logger.info("[DRY RUN] Would execute: QA Agent (Claude)")
            logger.info("[DRY RUN]   - Run tests in Docker sandbox")
            logger.info("[DRY RUN]   - Analyze test results")
            logger.info("[DRY RUN]   - Generate feedback if failed")
            task.result = {"phase": "testing", "output": "test results"}

        # Simulate evaluation
        logger.info("[DRY RUN] Would evaluate results")
        logger.info("[DRY RUN]   - Check for errors")
        logger.info("[DRY RUN]   - Verify output quality")
        logger.info("[DRY RUN]   - Pass/Fail/Escalate decision")

        logger.info("[DRY RUN] Simulation complete!")

        return {
            "success": True,
            "result": task.result,
            "error": None,
            "escalated": False,
            "dry_run": True,
            "simulated_category": category.value,
            "metrics": {},
        }

    async def _execute_task(
        self,
        task: Task,
        context_files: list[str] | None = None,
    ) -> dict[str, Any]:
        """Execute a single task through the pipeline.

        Args:
            task: Task to execute.
            context_files: Optional context files.

        Returns:
            Execution result dictionary.
        """
        assert self._orchestrator is not None
        assert self._router is not None

        # Submit to queue
        await self._orchestrator.submit_task(task)

        # Process task - this classifies and routes
        processed_task = await self._orchestrator.process_next()
        if not processed_task:
            return {
                "success": False,
                "result": None,
                "error": "Failed to process task",
                "escalated": False,
                "metrics": self._metrics.get_summary(),
            }

        # Simple state machine loop with max iterations to prevent infinite loop
        max_iterations = 10
        iteration = 0

        while iteration < max_iterations:
            iteration += 1
            state = self._orchestrator.state

            logger.debug(f"State machine iteration {iteration}, state: {state.value}")

            if state == OrchestratorState.COMPLETE:
                break

            elif state == OrchestratorState.ESCALATING:
                await self._handle_escalation(task)
                break

            elif state == OrchestratorState.DESIGNING:
                await self._handle_design(task, context_files)

            elif state == OrchestratorState.CODING:
                await self._handle_coding(task, context_files)

            elif state == OrchestratorState.TESTING:
                await self._handle_testing(task, context_files)

            elif state == OrchestratorState.EVALUATING:
                await self._handle_evaluation(task)

            elif state == OrchestratorState.CLASSIFYING:
                # This happens on retry - just wait for next iteration
                # The orchestrator should transition automatically
                logger.info("Re-classifying task after retry")
                await asyncio.sleep(0.1)

            elif state == OrchestratorState.IDLE:
                logger.warning("Unexpected IDLE state during task execution")
                break

            else:
                logger.warning(f"Unknown state: {state.value}")
                break

        if iteration >= max_iterations:
            logger.error("Max iterations reached in state machine")
            task.error = "State machine loop exceeded max iterations"

        # Handle final state
        escalated = self._orchestrator.state == OrchestratorState.ESCALATING

        # Reset for next task
        try:
            self._orchestrator.reset()
        except Exception as e:
            logger.warning(f"Error resetting orchestrator: {e}")

        return {
            "success": not escalated and task.error is None,
            "result": task.result,
            "error": task.error,
            "escalated": escalated,
            "metrics": self._metrics.get_summary(),
        }

    async def _handle_design(
        self,
        task: Task,
        context_files: list[str] | None = None,
    ) -> None:
        """Handle design phase using Design Agent."""
        assert self._design_agent is not None
        assert self._orchestrator is not None

        logger.info("Executing design phase", task_id=task.id)

        if self.config.dry_run:
            logger.info("[DRY RUN] Would execute Design Agent")
            self._orchestrator.complete_work({"dry_run": True})
            return

        try:
            with trace_span("design_phase", task_id=task.id):
                # Generate design spec
                design_spec = await self._design_agent.generate_design(
                    task_id=task.id,
                    task_description=task.description,
                )

                # Save spec to file
                spec_path = design_spec.save(self.config.planning_dir / "designs")

                # Create handoff for coder
                handoff = DesignHandoff(design_spec)
                coder_prompt = handoff.format_coder_prompt()

                task.result = {
                    "design_spec_path": str(spec_path),
                    "coder_prompt": coder_prompt,
                }

                logger.info(
                    "Design phase complete",
                    task_id=task.id,
                    spec_path=str(spec_path),
                )

                self._orchestrator.complete_work(task.result)

        except Exception as e:
            logger.error("Design phase failed", error=str(e), task_id=task.id)
            task.error = str(e)
            self._orchestrator.complete_work()

    async def _handle_coding(
        self,
        task: Task,
        context_files: list[str] | None = None,
    ) -> None:
        """Handle coding phase using GSD subprocess or Claude CLI fallback.

        Execution flow:
        1. If GSD is available, try _execute_via_gsd()
        2. On error, check if fallback is enabled
        3. If fallback enabled, try _execute_via_claude_cli()
        4. Otherwise, propagate the error for retry/escalation
        """
        assert self._orchestrator is not None

        logger.info("Executing coding phase", task_id=task.id)

        if self.config.dry_run:
            agent_type = "JS GSD" if self._gsd_wrapper else "Claude CLI"
            logger.info(f"[DRY RUN] Would execute: Coder Agent (via {agent_type})")
            self._orchestrator.complete_work({"dry_run": True})
            return

        # Build prompt with design spec if available
        prompt = f"Implement the following task:\n\n{task.description}"
        if task.result and isinstance(task.result, dict):
            if "coder_prompt" in task.result:
                prompt = task.result["coder_prompt"]

        try:
            with trace_span("coding_phase", task_id=task.id):
                # Try GSD first if available
                if self._gsd_wrapper and self._gsd_wrapper.is_running:
                    try:
                        result = await self._execute_via_gsd(task, prompt, context_files)
                        task.result = result
                        logger.info("Coding phase complete (via GSD)", task_id=task.id)
                        self._orchestrator.complete_work(task.result)
                        return
                    except (TransientError, GSDTimeoutError) as e:
                        # Transient errors - set task.error for orchestrator retry
                        logger.warning(
                            "GSD transient error",
                            error=str(e),
                            task_id=task.id,
                        )
                        if self.config.gsd_fallback:
                            logger.info("Falling back to Claude CLI", task_id=task.id)
                        else:
                            # Let orchestrator handle retry
                            task.error = str(e)
                            self._orchestrator.complete_work()
                            return
                    except PermanentError as e:
                        logger.error(
                            "GSD permanent error",
                            error=str(e),
                            task_id=task.id,
                        )
                        if self.config.gsd_fallback:
                            logger.info("Falling back to Claude CLI", task_id=task.id)
                        else:
                            # Permanent error - escalate
                            task.error = str(e)
                            self._orchestrator.complete_work()
                            return

                # Execute via Claude CLI (fallback or primary if GSD disabled)
                result = await self._execute_via_claude_cli(task, prompt, context_files)
                task.result = result
                logger.info("Coding phase complete (via Claude CLI)", task_id=task.id)
                self._orchestrator.complete_work(task.result)

        except Exception as e:
            logger.error("Coding phase failed", error=str(e), task_id=task.id)
            task.error = str(e)
            self._orchestrator.complete_work()

    async def _execute_via_gsd(
        self,
        task: Task,
        prompt: str,
        context_files: list[str] | None = None,
    ) -> dict:
        """Execute coding task via JS GSD subprocess.

        Args:
            task: The task being executed.
            prompt: The coder prompt (from design spec or task description).
            context_files: Optional list of context files.

        Returns:
            Dictionary with execution result.

        Raises:
            TransientError: Temporary failure, should retry.
            PermanentError: Permanent failure, should escalate.
            GSDTimeoutError: Request timed out.
        """
        assert self._gsd_wrapper is not None

        logger.info("Executing via GSD subprocess", task_id=task.id)

        # Create TaskRequest with prompt and context
        request = TaskRequest(
            task_type="execute",
            payload={
                "prompt": prompt,
                "task_id": task.id,
                "task_description": task.description,
                "context_files": context_files or [],
                "working_dir": str(self.config.project_dir),
            },
        )

        # Send request and wait for response
        timeout = float(self._settings.gsd_timeout_seconds)
        response = await self._gsd_wrapper.send_request(request, timeout=timeout)

        # Handle response
        if response.success:
            return {
                "output": response.result.get("output", ""),
                "files_changed": response.result.get("files_changed", []),
                "via": "gsd",
            }
        else:
            # Check if error is retryable
            error_details = response.error_details or {}
            is_retryable = error_details.get("retryable", False)

            if is_retryable:
                raise TransientError(
                    response.error or "GSD execution failed (retryable)",
                    details=error_details,
                )
            else:
                raise PermanentError(
                    response.error or "GSD execution failed",
                    details=error_details,
                )

    async def _execute_via_claude_cli(
        self,
        task: Task,
        prompt: str,
        context_files: list[str] | None = None,
    ) -> dict:
        """Execute coding task via Claude CLI (fallback).

        Args:
            task: The task being executed.
            prompt: The coder prompt.
            context_files: Optional list of context files.

        Returns:
            Dictionary with execution result.
        """
        assert self._claude_cli is not None

        logger.info("Executing via Claude CLI", task_id=task.id)

        result = await self._claude_cli.execute(
            prompt=prompt,
            working_dir=str(self.config.project_dir),
        )

        return {
            "output": result.content,
            "tokens": result.token_usage,
            "via": "claude_cli",
        }

    async def _handle_testing(
        self,
        task: Task,
        context_files: list[str] | None = None,
    ) -> None:
        """Handle testing phase using QA Agent."""
        assert self._qa_agent is not None
        assert self._orchestrator is not None

        logger.info("Executing testing phase", task_id=task.id)

        if self.config.dry_run:
            logger.info("[DRY RUN] Would execute QA Agent")
            self._orchestrator.complete_work({"dry_run": True})
            return

        try:
            with trace_span("testing_phase", task_id=task.id):
                # Run tests via QA Agent
                verdict = await self._qa_agent.evaluate(
                    task_id=task.id,
                    test_command="pytest tests/ -v",
                    working_dir=str(self.config.project_dir),
                )

                task.result = {
                    "verdict": verdict.verdict.value,
                    "passed": verdict.passed,
                    "summary": verdict.summary,
                }

                logger.info(
                    "Testing phase complete",
                    task_id=task.id,
                    verdict=verdict.verdict.value,
                )
                self._orchestrator.complete_work(task.result)

        except Exception as e:
            logger.error("Testing phase failed", error=str(e), task_id=task.id)
            task.error = str(e)
            self._orchestrator.complete_work()

    async def _handle_evaluation(self, task: Task) -> None:
        """Evaluate task result and decide next action."""
        assert self._orchestrator is not None

        logger.info("Evaluating task result", task_id=task.id)

        # Check for errors
        if task.error:
            logger.warning(
                "Task has error, marking as fail",
                task_id=task.id,
                error=task.error,
            )
            self._orchestrator.evaluate_fail()
            return

        # Check result based on task category
        if task.category == TaskCategory.TEST:
            if task.result and task.result.get("passed"):
                self._orchestrator.evaluate_pass()
            else:
                self._orchestrator.evaluate_fail()
        else:
            # For design and code, assume pass if no error
            self._orchestrator.evaluate_pass()

    async def _handle_escalation(self, task: Task) -> None:
        """Handle escalation to human after max retries."""
        logger.warning(
            "Task escalated to human",
            task_id=task.id,
            retries=self._orchestrator.retry_count if self._orchestrator else 0,
        )

        # Create escalation report
        escalation_path = await self._escalation_handler.create_escalation(
            task_id=task.id,
            task_description=task.description,
            error=task.error or "Max retries exceeded",
            context={
                "category": task.category.value if task.category else None,
                "result": task.result,
                "retries": self._orchestrator.retry_count if self._orchestrator else 0,
            },
        )

        logger.info(
            "Escalation report created",
            task_id=task.id,
            path=str(escalation_path),
        )

    def get_metrics(self) -> dict[str, Any]:
        """Get execution metrics summary.

        Returns:
            Dictionary with metrics per agent.
        """
        return self._metrics.get_summary()

    async def cleanup(self) -> None:
        """Clean up resources (GSD subprocess, sandbox, etc)."""
        if self._gsd_wrapper:
            await self._gsd_wrapper.stop()
            logger.info("GSD subprocess stopped")

        if self._sandbox:
            await self._sandbox.cleanup()
            logger.info("Sandbox cleaned up")


async def main_async(args: argparse.Namespace) -> int:
    """Async main entry point.

    Args:
        args: Parsed command line arguments.

    Returns:
        Exit code (0 for success, 1 for failure).
    """
    config = AutoGSDConfig(
        project_dir=Path(args.project_dir),
        use_sandbox=not args.no_sandbox,
        dry_run=args.dry_run,
        max_retries=args.max_retries,
    )

    gsd = AutoGSD(config)

    try:
        # Read task from file or argument
        if args.task_file:
            task_description = Path(args.task_file).read_text()
        else:
            task_description = args.task

        # Determine priority
        priority_map = {
            "high": Priority.HIGH,
            "normal": Priority.NORMAL,
            "low": Priority.LOW,
        }
        priority = priority_map.get(args.priority.lower(), Priority.NORMAL)

        # Execute
        result = await gsd.run(
            task_description=task_description,
            priority=priority,
            context_files=args.context,
        )

        # Output result
        if args.json:
            import json

            print(json.dumps(result, indent=2))
        else:
            if result["success"]:
                print(f"Task completed successfully!")
                if result["result"]:
                    print(f"Result: {result['result']}")
            elif result["escalated"]:
                print(f"Task escalated to human. Check .planning/escalations/")
            else:
                print(f"Task failed: {result['error']}")

        # Show metrics
        if args.metrics:
            print("\nMetrics:")
            metrics = gsd.get_metrics()
            for agent, stats in metrics.items():
                print(f"  {agent}: {stats}")

        return 0 if result["success"] else 1

    finally:
        await gsd.cleanup()


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Auto-GSD: Autonomous multi-LLM task execution",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Run a task
  python -m auto_gsd.runner --task "Add dark mode toggle"

  # From a file
  python -m auto_gsd.runner --task-file task.md

  # With options
  python -m auto_gsd.runner --task "Fix bug" --priority high --no-sandbox

  # Dry run (no actual execution)
  python -m auto_gsd.runner --task "Refactor auth" --dry-run
        """,
    )

    # Task specification
    task_group = parser.add_mutually_exclusive_group(required=True)
    task_group.add_argument(
        "--task", "-t",
        help="Task description to execute",
    )
    task_group.add_argument(
        "--task-file", "-f",
        help="File containing task description",
    )

    # Options
    parser.add_argument(
        "--project-dir", "-p",
        default=".",
        help="Project directory to work on (default: current dir)",
    )
    parser.add_argument(
        "--priority",
        choices=["high", "normal", "low"],
        default="normal",
        help="Task priority (default: normal)",
    )
    parser.add_argument(
        "--context", "-c",
        nargs="*",
        help="Context files to include",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=3,
        help="Max retries before escalation (default: 3)",
    )
    parser.add_argument(
        "--no-sandbox",
        action="store_true",
        help="Disable Docker sandbox for tests",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Don't execute agents, just show what would happen",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output result as JSON",
    )
    parser.add_argument(
        "--metrics",
        action="store_true",
        help="Show execution metrics",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable verbose logging",
    )

    args = parser.parse_args()

    # Configure logging
    if args.verbose:
        import os
        os.environ["AUTO_GSD_LOG_LEVEL"] = "DEBUG"

    # Run
    exit_code = asyncio.run(main_async(args))
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
