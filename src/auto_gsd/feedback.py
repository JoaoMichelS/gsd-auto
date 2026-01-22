"""Feedback loop controller for QA validation and retry logic.

Integrates QA Agent with Orchestrator FSM to manage the QA->Coder feedback loop.
Implements COORD-04: QA feedback loops back to Coder Agent.

The controller:
1. Runs QA validation via QAAgent
2. Transitions orchestrator based on validation results
3. Generates FeedbackMessage for retry attempts
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .exceptions import HandoffValidationError
from .logging import get_logger
from .orchestrator import Orchestrator, OrchestratorState
from .qa_agent import QAAgent
from .tracing import trace_span
from .validation import FeedbackMessage, QAInput, QAOutput, ValidationGate

if TYPE_CHECKING:
    pass

logger = get_logger(__name__)


class FeedbackLoopController:
    """Controller for QA validation feedback loops.

    Coordinates QA validation, FSM transitions, and retry logic between
    the QA Agent and Coder Agent via the Orchestrator state machine.

    Usage:
        controller = FeedbackLoopController(orchestrator, qa_agent)

        # After coder produces output
        result = await controller.run_qa_validation({
            "task_id": "123",
            "task_description": "Implement user login",
            "coder_output": {
                "files_modified": ["auth.py"],
                "test_command": "pytest tests/test_auth.py",
                "description": "Added login function",
            },
            "working_directory": "/project",
            "timeout_seconds": 300,
        })

        if result["verdict"] != "pass":
            feedback = controller.get_feedback_for_retry()
            # Use feedback.to_prompt() to send to coder
    """

    def __init__(
        self,
        orchestrator: Orchestrator,
        qa_agent: QAAgent,
    ) -> None:
        """Initialize FeedbackLoopController.

        Args:
            orchestrator: Orchestrator instance for FSM transitions.
            qa_agent: QAAgent instance for test validation.
        """
        self._orchestrator = orchestrator
        self._qa_agent = qa_agent
        self._qa_history: list[dict[str, Any]] = []
        self._qa_input_gate: ValidationGate[QAInput] = ValidationGate(
            QAInput, "coder_to_qa"
        )

    @property
    def orchestrator(self) -> Orchestrator:
        """Get the orchestrator instance."""
        return self._orchestrator

    @property
    def qa_agent(self) -> QAAgent:
        """Get the QA agent instance."""
        return self._qa_agent

    @property
    def qa_history(self) -> list[dict[str, Any]]:
        """Get a copy of the QA validation history.

        Returns:
            Copy of the QA history list to prevent external mutation.
        """
        return self._qa_history.copy()

    async def run_qa_validation(self, qa_input_data: dict[str, Any]) -> dict[str, Any]:
        """Run QA validation and handle FSM transitions.

        Validates input, runs tests via QAAgent, stores result in history,
        and transitions orchestrator based on verdict.

        Args:
            qa_input_data: Dictionary matching QAInput schema with:
                - task_id: str
                - task_description: str
                - coder_output: dict with files_modified, test_command, description
                - working_directory: str
                - timeout_seconds: int (optional, default 300)

        Returns:
            Dictionary matching QAOutput schema with validation results.

        Raises:
            HandoffValidationError: If qa_input_data fails validation.
        """
        # Get task_id for tracing (may fail validation, so handle gracefully)
        task_id = qa_input_data.get("task_id", "unknown")

        with trace_span("feedback_qa_validation", task_id=task_id):
            # Validate input with gate
            logger.debug(
                "Validating QA input",
                task_id=task_id,
            )
            validated_input = self._qa_input_gate.validate(qa_input_data)

            # Extract fields from validated input
            coder_output = validated_input.coder_output

            logger.info(
                "Running QA validation",
                task_id=validated_input.task_id,
                test_command=coder_output.test_command,
                files_modified=coder_output.files_modified,
            )

            # Run QA validation
            result = await self._qa_agent.validate(
                task_id=validated_input.task_id,
                task_description=validated_input.task_description,
                test_command=coder_output.test_command,
                working_dir=validated_input.working_directory,
                timeout=validated_input.timeout_seconds,
            )

            # Store result in history
            self._qa_history.append(result)

            logger.info(
                "QA validation complete",
                task_id=validated_input.task_id,
                verdict=result["verdict"],
                exit_code=result.get("test_exit_code"),
            )

            # Handle result with FSM transitions
            self._handle_qa_result(result)

            return result

    def _handle_qa_result(self, result: dict[str, Any]) -> None:
        """Handle QA result by transitioning orchestrator state.

        For passing results:
        - Calls complete_work() to move to evaluating
        - Calls evaluate_pass() to move to complete
        - Clears QA history

        For failing results:
        - Calls complete_work() to move to evaluating
        - Calls evaluate_fail() which either retries or escalates

        Args:
            result: QA validation result dictionary.
        """
        task_id = result.get("task_id", "unknown")
        verdict = result.get("verdict", "fail")

        with trace_span("handle_qa_result", task_id=task_id, verdict=verdict):
            # Move from work state (coding/designing/testing) to evaluating
            self._orchestrator.complete_work(result)

            if verdict == "pass":
                logger.info(
                    "QA passed, completing task",
                    task_id=task_id,
                )
                self._orchestrator.evaluate_pass()
                # Clear history on success
                self.clear_history()
            else:
                # evaluate_fail handles retry vs escalation internally
                self._orchestrator.evaluate_fail()

                if self._orchestrator.state == OrchestratorState.ESCALATING:
                    logger.warning(
                        "QA failed at max retries, escalating",
                        task_id=task_id,
                        retry_count=self._orchestrator.retry_count,
                    )
                else:
                    logger.info(
                        "QA failed, retrying",
                        task_id=task_id,
                        retry_count=self._orchestrator.retry_count,
                        state=self._orchestrator.state.value,
                    )

    def get_feedback_for_retry(self) -> FeedbackMessage | None:
        """Generate feedback message for coder retry.

        Creates a FeedbackMessage from the last QA result and orchestrator
        context. Use feedback.to_prompt() to get the retry prompt.

        Returns:
            FeedbackMessage with retry context, or None if no history.
        """
        if not self._qa_history:
            logger.debug("No QA history for feedback")
            return None

        last_result = self._qa_history[-1]
        current_task = self._orchestrator.current_task

        # Get original task description from current task or QA result
        original_task = ""
        if current_task:
            original_task = current_task.description
        elif "task_description" in last_result:
            # Fallback - QAOutput doesn't have task_description, but we stored it
            original_task = last_result.get("task_description", "")

        # Build QAOutput from result dict
        qa_output = QAOutput(
            task_id=last_result.get("task_id", "unknown"),
            verdict=last_result.get("verdict", "fail"),
            test_exit_code=last_result.get("test_exit_code", 1),
            test_stdout=last_result.get("test_stdout", ""),
            test_stderr=last_result.get("test_stderr", ""),
            failure_analysis=last_result.get("failure_analysis"),
            fix_instructions=last_result.get("fix_instructions"),
        )

        feedback = FeedbackMessage(
            original_task=original_task,
            qa_result=qa_output,
            retry_count=self._orchestrator.retry_count,
            max_retries=self._orchestrator._max_retries,
        )

        logger.debug(
            "Generated feedback for retry",
            task_id=qa_output.task_id,
            retry_count=feedback.retry_count,
        )

        return feedback

    def clear_history(self) -> None:
        """Clear the QA validation history."""
        self._qa_history.clear()
        logger.debug("QA history cleared")


__all__ = ["FeedbackLoopController"]
