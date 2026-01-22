"""Tests for validation module.

Tests for Pydantic validation schemas and ValidationGate.
"""

import pytest
from pydantic import ValidationError

from auto_gsd.exceptions import HandoffValidationError
from auto_gsd.validation import (
    CoderOutput,
    FeedbackMessage,
    QAInput,
    QAOutput,
    ValidationGate,
)


class TestCoderOutput:
    """Tests for CoderOutput schema."""

    def test_valid_data_passes(self) -> None:
        """Valid CoderOutput instantiates correctly."""
        output = CoderOutput(
            files_modified=["src/main.py", "tests/test_main.py"],
            test_command="pytest tests/",
            description="Implemented the feature",
        )
        assert output.files_modified == ["src/main.py", "tests/test_main.py"]
        assert output.test_command == "pytest tests/"
        assert output.description == "Implemented the feature"

    def test_single_file_passes(self) -> None:
        """Single file in files_modified is valid."""
        output = CoderOutput(
            files_modified=["single.py"],
            test_command="pytest",
            description="Fix",
        )
        assert len(output.files_modified) == 1

    def test_empty_files_modified_raises_error(self) -> None:
        """Empty files_modified list raises ValidationError."""
        with pytest.raises(ValidationError) as exc_info:
            CoderOutput(
                files_modified=[],
                test_command="pytest",
                description="Should fail",
            )
        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("files_modified",)
        assert "at least 1" in errors[0]["msg"].lower()

    def test_empty_test_command_raises_error(self) -> None:
        """Empty test_command raises ValidationError."""
        with pytest.raises(ValidationError) as exc_info:
            CoderOutput(
                files_modified=["file.py"],
                test_command="",
                description="Should fail",
            )
        errors = exc_info.value.errors()
        assert any("empty" in str(e["msg"]).lower() for e in errors)

    def test_whitespace_only_test_command_raises_error(self) -> None:
        """Whitespace-only test_command raises ValidationError."""
        with pytest.raises(ValidationError) as exc_info:
            CoderOutput(
                files_modified=["file.py"],
                test_command="   \t\n  ",
                description="Should fail",
            )
        errors = exc_info.value.errors()
        assert any("empty" in str(e["msg"]).lower() or "whitespace" in str(e["msg"]).lower() for e in errors)

    def test_missing_required_fields_raises_error(self) -> None:
        """Missing required fields raise ValidationError."""
        with pytest.raises(ValidationError) as exc_info:
            CoderOutput()  # type: ignore[call-arg]
        errors = exc_info.value.errors()
        # Should have errors for files_modified, test_command, description
        assert len(errors) == 3
        error_locs = {e["loc"][0] for e in errors}
        assert error_locs == {"files_modified", "test_command", "description"}

    def test_test_command_with_spaces_preserved(self) -> None:
        """Test command with leading/trailing spaces is preserved."""
        output = CoderOutput(
            files_modified=["file.py"],
            test_command="  pytest -v  ",
            description="Test",
        )
        # The validator only checks for empty after strip, but preserves original
        assert output.test_command == "  pytest -v  "


