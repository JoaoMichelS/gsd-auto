"""Tests for FeedbackLoopController.

Tests cover:
1. Initialization and basic properties
2. run_qa_validation() with passing/failing validation
3. _handle_qa_result() FSM transitions
4. get_feedback_for_retry() FeedbackMessage generation
5. qa_history property behavior
6. Integration flow tests
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from auto_gsd.exceptions import HandoffValidationError
from auto_gsd.feedback import FeedbackLoopController
from auto_gsd.orchestrator import OrchestratorState
from auto_gsd.validation import FeedbackMessage


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def mock_orchestrator():
    """Create mock Orchestrator with required methods and properties."""
    orchestrator = MagicMock()
    orchestrator.state = OrchestratorState.CODING
    orchestrator.retry_count = 0
    orchestrator._max_retries = 3
    orchestrator.current_task = MagicMock()
    orchestrator.current_task.id = "task-123"
    orchestrator.current_task.description = "Implement user authentication"
    orchestrator.complete_work = MagicMock()
    orchestrator.evaluate_pass = MagicMock()
    orchestrator.evaluate_fail = MagicMock()
    return orchestrator


@pytest.fixture
def mock_qa_agent():
    """Create mock QAAgent with validate method."""
    qa_agent = MagicMock()
    qa_agent.validate = AsyncMock()
    return qa_agent


@pytest.fixture
def controller(mock_orchestrator, mock_qa_agent):
    """Create FeedbackLoopController with mocked dependencies."""
    return FeedbackLoopController(mock_orchestrator, mock_qa_agent)


@pytest.fixture
def valid_qa_input():
    """Valid QA input data matching QAInput schema."""
    return {
        "task_id": "task-123",
        "task_description": "Implement user login",
        "coder_output": {
            "files_modified": ["src/auth.py"],
            "test_command": "pytest tests/test_auth.py",
            "description": "Added login function",
        },
        "working_directory": "/project",
        "timeout_seconds": 300,
    }


@pytest.fixture
def passing_qa_result():
    """QA result for passing tests."""
    return {
        "task_id": "task-123",
        "verdict": "pass",
        "test_exit_code": 0,
        "test_stdout": "All tests passed!",
        "test_stderr": "",
        "failure_analysis": None,
        "fix_instructions": None,
    }


@pytest.fixture
def failing_qa_result():
    """QA result for failing tests."""
    return {
        "task_id": "task-123",
        "verdict": "fail",
        "test_exit_code": 1,
        "test_stdout": "FAILED test_login",
        "test_stderr": "AssertionError: expected True",
        "failure_analysis": "Login function returns wrong value",
        "fix_instructions": "Check the return statement in login()",
    }


# =============================================================================
# Initialization Tests
# =============================================================================


class TestFeedbackLoopControllerInit:
    """Tests for controller initialization."""

    def test_init_stores_orchestrator(self, mock_orchestrator, mock_qa_agent):
        """Controller stores orchestrator reference."""
        controller = FeedbackLoopController(mock_orchestrator, mock_qa_agent)
        assert controller.orchestrator is mock_orchestrator

    def test_init_stores_qa_agent(self, mock_orchestrator, mock_qa_agent):
        """Controller stores qa_agent reference."""
        controller = FeedbackLoopController(mock_orchestrator, mock_qa_agent)
        assert controller.qa_agent is mock_qa_agent

    def test_init_empty_qa_history(self, controller):
        """Controller initializes with empty QA history."""
        assert controller.qa_history == []

    def test_init_creates_validation_gate(self, controller):
        """Controller creates QAInput validation gate."""
        assert controller._qa_input_gate.name == "coder_to_qa"
        assert controller._qa_input_gate.schema_name == "QAInput"


# =============================================================================
# run_qa_validation Tests
# =============================================================================


class TestRunQAValidation:
    """Tests for run_qa_validation method."""

    @pytest.mark.anyio
    async def test_valid_input_passes_validation(
        self, controller, valid_qa_input, passing_qa_result, mock_qa_agent
    ):
        """Valid input passes validation gate."""
        mock_qa_agent.validate.return_value = passing_qa_result

        result = await controller.run_qa_validation(valid_qa_input)

        assert result == passing_qa_result

    @pytest.mark.anyio
    async def test_invalid_input_raises_validation_error(self, controller):
        """Invalid input raises HandoffValidationError."""
        invalid_input = {
            "task_id": "123",
            # Missing required fields
        }

        with pytest.raises(HandoffValidationError) as exc_info:
            await controller.run_qa_validation(invalid_input)

        assert exc_info.value.gate == "coder_to_qa"

    @pytest.mark.anyio
    async def test_calls_qa_agent_validate(
        self, controller, valid_qa_input, passing_qa_result, mock_qa_agent
    ):
        """Calls qa_agent.validate with correct arguments."""
        mock_qa_agent.validate.return_value = passing_qa_result

        await controller.run_qa_validation(valid_qa_input)

        mock_qa_agent.validate.assert_called_once_with(
            task_id="task-123",
            task_description="Implement user login",
            test_command="pytest tests/test_auth.py",
            working_dir="/project",
            timeout=300,
        )

    @pytest.mark.anyio
    async def test_stores_result_in_history(
        self, controller, valid_qa_input, passing_qa_result, mock_qa_agent
    ):
        """Stores result in qa_history."""
        mock_qa_agent.validate.return_value = passing_qa_result

        await controller.run_qa_validation(valid_qa_input)

        # History is cleared on pass, but we can check intermediate state
        # by checking with failing result
        mock_qa_agent.validate.return_value = {
            "task_id": "task-456",
            "verdict": "fail",
            "test_exit_code": 1,
            "test_stdout": "",
            "test_stderr": "Error",
            "failure_analysis": "Test failed",
            "fix_instructions": "Fix it",
        }

        await controller.run_qa_validation({
            "task_id": "task-456",
            "task_description": "Another task",
            "coder_output": {
                "files_modified": ["file.py"],
                "test_command": "pytest test.py",
                "description": "Changed something",
            },
            "working_directory": "/project",
            "timeout_seconds": 300,
        })

        # Failing results stay in history
        assert len(controller.qa_history) == 1
        assert controller.qa_history[0]["task_id"] == "task-456"

    @pytest.mark.anyio
    async def test_returns_result_dict(
        self, controller, valid_qa_input, passing_qa_result, mock_qa_agent
    ):
        """Returns the QA result dictionary."""
        mock_qa_agent.validate.return_value = passing_qa_result

        result = await controller.run_qa_validation(valid_qa_input)

        assert result["task_id"] == "task-123"
        assert result["verdict"] == "pass"

    @pytest.mark.anyio
    async def test_empty_files_modified_fails_validation(self, controller):
        """Empty files_modified list fails validation."""
        invalid_input = {
            "task_id": "123",
            "task_description": "Test",
            "coder_output": {
                "files_modified": [],  # Empty - invalid
                "test_command": "pytest",
                "description": "Test",
            },
            "working_directory": "/project",
        }

        with pytest.raises(HandoffValidationError):
            await controller.run_qa_validation(invalid_input)

    @pytest.mark.anyio
    async def test_empty_test_command_fails_validation(self, controller):
        """Empty test_command fails validation."""
        invalid_input = {
            "task_id": "123",
            "task_description": "Test",
            "coder_output": {
                "files_modified": ["file.py"],
                "test_command": "   ",  # Whitespace only - invalid
                "description": "Test",
            },
            "working_directory": "/project",
        }

        with pytest.raises(HandoffValidationError):
            await controller.run_qa_validation(invalid_input)


# =============================================================================
# _handle_qa_result Tests
# =============================================================================


class TestHandleQAResult:
    """Tests for _handle_qa_result method."""

    def test_pass_verdict_calls_evaluate_pass(
        self, controller, passing_qa_result, mock_orchestrator
    ):
        """Pass verdict calls evaluate_pass."""
        controller._handle_qa_result(passing_qa_result)

        mock_orchestrator.complete_work.assert_called_once_with(passing_qa_result)
        mock_orchestrator.evaluate_pass.assert_called_once()
        mock_orchestrator.evaluate_fail.assert_not_called()

    def test_pass_verdict_clears_history(
        self, controller, passing_qa_result, mock_orchestrator
    ):
        """Pass verdict clears QA history."""
        # Add some history first
        controller._qa_history.append({"task_id": "old"})

        controller._handle_qa_result(passing_qa_result)

        assert controller.qa_history == []

    def test_fail_verdict_calls_evaluate_fail(
        self, controller, failing_qa_result, mock_orchestrator
    ):
        """Fail verdict calls evaluate_fail."""
        mock_orchestrator.state = OrchestratorState.CLASSIFYING  # After retry

        controller._handle_qa_result(failing_qa_result)

        mock_orchestrator.complete_work.assert_called_once_with(failing_qa_result)
        mock_orchestrator.evaluate_fail.assert_called_once()
        mock_orchestrator.evaluate_pass.assert_not_called()

    def test_fail_verdict_does_not_clear_history(
        self, controller, failing_qa_result, mock_orchestrator
    ):
        """Fail verdict preserves QA history."""
        controller._qa_history.append({"task_id": "old"})
        mock_orchestrator.state = OrchestratorState.CLASSIFYING

        controller._handle_qa_result(failing_qa_result)

        assert len(controller.qa_history) == 1

    def test_fail_at_max_retries_escalates(
        self, controller, failing_qa_result, mock_orchestrator
    ):
        """Fail at max retries transitions to escalating state."""
        # Simulate orchestrator transitioning to escalating
        mock_orchestrator.state = OrchestratorState.ESCALATING
        mock_orchestrator.retry_count = 3

        controller._handle_qa_result(failing_qa_result)

        mock_orchestrator.evaluate_fail.assert_called_once()

    def test_error_verdict_treated_as_fail(self, controller, mock_orchestrator):
        """Error verdict is treated same as fail."""
        error_result = {
            "task_id": "task-123",
            "verdict": "error",
            "test_exit_code": 124,
            "test_stdout": "",
            "test_stderr": "Timeout",
            "failure_analysis": "Timeout",
            "fix_instructions": "Fix slow tests",
        }
        mock_orchestrator.state = OrchestratorState.CLASSIFYING

        controller._handle_qa_result(error_result)

        mock_orchestrator.evaluate_fail.assert_called_once()


# =============================================================================
# get_feedback_for_retry Tests
# =============================================================================


class TestGetFeedbackForRetry:
    """Tests for get_feedback_for_retry method."""

    def test_returns_none_when_history_empty(self, controller):
        """Returns None when QA history is empty."""
        result = controller.get_feedback_for_retry()
        assert result is None

    def test_returns_feedback_message(self, controller, failing_qa_result, mock_orchestrator):
        """Returns FeedbackMessage when history exists."""
        controller._qa_history.append(failing_qa_result)

        result = controller.get_feedback_for_retry()

        assert isinstance(result, FeedbackMessage)

    def test_feedback_contains_correct_fields(
        self, controller, failing_qa_result, mock_orchestrator
    ):
        """FeedbackMessage contains correct fields from result."""
        controller._qa_history.append(failing_qa_result)

        feedback = controller.get_feedback_for_retry()

        assert feedback.original_task == "Implement user authentication"
        assert feedback.qa_result.task_id == "task-123"
        assert feedback.qa_result.verdict == "fail"
        assert feedback.qa_result.test_exit_code == 1
        assert feedback.retry_count == 0
        assert feedback.max_retries == 3

    def test_feedback_includes_failure_analysis(
        self, controller, failing_qa_result, mock_orchestrator
    ):
        """FeedbackMessage includes failure analysis."""
        controller._qa_history.append(failing_qa_result)

        feedback = controller.get_feedback_for_retry()

        assert feedback.qa_result.failure_analysis == "Login function returns wrong value"
        assert feedback.qa_result.fix_instructions == "Check the return statement in login()"

    def test_to_prompt_includes_required_sections(
        self, controller, failing_qa_result, mock_orchestrator
    ):
        """FeedbackMessage.to_prompt() includes required sections."""
        controller._qa_history.append(failing_qa_result)

        feedback = controller.get_feedback_for_retry()
        prompt = feedback.to_prompt()

        assert "## Original Task" in prompt
        assert "## Test Failure" in prompt
        assert "## Analysis" in prompt
        assert "## Fix Instructions" in prompt
        assert "## Context" in prompt
        assert "retry 0 of 3" in prompt

    def test_uses_last_result_from_history(self, controller, mock_orchestrator):
        """Uses the last result from history."""
        controller._qa_history.append({
            "task_id": "old-task",
            "verdict": "fail",
            "test_exit_code": 1,
            "test_stdout": "",
            "test_stderr": "",
        })
        controller._qa_history.append({
            "task_id": "new-task",
            "verdict": "fail",
            "test_exit_code": 2,
            "test_stdout": "",
            "test_stderr": "",
        })

        feedback = controller.get_feedback_for_retry()

        assert feedback.qa_result.task_id == "new-task"
        assert feedback.qa_result.test_exit_code == 2

    def test_feedback_without_current_task(self, controller, failing_qa_result, mock_orchestrator):
        """Creates feedback even when current_task is None."""
        mock_orchestrator.current_task = None
        controller._qa_history.append(failing_qa_result)

        feedback = controller.get_feedback_for_retry()

        assert feedback is not None
        assert feedback.original_task == ""  # Empty when no task


# =============================================================================
# qa_history Property Tests
# =============================================================================


class TestQAHistoryProperty:
    """Tests for qa_history property behavior."""

    def test_returns_copy_not_reference(self, controller, failing_qa_result):
        """Returns copy of history, not reference."""
        controller._qa_history.append(failing_qa_result)

        history = controller.qa_history
        history.append({"task_id": "should-not-appear"})

        assert len(controller.qa_history) == 1
        assert len(controller._qa_history) == 1

    def test_clear_history_empties_list(self, controller, failing_qa_result):
        """clear_history() empties the list."""
        controller._qa_history.append(failing_qa_result)
        controller._qa_history.append(failing_qa_result)

        controller.clear_history()

        assert controller.qa_history == []

    def test_multiple_results_accumulate(self, controller):
        """Multiple results accumulate in history."""
        controller._qa_history.append({"task_id": "1"})
        controller._qa_history.append({"task_id": "2"})
        controller._qa_history.append({"task_id": "3"})

        assert len(controller.qa_history) == 3


# =============================================================================
# Integration Flow Tests
# =============================================================================


class TestIntegrationFlows:
    """Integration tests for complete feedback loop flows."""

    @pytest.mark.anyio
    async def test_full_pass_flow(
        self, controller, valid_qa_input, passing_qa_result, mock_qa_agent, mock_orchestrator
    ):
        """Full pass flow: validate -> complete_work -> evaluate_pass."""
        mock_qa_agent.validate.return_value = passing_qa_result

        result = await controller.run_qa_validation(valid_qa_input)

        assert result["verdict"] == "pass"
        mock_orchestrator.complete_work.assert_called_once_with(passing_qa_result)
        mock_orchestrator.evaluate_pass.assert_called_once()
        assert controller.qa_history == []  # Cleared on pass

    @pytest.mark.anyio
    async def test_full_fail_retry_flow(
        self, controller, valid_qa_input, failing_qa_result, mock_qa_agent, mock_orchestrator
    ):
        """Full fail+retry flow: validate -> complete_work -> evaluate_fail (retry)."""
        mock_qa_agent.validate.return_value = failing_qa_result
        mock_orchestrator.state = OrchestratorState.CLASSIFYING  # After retry

        result = await controller.run_qa_validation(valid_qa_input)

        assert result["verdict"] == "fail"
        mock_orchestrator.complete_work.assert_called_once_with(failing_qa_result)
        mock_orchestrator.evaluate_fail.assert_called_once()
        assert len(controller.qa_history) == 1

        # Can generate feedback for retry
        feedback = controller.get_feedback_for_retry()
        assert feedback is not None

    @pytest.mark.anyio
    async def test_full_fail_escalate_flow(
        self, controller, valid_qa_input, failing_qa_result, mock_qa_agent, mock_orchestrator
    ):
        """Full fail+escalate flow: validate -> complete_work -> evaluate_fail (escalate)."""
        mock_qa_agent.validate.return_value = failing_qa_result
        mock_orchestrator.state = OrchestratorState.ESCALATING
        mock_orchestrator.retry_count = 3

        result = await controller.run_qa_validation(valid_qa_input)

        assert result["verdict"] == "fail"
        mock_orchestrator.complete_work.assert_called_once()
        mock_orchestrator.evaluate_fail.assert_called_once()
        # History preserved for escalation context
        assert len(controller.qa_history) == 1

    @pytest.mark.anyio
    async def test_multiple_validation_cycles(
        self, controller, valid_qa_input, mock_qa_agent, mock_orchestrator
    ):
        """Multiple validation cycles accumulate history."""
        # First cycle - fail
        mock_qa_agent.validate.return_value = {
            "task_id": "task-1",
            "verdict": "fail",
            "test_exit_code": 1,
            "test_stdout": "",
            "test_stderr": "",
        }
        mock_orchestrator.state = OrchestratorState.CLASSIFYING

        await controller.run_qa_validation(valid_qa_input)
        assert len(controller.qa_history) == 1

        # Second cycle - fail
        mock_qa_agent.validate.return_value = {
            "task_id": "task-2",
            "verdict": "fail",
            "test_exit_code": 1,
            "test_stdout": "",
            "test_stderr": "",
        }

        await controller.run_qa_validation(valid_qa_input)
        assert len(controller.qa_history) == 2

        # Third cycle - pass (clears history)
        mock_qa_agent.validate.return_value = {
            "task_id": "task-3",
            "verdict": "pass",
            "test_exit_code": 0,
            "test_stdout": "",
            "test_stderr": "",
        }

        await controller.run_qa_validation(valid_qa_input)
        assert len(controller.qa_history) == 0  # Cleared on pass

    @pytest.mark.anyio
    async def test_timeout_error_flow(
        self, controller, valid_qa_input, mock_qa_agent, mock_orchestrator
    ):
        """Timeout error is treated as failure."""
        mock_qa_agent.validate.return_value = {
            "task_id": "task-123",
            "verdict": "error",
            "test_exit_code": 124,
            "test_stdout": "",
            "test_stderr": "Timed out after 300s",
            "failure_analysis": "Test execution timed out",
            "fix_instructions": "Investigate slow tests",
        }
        mock_orchestrator.state = OrchestratorState.CLASSIFYING

        result = await controller.run_qa_validation(valid_qa_input)

        assert result["verdict"] == "error"
        mock_orchestrator.evaluate_fail.assert_called_once()


# =============================================================================
# Edge Cases
# =============================================================================


class TestEdgeCases:
    """Tests for edge cases and error conditions."""

    @pytest.mark.anyio
    async def test_default_timeout_seconds(
        self, controller, mock_qa_agent, mock_orchestrator
    ):
        """Default timeout_seconds is used when not provided."""
        mock_qa_agent.validate.return_value = {
            "task_id": "task-123",
            "verdict": "pass",
            "test_exit_code": 0,
            "test_stdout": "",
            "test_stderr": "",
        }

        input_without_timeout = {
            "task_id": "task-123",
            "task_description": "Test",
            "coder_output": {
                "files_modified": ["file.py"],
                "test_command": "pytest",
                "description": "Test",
            },
            "working_directory": "/project",
            # timeout_seconds not provided
        }

        await controller.run_qa_validation(input_without_timeout)

        mock_qa_agent.validate.assert_called_once()
        call_kwargs = mock_qa_agent.validate.call_args
        assert call_kwargs.kwargs["timeout"] == 300  # Default

    def test_feedback_with_none_analysis_fields(self, controller, mock_orchestrator):
        """FeedbackMessage handles None analysis fields."""
        result_with_nulls = {
            "task_id": "task-123",
            "verdict": "fail",
            "test_exit_code": 1,
            "test_stdout": "",
            "test_stderr": "",
            "failure_analysis": None,
            "fix_instructions": None,
        }
        controller._qa_history.append(result_with_nulls)

        feedback = controller.get_feedback_for_retry()
        prompt = feedback.to_prompt()

        # Should not include Analysis/Fix sections when None
        assert "## Analysis" not in prompt
        assert "## Fix Instructions" not in prompt

    def test_feedback_with_empty_stdout_stderr(self, controller, mock_orchestrator):
        """FeedbackMessage handles empty stdout/stderr."""
        result_with_empty = {
            "task_id": "task-123",
            "verdict": "fail",
            "test_exit_code": 1,
            "test_stdout": "",
            "test_stderr": "",
        }
        controller._qa_history.append(result_with_empty)

        feedback = controller.get_feedback_for_retry()
        prompt = feedback.to_prompt()

        # Should show (empty) for empty output
        assert "(empty)" in prompt
