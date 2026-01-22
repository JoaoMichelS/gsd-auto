"""Validation schemas for agent-to-agent handoffs.

Provides Pydantic models for validating data passed between agents,
ensuring clean handoffs and preventing downstream failures from invalid data.

Based on COORD-03 requirement and 06-RESEARCH.md patterns:
- Pydantic models define contracts between agents
- ValidationGate class wraps validation with gate names
- HandoffValidationError provides clear error context
"""

from __future__ import annotations

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, Field, field_validator

from .exceptions import HandoffValidationError
from .logging import get_logger

logger = get_logger(__name__)

T = TypeVar("T", bound=BaseModel)


class CoderOutput(BaseModel):
    """Validated output from Coder Agent.

    Represents the result of code generation that needs QA validation.
    All fields are required for proper test execution.

    Attributes:
        files_modified: List of files that were created or modified.
        test_command: Command to run tests for validation.
        description: Description of what was implemented.
    """

    files_modified: list[str] = Field(min_length=1)
    test_command: str
    description: str

    @field_validator("test_command")
    @classmethod
    def validate_test_command(cls, v: str) -> str:
        """Ensure test_command is not empty or whitespace-only."""
        if not v.strip():
            raise ValueError("test_command cannot be empty or whitespace-only")
        return v


class QAInput(BaseModel):
    """Validated input to QA Agent.

    Contains all information needed for QA validation of code changes.

    Attributes:
        task_id: Unique identifier for the task being validated.
        task_description: Description of the original task.
        coder_output: Output from the Coder Agent.
        working_directory: Directory to run tests in.
        timeout_seconds: Maximum time for test execution.
    """

    task_id: str
    task_description: str
    coder_output: CoderOutput
    working_directory: str
    timeout_seconds: int = Field(default=300, ge=30, le=1800)


class QAOutput(BaseModel):
    """Validated output from QA Agent.

    Represents the result of QA validation including test execution
    results and optional failure analysis.

    Attributes:
        task_id: Unique identifier for the task that was validated.
        verdict: Result of validation (pass, fail, or error).
        test_exit_code: Exit code from test execution.
        test_stdout: Standard output from test execution.
        test_stderr: Standard error from test execution.
        failure_analysis: Analysis of why tests failed (if verdict is fail).
        fix_instructions: Instructions for fixing the failure (if verdict is fail).
    """

    task_id: str
    verdict: Literal["pass", "fail", "error"]
    test_exit_code: int
    test_stdout: str
    test_stderr: str
    failure_analysis: str | None = None
    fix_instructions: str | None = None


class FeedbackMessage(BaseModel):
    """Structured feedback for Coder Agent retry.

    Contains all context needed for the Coder Agent to understand
    what went wrong and how to fix it.

    Attributes:
        original_task: The original task description.
        qa_result: The QA validation result.
        retry_count: Current retry attempt number.
        max_retries: Maximum number of retries allowed.
    """

    original_task: str
    qa_result: QAOutput
    retry_count: int = Field(ge=0)
    max_retries: int = Field(ge=1)

    def to_prompt(self) -> str:
        """Format as prompt for Coder Agent retry.

        Returns a structured prompt that includes:
        - Original task context
        - Test failure details
        - Failure analysis
        - Fix instructions
        - Retry context
        """
        sections = [
            "Previous implementation failed QA validation.",
            "",
            "## Original Task",
            self.original_task,
            "",
            "## Test Failure",
            f"Exit code: {self.qa_result.test_exit_code}",
            "",
            "### stdout",
            "```",
            self.qa_result.test_stdout or "(empty)",
            "```",
            "",
            "### stderr",
            "```",
            self.qa_result.test_stderr or "(empty)",
            "```",
        ]

        if self.qa_result.failure_analysis:
            sections.extend([
                "",
                "## Analysis",
                self.qa_result.failure_analysis,
            ])

        if self.qa_result.fix_instructions:
            sections.extend([
                "",
                "## Fix Instructions",
                self.qa_result.fix_instructions,
            ])

        sections.extend([
            "",
            "## Context",
            f"This is retry {self.retry_count} of {self.max_retries}.",
            "Focus on fixing the specific failure above.",
        ])

        return "\n".join(sections)


class ValidationGate(Generic[T]):
    """Validation gate for agent handoffs.

    Wraps Pydantic validation with gate naming for clear error context.
    Use at every agent boundary to catch format/content errors early.

    Usage:
        gate = ValidationGate(QAInput, "coder_to_qa")
        validated = gate.validate(raw_data)  # Raises HandoffValidationError on failure
    """

    def __init__(self, schema: type[T], name: str) -> None:
        """Initialize ValidationGate.

        Args:
            schema: Pydantic model class to validate against.
            name: Name of this validation gate for error messages.
        """
        self._schema = schema
        self._name = name

    @property
    def name(self) -> str:
        """Get the gate name."""
        return self._name

    @property
    def schema_name(self) -> str:
        """Get the schema class name."""
        return self._schema.__name__

    def validate(self, data: dict) -> T:
        """Validate data against schema.

        Args:
            data: Dictionary of data to validate.

        Returns:
            Validated model instance.

        Raises:
            HandoffValidationError: If validation fails.
        """
        from pydantic import ValidationError

        try:
            return self._schema.model_validate(data)
        except ValidationError as e:
            # Convert Pydantic errors to serializable format
            errors = [
                {
                    "loc": list(err["loc"]) if isinstance(err["loc"], tuple) else err["loc"],
                    "msg": err["msg"],
                    "type": err["type"],
                }
                for err in e.errors()
            ]

            logger.error(
                "Validation gate failed",
                gate=self._name,
                schema=self._schema.__name__,
                error_count=len(errors),
                first_error=errors[0] if errors else None,
            )

            raise HandoffValidationError(
                f"Validation failed at gate '{self._name}'",
                gate=self._name,
                schema=self._schema.__name__,
                errors=errors,
            ) from e