class TestQAInput:
    """Tests for QAInput schema."""

    def test_valid_data_passes(self) -> None:
        """Valid QAInput instantiates correctly."""
        qa_input = QAInput(
            task_id="task-123",
            task_description="Implement user login",
            coder_output=CoderOutput(
                files_modified=["auth.py"],
                test_command="pytest tests/test_auth.py",
                description="Added login endpoint",
            ),
            working_directory="/project",
            timeout_seconds=300,
        )
        assert qa_input.task_id == "task-123"
        assert qa_input.working_directory == "/project"
        assert qa_input.timeout_seconds == 300

    def test_default_timeout(self) -> None:
        """Default timeout is 300 seconds."""
        qa_input = QAInput(
            task_id="task-1",
            task_description="Test",
            coder_output=CoderOutput(
                files_modified=["f.py"],
                test_command="pytest",
                description="d",
            ),
            working_directory="/tmp",
        )
        assert qa_input.timeout_seconds == 300

    def test_timeout_too_low_raises_error(self) -> None:
        """Timeout below 30 seconds raises ValidationError."""
        with pytest.raises(ValidationError) as exc_info:
            QAInput(
                task_id="task-1",
                task_description="Test",
                coder_output=CoderOutput(
                    files_modified=["f.py"],
                    test_command="pytest",
                    description="d",
                ),
                working_directory="/tmp",
                timeout_seconds=10,  # Too low
            )
        errors = exc_info.value.errors()
        assert any("timeout_seconds" in str(e["loc"]) for e in errors)

    def test_timeout_too_high_raises_error(self) -> None:
        """Timeout above 1800 seconds raises ValidationError."""
        with pytest.raises(ValidationError) as exc_info:
            QAInput(
                task_id="task-1",
                task_description="Test",
                coder_output=CoderOutput(
                    files_modified=["f.py"],
                    test_command="pytest",
                    description="d",
                ),
                working_directory="/tmp",
                timeout_seconds=3600,  # Too high
            )
        errors = exc_info.value.errors()
        assert any("timeout_seconds" in str(e["loc"]) for e in errors)

    def test_nested_coder_output_validation(self) -> None:
        """Invalid nested CoderOutput data raises ValidationError."""
        # Pass coder_output as dict to trigger nested validation in QAInput
        with pytest.raises(ValidationError) as exc_info:
            QAInput.model_validate({
                "task_id": "task-1",
                "task_description": "Test",
                "coder_output": {
                    "files_modified": [],  # Invalid - empty list
                    "test_command": "pytest",
                    "description": "d",
                },
                "working_directory": "/tmp",
            })
        errors = exc_info.value.errors()
        # Error should be nested in coder_output
        assert any("coder_output" in str(e["loc"]) for e in errors)

    def test_valid_timeout_boundaries(self) -> None:
        """Timeout at exact boundaries is valid."""
        # Minimum boundary
        qa_input_min = QAInput(
            task_id="task-1",
            task_description="Test",
            coder_output=CoderOutput(
                files_modified=["f.py"],
                test_command="pytest",
                description="d",
            ),
            working_directory="/tmp",
            timeout_seconds=30,
        )
        assert qa_input_min.timeout_seconds == 30

        # Maximum boundary
        qa_input_max = QAInput(
            task_id="task-1",
            task_description="Test",
            coder_output=CoderOutput(
                files_modified=["f.py"],
                test_command="pytest",
                description="d",
            ),
            working_directory="/tmp",
            timeout_seconds=1800,
        )
        assert qa_input_max.timeout_seconds == 1800


