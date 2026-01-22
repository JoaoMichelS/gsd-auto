"""Task router with LLM-based classification for intelligent task routing.

Provides TaskRouter class that uses Claude to classify tasks into categories
(DESIGN, CODE, TEST, DOCS) with confidence scoring for routing decisions.

Based on COORD-05 requirement and 05-RESEARCH.md patterns:
- Uses ClaudeCLIWrapper for classification
- PromptTemplate for structured prompts
- Confidence gating for escalation decisions
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .claude_cli import ClaudeCLIWrapper
from .logging import get_logger
from .prompt_template import PromptTemplate

logger = get_logger(__name__)


class TaskCategory(str, Enum):
    """Categories for task classification.

    Values are lowercase strings for JSON serialization compatibility.
    """

    DESIGN = "design"  # Architecture, API design, data modeling, UI/UX
    CODE = "code"  # Implementation, bug fixes, refactoring
    TEST = "test"  # Writing tests, test fixes, coverage
    DOCS = "docs"  # Documentation updates
    UNKNOWN = "unknown"  # Fallback when confidence too low


@dataclass
class Classification:
    """Result of task classification.

    Attributes:
        category: The classified category.
        confidence: Confidence score from 0.0 to 1.0.
        reasoning: Brief explanation of classification.
    """

    category: TaskCategory
    confidence: float
    reasoning: str

    def to_dict(self) -> dict[str, Any]:
        """Convert classification to dictionary for JSON serialization."""
        return {
            "category": self.category.value,
            "confidence": self.confidence,
            "reasoning": self.reasoning,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Classification:
        """Create classification from dictionary.

        Args:
            data: Dictionary with category, confidence, and reasoning fields.

        Returns:
            Classification instance.

        Raises:
            ValueError: If required fields are missing or invalid.
        """
        # Parse category - handle both uppercase and lowercase
        category_str = data.get("category", "").upper()
        try:
            category = TaskCategory(category_str.lower())
        except ValueError:
            # Map common variations
            category_map = {
                "DESIGN": TaskCategory.DESIGN,
                "CODE": TaskCategory.CODE,
                "TEST": TaskCategory.TEST,
                "DOCS": TaskCategory.DOCS,
                "DOCUMENTATION": TaskCategory.DOCS,
                "TESTING": TaskCategory.TEST,
                "IMPLEMENTATION": TaskCategory.CODE,
            }
            category = category_map.get(category_str, TaskCategory.UNKNOWN)

        confidence = float(data.get("confidence", 0.0))
        reasoning = str(data.get("reasoning", ""))

        return cls(
            category=category,
            confidence=confidence,
            reasoning=reasoning,
        )

    @classmethod
    def from_json(cls, json_str: str) -> Classification:
        """Parse JSON string into Classification.

        Handles various formats including JSON embedded in text,
        markdown code blocks, and extra whitespace.

        Args:
            json_str: JSON string, possibly with surrounding text.

        Returns:
            Classification instance.

        Raises:
            ValueError: If JSON cannot be parsed or is invalid.
        """
        # Try to extract JSON from the string
        extracted = _extract_json(json_str)

        try:
            data = json.loads(extracted)
            return cls.from_dict(data)
        except json.JSONDecodeError as e:
            raise ValueError(f"Failed to parse classification JSON: {e}") from e


# Classification prompt with few-shot examples
CLASSIFICATION_PROMPT = """You are a task classifier. Classify the given task into exactly one category.

Categories:
- DESIGN: Architecture decisions, API design, data modeling, UI/UX decisions
- CODE: Implementation, bug fixes, refactoring, feature development
- TEST: Writing tests, test fixes, coverage improvements
- DOCS: Documentation updates, README changes, comments

Respond ONLY with valid JSON in this exact format:
{"category": "CATEGORY_NAME", "confidence": 0.XX, "reasoning": "brief explanation"}

Examples:
Task: "Implement user authentication with JWT"
{"category": "CODE", "confidence": 0.95, "reasoning": "Implementation task for auth feature"}

Task: "Design the database schema for user profiles"
{"category": "DESIGN", "confidence": 0.90, "reasoning": "Data modeling and architecture task"}

Task: "Add unit tests for the payment service"
{"category": "TEST", "confidence": 0.95, "reasoning": "Test creation task"}

Task: "Update API documentation for /users endpoint"
{"category": "DOCS", "confidence": 0.92, "reasoning": "Documentation update"}

Task: $task_description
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


class TaskRouter:
    """Routes tasks to appropriate agents based on LLM classification.

    Uses Claude to classify task descriptions and determine routing
    with confidence-based escalation for low-confidence classifications.

    Usage:
        cli = ClaudeCLIWrapper(model="claude-sonnet-4-20250514")
        router = TaskRouter(cli, confidence_threshold=0.8)
        classification = await router.classify("Implement user login")
        if router.should_escalate(classification):
            # Human review needed
        else:
            # Route to agent based on classification.category
    """

    def __init__(
        self,
        cli: ClaudeCLIWrapper,
        confidence_threshold: float = 0.8,
        model: str = "claude-sonnet-4-20250514",
    ) -> None:
        """Initialize TaskRouter.

        Args:
            cli: ClaudeCLIWrapper instance for executing classification prompts.
            confidence_threshold: Minimum confidence for auto-routing (default: 0.8).
            model: Claude model to use for classification (default: claude-sonnet-4-20250514).
        """
        self._cli = cli
        self._confidence_threshold = confidence_threshold
        self._model = model
        self._template = PromptTemplate(
            name="task_classification",
            template=CLASSIFICATION_PROMPT,
            required_vars=["task_description"],
            description="Classify task into DESIGN, CODE, TEST, or DOCS category",
        )

    @property
    def confidence_threshold(self) -> float:
        """Get the confidence threshold for escalation decisions."""
        return self._confidence_threshold

    async def classify(self, task_description: str) -> Classification:
        """Classify a task description into a category.

        Args:
            task_description: Description of the task to classify.

        Returns:
            Classification with category, confidence, and reasoning.

        Raises:
            TransientError: If a transient CLI error occurs (retry recommended).
            PermanentError: If a permanent CLI error occurs (do not retry).
            ValueError: If classification response cannot be parsed.
        """
        # Render prompt with task description
        prompt = self._template.render(task_description=task_description)

        # Execute classification with CLI
        # Use single turn for fast classification
        response = await self._cli.execute(prompt)

        # Parse classification from response
        classification = Classification.from_json(response.content)

        # Truncate task description for logging
        task_summary = (
            task_description[:50] + "..."
            if len(task_description) > 50
            else task_description
        )

        # Log result
        if classification.confidence < self._confidence_threshold:
            logger.warning(
                "Low confidence classification",
                task_summary=task_summary,
                category=classification.category.value,
                confidence=classification.confidence,
                reasoning=classification.reasoning,
            )
        else:
            logger.info(
                "Task classified",
                task_summary=task_summary,
                category=classification.category.value,
                confidence=classification.confidence,
            )

        return classification

    def should_escalate(self, classification: Classification) -> bool:
        """Determine if classification should be escalated for human review.

        Args:
            classification: The classification result to evaluate.

        Returns:
            True if confidence is below threshold and needs human review.
        """
        return classification.confidence < self._confidence_threshold

    def get_default_category(self) -> TaskCategory:
        """Get the default category for fallback routing.

        Returns CODE as the safest default since most ambiguous
        tasks are likely implementation-related.

        Returns:
            TaskCategory.CODE as the default category.
        """
        return TaskCategory.CODE