class TestQAOutput:
    """Tests for QAOutput schema."""

    def test_valid_pass_verdict(self) -> None:
        """Valid QAOutput with pass verdict."""
        output = QAOutput(
            task_id="task-123",
            verdict="pass",
            test_exit_code=0,
            test_stdout="All tests passed",
            test_stderr="",
        )
        assert output.verdict == "pass"
        assert output.test_exit_code == 0
        assert output.failure_analysis is None
        assert output.fix_instructions is None

    def test_valid_fail_verdict_with_analysis(self) -> None:
        """Valid QAOutput with fail verdict and analysis."""
        output = QAOutput(
            task_id="task-456",
            verdict="fail",
            test_exit_code=1,
            test_stdout="FAILED test_login",
            test_stderr="AssertionError: expected True",
            failure_analysis="Login function returns None instead of user object",
            fix_instructions="Return user object from authenticate() function",
        )
        assert output.verdict == "fail"
        assert output.test_exit_code == 1
        assert output.failure_analysis is not None
        assert output.fix_instructions is not None

    def test_valid_error_verdict(self) -> None:
        """Valid QAOutput with error verdict."""
        output = QAOutput(
            task_id="task-789",
            verdict="error",
            test_exit_code=2,
            test_stdout="",
            test_stderr="ModuleNotFoundError: No module named 'missing'",
            failure_analysis="Missing dependency",
        )
        assert output.verdict == "error"
        assert output.test_exit_code == 2

    def test_invalid_verdict_raises_error(self) -> None:
        """Invalid verdict value raises ValidationError."""
        with pytest.raises(ValidationError) as exc_info:
            QAOutput(
                task_id="task-1",
                verdict="invalid_verdict",  # type: ignore[arg-type]
                test_exit_code=1,
                test_stdout="",
                test_stderr="",
            )
        errors = exc_info.value.errors()
        assert any("verdict" in str(e["loc"]) for e in errors)

    def test_empty_stdout_stderr_valid(self) -> None:
        """Empty stdout and stderr are valid."""
        output = QAOutput(
            task_id="task-1",
            verdict="pass",
            test_exit_code=0,
            test_stdout="",
            test_stderr="",
        )
        assert output.test_stdout == ""
        assert output.test_stderr == ""

    def test_optional_fields_default_to_none(self) -> None:
        """Optional fields default to None."""
        output = QAOutput(
            task_id="task-1",
            verdict="pass",
            test_exit_code=0,
            test_stdout="ok",
            test_stderr="",
        )
        assert output.failure_analysis is None
        assert output.fix_instructions is None


class TestFeedbackMessage:
    """Tests for FeedbackMessage schema."""

    @pytest.fixture
    def sample_qa_result(self) -> QAOutput:
        """Create sample QA result for testing."""
        return QAOutput(
            task_id="task-1",
            verdict="fail",
            test_exit_code=1,
            test_stdout="FAILED test_feature",
            test_stderr="AssertionError",
            failure_analysis="Test assertion failed",
            fix_instructions="Fix the assertion",
        )

    def test_valid_construction(self, sample_qa_result: QAOutput) -> None:
        """Valid FeedbackMessage instantiates correctly."""
        feedback = FeedbackMessage(
            original_task="Implement feature X",
            qa_result=sample_qa_result,
            retry_count=1,
            max_retries=3,
        )
        assert feedback.original_task == "Implement feature X"
        assert feedback.retry_count == 1
        assert feedback.max_retries == 3

    def test_to_prompt_includes_original_task(self, sample_qa_result: QAOutput) -> None:
        """to_prompt() includes original task section."""
        feedback = FeedbackMessage(
            original_task="Implement feature X",
            qa_result=sample_qa_result,
            retry_count=1,
            max_retries=3,
        )
        prompt = feedback.to_prompt()
        assert "## Original Task" in prompt
        assert "Implement feature X" in prompt

    def test_to_prompt_includes_test_output(self, sample_qa_result: QAOutput) -> None:
        """to_prompt() includes test stdout and stderr."""
        feedback = FeedbackMessage(
            original_task="Task",
            qa_result=sample_qa_result,
            retry_count=1,
            max_retries=3,
        )
        prompt = feedback.to_prompt()
        assert "### stdout" in prompt
        assert "FAILED test_feature" in prompt
        assert "### stderr" in prompt
        assert "AssertionError" in prompt

    def test_to_prompt_includes_retry_count(self, sample_qa_result: QAOutput) -> None:
        """to_prompt() includes retry count information."""
        feedback = FeedbackMessage(
            original_task="Task",
            qa_result=sample_qa_result,
            retry_count=2,
            max_retries=5,
        )
        prompt = feedback.to_prompt()
        assert "retry 2 of 5" in prompt

    def test_to_prompt_includes_analysis_when_present(self, sample_qa_result: QAOutput) -> None:
        """to_prompt() includes analysis section when present."""
        feedback = FeedbackMessage(
            original_task="Task",
            qa_result=sample_qa_result,
            retry_count=1,
            max_retries=3,
        )
        prompt = feedback.to_prompt()
        assert "## Analysis" in prompt
        assert "Test assertion failed" in prompt

    def test_to_prompt_includes_fix_instructions_when_present(self, sample_qa_result: QAOutput) -> None:
        """to_prompt() includes fix instructions when present."""
        feedback = FeedbackMessage(
            original_task="Task",
            qa_result=sample_qa_result,
            retry_count=1,
            max_retries=3,
        )
        prompt = feedback.to_prompt()
        assert "## Fix Instructions" in prompt
        assert "Fix the assertion" in prompt

    def test_to_prompt_omits_analysis_when_none(self) -> None:
        """to_prompt() omits analysis section when None."""
        qa_result = QAOutput(
            task_id="task-1",
            verdict="fail",
            test_exit_code=1,
            test_stdout="FAILED",
            test_stderr="Error",
            failure_analysis=None,
            fix_instructions=None,
        )
        feedback = FeedbackMessage(
            original_task="Task",
            qa_result=qa_result,
            retry_count=1,
            max_retries=3,
        )
        prompt = feedback.to_prompt()
        assert "## Analysis" not in prompt
        assert "## Fix Instructions" not in prompt

    def test_retry_count_zero_valid(self) -> None:
        """retry_count=0 is valid (first attempt)."""
        qa_result = QAOutput(
            task_id="task-1",
            verdict="fail",
            test_exit_code=1,
            test_stdout="",
            test_stderr="",
        )
        feedback = FeedbackMessage(
            original_task="Task",
            qa_result=qa_result,
            retry_count=0,
            max_retries=3,
        )
        assert feedback.retry_count == 0

    def test_retry_count_negative_raises_error(self) -> None:
        """Negative retry_count raises ValidationError."""
        qa_result = QAOutput(
            task_id="task-1",
            verdict="fail",
            test_exit_code=1,
            test_stdout="",
            test_stderr="",
        )
        with pytest.raises(ValidationError) as exc_info:
            FeedbackMessage(
                original_task="Task",
                qa_result=qa_result,
                retry_count=-1,
                max_retries=3,
            )
        errors = exc_info.value.errors()
        assert any("retry_count" in str(e["loc"]) for e in errors)

    def test_max_retries_zero_raises_error(self) -> None:
        """max_retries=0 raises ValidationError."""
        qa_result = QAOutput(
            task_id="task-1",
            verdict="fail",
            test_exit_code=1,
            test_stdout="",
            test_stderr="",
        )
        with pytest.raises(ValidationError) as exc_info:
            FeedbackMessage(
                original_task="Task",
                qa_result=qa_result,
                retry_count=1,
                max_retries=0,
            )
        errors = exc_info.value.errors()
        assert any("max_retries" in str(e["loc"]) for e in errors)


class TestValidationGate:
    """Tests for ValidationGate class."""

    def test_valid_data_passes_through(self) -> None:
        """Valid data passes through the gate."""
        gate = ValidationGate(CoderOutput, "test_gate")
        result = gate.validate({
            "files_modified": ["file.py"],
            "test_command": "pytest",
            "description": "Test",
        })
        assert isinstance(result, CoderOutput)
        assert result.files_modified == ["file.py"]

    def test_invalid_data_raises_handoff_error(self) -> None:
        """Invalid data raises HandoffValidationError."""
        gate = ValidationGate(CoderOutput, "test_gate")
        with pytest.raises(HandoffValidationError) as exc_info:
            gate.validate({
                "files_modified": [],  # Invalid
                "test_command": "pytest",
                "description": "Test",
            })
        error = exc_info.value
        assert error.gate == "test_gate"
        assert error.schema == "CoderOutput"
        assert len(error.errors) > 0

    def test_error_contains_gate_name(self) -> None:
        """HandoffValidationError contains gate name."""
        gate = ValidationGate(CoderOutput, "coder_to_qa")
        with pytest.raises(HandoffValidationError) as exc_info:
            gate.validate({})
        assert exc_info.value.gate == "coder_to_qa"

    def test_error_contains_schema_name(self) -> None:
        """HandoffValidationError contains schema name."""
        gate = ValidationGate(QAInput, "my_gate")
        with pytest.raises(HandoffValidationError) as exc_info:
            gate.validate({})
        assert exc_info.value.schema == "QAInput"

    def test_error_contains_validation_details(self) -> None:
        """HandoffValidationError contains validation error details."""
        gate = ValidationGate(CoderOutput, "test_gate")
        with pytest.raises(HandoffValidationError) as exc_info:
            gate.validate({
                "files_modified": [],
                "test_command": "",
                "description": "",  # Will fail empty test_command
            })
        error = exc_info.value
        assert len(error.errors) >= 1
        # Each error should have loc, msg, type
        for err in error.errors:
            assert "loc" in err
            assert "msg" in err
            assert "type" in err

    def test_gate_name_property(self) -> None:
        """Gate name property returns gate name."""
        gate = ValidationGate(CoderOutput, "my_gate")
        assert gate.name == "my_gate"

    def test_schema_name_property(self) -> None:
        """Schema name property returns schema class name."""
        gate = ValidationGate(QAOutput, "qa_gate")
        assert gate.schema_name == "QAOutput"

    def test_nested_validation_failure(self) -> None:
        """Nested validation failure is reported correctly."""
        gate = ValidationGate(QAInput, "test_gate")
        with pytest.raises(HandoffValidationError) as exc_info:
            gate.validate({
                "task_id": "task-1",
                "task_description": "Test",
                "coder_output": {
                    "files_modified": [],  # Invalid nested field
                    "test_command": "pytest",
                    "description": "d",
                },
                "working_directory": "/tmp",
            })
        error = exc_info.value
        # Should have error with nested location
        assert any("coder_output" in str(e["loc"]) for e in error.errors)


class TestHandoffValidationError:
    """Tests for HandoffValidationError exception."""

    def test_error_message_formatting(self) -> None:
        """Error message includes gate and schema names."""
        error = HandoffValidationError(
            "Test error",
            gate="test_gate",
            schema="TestSchema",
            errors=[{"loc": ("field",), "msg": "required", "type": "missing"}],
        )
        str_repr = str(error)
        assert "test_gate" in str_repr
        assert "TestSchema" in str_repr

    def test_error_attributes_accessible(self) -> None:
        """Error attributes are accessible."""
        errors = [
            {"loc": ("field1",), "msg": "error 1", "type": "type_error"},
            {"loc": ("field2",), "msg": "error 2", "type": "value_error"},
        ]
        error = HandoffValidationError(
            "Test error",
            gate="my_gate",
            schema="MySchema",
            errors=errors,
        )
        assert error.gate == "my_gate"
        assert error.schema == "MySchema"
        assert error.errors == errors
        assert error.message == "Test error"

    def test_error_str_limits_errors(self) -> None:
        """Error string limits displayed errors to 3."""
        many_errors = [
            {"loc": (f"field{i}",), "msg": f"error {i}", "type": "error"}
            for i in range(10)
        ]
        error = HandoffValidationError(
            "Test error",
            gate="gate",
            schema="Schema",
            errors=many_errors,
        )
        str_repr = str(error)
        assert "+7 more" in str_repr

    def test_error_repr_includes_all_info(self) -> None:
        """repr includes all error information."""
        error = HandoffValidationError(
            "Test message",
            gate="my_gate",
            schema="MySchema",
            errors=[{"loc": ("x",), "msg": "m", "type": "t"}],
            details={"extra": "info"},
        )
        repr_str = repr(error)
        assert "HandoffValidationError" in repr_str
        assert "my_gate" in repr_str
        assert "MySchema" in repr_str
        assert "Test message" in repr_str

    def test_inherits_from_auto_gsd_error(self) -> None:
        """HandoffValidationError inherits from AutoGSDError."""
        from auto_gsd.exceptions import AutoGSDError
        error = HandoffValidationError(
            "Test",
            gate="g",
            schema="s",
            errors=[],
        )
        assert isinstance(error, AutoGSDError)
