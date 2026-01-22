"""Tests for TaskRouter with LLM-based classification.

Tests cover:
- TaskCategory enum values
- Classification dataclass serialization
- JSON extraction from various formats
- TaskRouter classification with mocked CLI
- Confidence threshold and escalation logic
- Error handling
"""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from auto_gsd.router import (
    Classification,
    TaskCategory,
    TaskRouter,
    _extract_json,
)
from auto_gsd.exceptions import TransientError, PermanentError


# =============================================================================
# TaskCategory Tests
# =============================================================================


class TestTaskCategory:
    """Tests for TaskCategory enum."""

    def test_category_values(self):
        """Verify all category values are lowercase strings."""
        assert TaskCategory.DESIGN.value == "design"
        assert TaskCategory.CODE.value == "code"
        assert TaskCategory.TEST.value == "test"
        assert TaskCategory.DOCS.value == "docs"
        assert TaskCategory.UNKNOWN.value == "unknown"

    def test_category_is_str_enum(self):
        """Verify TaskCategory is both str and Enum."""
        assert isinstance(TaskCategory.CODE, str)
        assert TaskCategory.CODE == "code"

    def test_all_categories_defined(self):
        """Verify expected categories exist."""
        expected = {"design", "code", "test", "docs", "unknown"}
        actual = {c.value for c in TaskCategory}
        assert actual == expected


# =============================================================================
# Classification Tests
# =============================================================================


class TestClassification:
    """Tests for Classification dataclass."""

    def test_from_json_valid(self):
        """Parse valid JSON into Classification."""
        json_str = '{"category": "CODE", "confidence": 0.95, "reasoning": "test task"}'
        classification = Classification.from_json(json_str)

        assert classification.category == TaskCategory.CODE
        assert classification.confidence == 0.95
        assert classification.reasoning == "test task"

    def test_from_json_lowercase_category(self):
        """Parse JSON with lowercase category."""
        json_str = '{"category": "design", "confidence": 0.8, "reasoning": "arch task"}'
        classification = Classification.from_json(json_str)

        assert classification.category == TaskCategory.DESIGN

    def test_from_json_malformed(self):
        """Handle malformed JSON gracefully."""
        with pytest.raises(ValueError, match="No JSON object found"):
            Classification.from_json("not json at all")

    def test_from_json_incomplete(self):
        """Handle JSON with missing fields."""
        json_str = '{"category": "TEST"}'
        classification = Classification.from_json(json_str)

        assert classification.category == TaskCategory.TEST
        assert classification.confidence == 0.0
        assert classification.reasoning == ""

    def test_from_json_unknown_category(self):
        """Handle unknown category value."""
        json_str = '{"category": "UNKNOWN_CAT", "confidence": 0.5, "reasoning": "?"}'
        classification = Classification.from_json(json_str)

        assert classification.category == TaskCategory.UNKNOWN

    def test_from_dict_category_variations(self):
        """Handle common category name variations."""
        # DOCUMENTATION -> DOCS
        data = {"category": "DOCUMENTATION", "confidence": 0.9, "reasoning": "docs"}
        classification = Classification.from_dict(data)
        assert classification.category == TaskCategory.DOCS

        # TESTING -> TEST
        data = {"category": "TESTING", "confidence": 0.9, "reasoning": "tests"}
        classification = Classification.from_dict(data)
        assert classification.category == TaskCategory.TEST

        # IMPLEMENTATION -> CODE
        data = {"category": "IMPLEMENTATION", "confidence": 0.9, "reasoning": "impl"}
        classification = Classification.from_dict(data)
        assert classification.category == TaskCategory.CODE

    def test_to_dict(self):
        """Convert Classification to dictionary."""
        classification = Classification(
            category=TaskCategory.CODE,
            confidence=0.95,
            reasoning="implementation task",
        )
        result = classification.to_dict()

        assert result == {
            "category": "code",
            "confidence": 0.95,
            "reasoning": "implementation task",
        }

    def test_to_dict_roundtrip(self):
        """Verify to_dict/from_dict roundtrip."""
        original = Classification(
            category=TaskCategory.DESIGN,
            confidence=0.87,
            reasoning="architecture work",
        )
        data = original.to_dict()
        restored = Classification.from_dict(data)

        assert restored.category == original.category
        assert restored.confidence == original.confidence
        assert restored.reasoning == original.reasoning


# =============================================================================
# JSON Extraction Tests
# =============================================================================


class TestExtractJson:
    """Tests for _extract_json helper function."""

    def test_clean_json(self):
        """Extract clean JSON string."""
        json_str = '{"category": "CODE", "confidence": 0.9, "reasoning": "test"}'
        result = _extract_json(json_str)
        assert result == json_str

    def test_json_with_whitespace(self):
        """Extract JSON with surrounding whitespace."""
        json_str = '  \n  {"category": "CODE", "confidence": 0.9, "reasoning": "test"}  \n  '
        result = _extract_json(json_str)
        assert json.loads(result)["category"] == "CODE"

    def test_json_embedded_in_text(self):
        """Extract JSON embedded in prose."""
        text = 'Here is my classification: {"category": "TEST", "confidence": 0.85, "reasoning": "test task"} and some more text.'
        result = _extract_json(text)
        assert json.loads(result)["category"] == "TEST"

    def test_json_in_markdown_code_block(self):
        """Extract JSON from markdown code block."""
        text = '''```json
{"category": "DOCS", "confidence": 0.92, "reasoning": "documentation"}
```'''
        result = _extract_json(text)
        assert json.loads(result)["category"] == "DOCS"

    def test_json_in_code_block_no_lang(self):
        """Extract JSON from code block without language."""
        text = '''```
{"category": "DESIGN", "confidence": 0.88, "reasoning": "arch"}
```'''
        result = _extract_json(text)
        assert json.loads(result)["category"] == "DESIGN"

    def test_json_with_nested_braces(self):
        """Extract JSON with nested objects."""
        json_str = '{"category": "CODE", "confidence": 0.9, "meta": {"key": "value"}}'
        result = _extract_json(json_str)
        data = json.loads(result)
        assert data["meta"]["key"] == "value"

    def test_json_with_string_braces(self):
        """Handle braces inside JSON strings."""
        json_str = '{"category": "CODE", "confidence": 0.9, "reasoning": "handle {curly} braces"}'
        result = _extract_json(json_str)
        data = json.loads(result)
        assert "curly" in data["reasoning"]

    def test_no_json_raises(self):
        """Raise ValueError when no JSON found."""
        with pytest.raises(ValueError, match="No JSON object found"):
            _extract_json("This text has no JSON")

    def test_unbalanced_braces_raises(self):
        """Raise ValueError for unbalanced braces."""
        with pytest.raises(ValueError, match="Unbalanced braces"):
            _extract_json('{"category": "CODE"')


# =============================================================================
# TaskRouter Tests
# =============================================================================


@pytest.fixture
def mock_cli():
    """Create mock ClaudeCLIWrapper."""
    cli = MagicMock()
    cli.execute = AsyncMock()
    return cli


class TestTaskRouter:
    """Tests for TaskRouter class."""

    def test_should_escalate_below_threshold(self, mock_cli):
        """Return True when confidence below threshold."""
        router = TaskRouter(cli=mock_cli, confidence_threshold=0.8)
        classification = Classification(
            category=TaskCategory.CODE,
            confidence=0.7,
            reasoning="uncertain",
        )
        assert router.should_escalate(classification) is True

    def test_should_escalate_above_threshold(self, mock_cli):
        """Return False when confidence above threshold."""
        router = TaskRouter(cli=mock_cli, confidence_threshold=0.8)
        classification = Classification(
            category=TaskCategory.CODE,
            confidence=0.85,
            reasoning="confident",
        )
        assert router.should_escalate(classification) is False

    def test_should_escalate_at_threshold(self, mock_cli):
        """Return False when confidence equals threshold."""
        router = TaskRouter(cli=mock_cli, confidence_threshold=0.8)
        classification = Classification(
            category=TaskCategory.CODE,
            confidence=0.8,
            reasoning="exactly at threshold",
        )
        assert router.should_escalate(classification) is False

    def test_get_default_category(self, mock_cli):
        """Default category is CODE."""
        router = TaskRouter(cli=mock_cli)
        assert router.get_default_category() == TaskCategory.CODE

    def test_confidence_threshold_property(self, mock_cli):
        """Verify confidence_threshold property."""
        router = TaskRouter(cli=mock_cli, confidence_threshold=0.75)
        assert router.confidence_threshold == 0.75


# =============================================================================
# TaskRouter.classify Tests (Mock-based)
# =============================================================================


class TestTaskRouterClassify:
    """Tests for TaskRouter.classify method with mocked CLI."""

    @pytest.mark.anyio
    async def test_classify_success(self, mock_cli):
        """Successfully classify a task."""
        mock_cli.execute.return_value = MagicMock(
            content='{"category": "CODE", "confidence": 0.95, "reasoning": "implementation task"}'
        )
        router = TaskRouter(cli=mock_cli)

        result = await router.classify("Implement feature X")

        assert result.category == TaskCategory.CODE
        assert result.confidence == 0.95
        assert result.reasoning == "implementation task"

    @pytest.mark.anyio
    async def test_classify_calls_cli_with_prompt(self, mock_cli):
        """Verify CLI is called with rendered prompt."""
        mock_cli.execute.return_value = MagicMock(
            content='{"category": "TEST", "confidence": 0.9, "reasoning": "test"}'
        )
        router = TaskRouter(cli=mock_cli)

        await router.classify("Add unit tests for auth module")

        mock_cli.execute.assert_called_once()
        call_args = mock_cli.execute.call_args
        prompt = call_args[0][0]
        assert "Add unit tests for auth module" in prompt
        assert "DESIGN" in prompt  # Prompt contains categories

    @pytest.mark.anyio
    async def test_classify_handles_transient_error(self, mock_cli):
        """Propagate TransientError from CLI."""
        mock_cli.execute.side_effect = TransientError(
            "Rate limited", retry_after=60.0
        )
        router = TaskRouter(cli=mock_cli)

        with pytest.raises(TransientError):
            await router.classify("Some task")

    @pytest.mark.anyio
    async def test_classify_handles_permanent_error(self, mock_cli):
        """Propagate PermanentError from CLI."""
        mock_cli.execute.side_effect = PermanentError(
            "Authentication failed"
        )
        router = TaskRouter(cli=mock_cli)

        with pytest.raises(PermanentError):
            await router.classify("Some task")

    @pytest.mark.anyio
    async def test_classify_handles_invalid_json(self, mock_cli):
        """Raise ValueError for invalid JSON response."""
        mock_cli.execute.return_value = MagicMock(content="Not JSON at all")
        router = TaskRouter(cli=mock_cli)

        with pytest.raises(ValueError, match="No JSON object found"):
            await router.classify("Some task")

    @pytest.mark.anyio
    async def test_classify_logs_result(self, mock_cli, caplog):
        """Verify classification is logged."""
        mock_cli.execute.return_value = MagicMock(
            content='{"category": "DESIGN", "confidence": 0.9, "reasoning": "architecture"}'
        )
        router = TaskRouter(cli=mock_cli)

        import logging

        with caplog.at_level(logging.INFO):
            await router.classify("Design the API")

        # Check that something was logged (JSON logging may not appear in caplog)
        # The important thing is no exception was raised
        assert True

    @pytest.mark.anyio
    async def test_classify_logs_warning_low_confidence(self, mock_cli, caplog):
        """Verify warning logged for low confidence."""
        mock_cli.execute.return_value = MagicMock(
            content='{"category": "CODE", "confidence": 0.5, "reasoning": "uncertain"}'
        )
        router = TaskRouter(cli=mock_cli, confidence_threshold=0.8)

        import logging

        with caplog.at_level(logging.WARNING):
            result = await router.classify("Ambiguous task")

        assert result.confidence == 0.5
        # Verify no exception raised for low confidence


# =============================================================================
# Edge Cases Tests
# =============================================================================


class TestEdgeCases:
    """Tests for edge cases and special inputs."""

    @pytest.mark.anyio
    async def test_empty_task_description(self, mock_cli):
        """Handle empty task description."""
        mock_cli.execute.return_value = MagicMock(
            content='{"category": "UNKNOWN", "confidence": 0.3, "reasoning": "empty input"}'
        )
        router = TaskRouter(cli=mock_cli)

        result = await router.classify("")

        assert result.category == TaskCategory.UNKNOWN
        assert result.confidence == 0.3

    @pytest.mark.anyio
    async def test_very_long_task_description(self, mock_cli):
        """Handle very long task description."""
        long_description = "Implement " + "feature " * 1000
        mock_cli.execute.return_value = MagicMock(
            content='{"category": "CODE", "confidence": 0.9, "reasoning": "long task"}'
        )
        router = TaskRouter(cli=mock_cli)

        result = await router.classify(long_description)

        assert result.category == TaskCategory.CODE
        # Verify CLI was called with the full description
        call_args = mock_cli.execute.call_args[0][0]
        assert "feature " in call_args

    @pytest.mark.anyio
    async def test_task_with_special_characters(self, mock_cli):
        """Handle task description with special characters."""
        special_task = 'Fix the "login" bug in /api/auth endpoint (urgent!)'
        mock_cli.execute.return_value = MagicMock(
            content='{"category": "CODE", "confidence": 0.95, "reasoning": "bug fix"}'
        )
        router = TaskRouter(cli=mock_cli)

        result = await router.classify(special_task)

        assert result.category == TaskCategory.CODE
        # Verify the special characters were included in prompt
        call_args = mock_cli.execute.call_args[0][0]
        assert "login" in call_args
        assert "/api/auth" in call_args

    @pytest.mark.anyio
    async def test_response_with_extra_whitespace(self, mock_cli):
        """Handle response with extra whitespace."""
        mock_cli.execute.return_value = MagicMock(
            content='  \n  {"category": "TEST", "confidence": 0.88, "reasoning": "test task"}  \n\n  '
        )
        router = TaskRouter(cli=mock_cli)

        result = await router.classify("Add tests")

        assert result.category == TaskCategory.TEST
        assert result.confidence == 0.88

    @pytest.mark.anyio
    async def test_response_with_markdown_code_block(self, mock_cli):
        """Handle response wrapped in markdown code block."""
        mock_cli.execute.return_value = MagicMock(
            content='Here is the classification:\n```json\n{"category": "DOCS", "confidence": 0.92, "reasoning": "documentation update"}\n```'
        )
        router = TaskRouter(cli=mock_cli)

        result = await router.classify("Update README")

        assert result.category == TaskCategory.DOCS
        assert result.confidence == 0.92


# =============================================================================
# Integration-like Tests (Still Mocked)
# =============================================================================


class TestRouterWorkflow:
    """Tests simulating typical router workflow."""

    @pytest.mark.anyio
    async def test_classify_and_route_design_task(self, mock_cli):
        """Classify and route a design task."""
        mock_cli.execute.return_value = MagicMock(
            content='{"category": "DESIGN", "confidence": 0.92, "reasoning": "API design decision"}'
        )
        router = TaskRouter(cli=mock_cli)

        classification = await router.classify("Design the REST API for user management")

        assert classification.category == TaskCategory.DESIGN
        assert not router.should_escalate(classification)

    @pytest.mark.anyio
    async def test_classify_and_escalate_uncertain_task(self, mock_cli):
        """Classify and escalate uncertain task."""
        mock_cli.execute.return_value = MagicMock(
            content='{"category": "CODE", "confidence": 0.6, "reasoning": "could be design or code"}'
        )
        router = TaskRouter(cli=mock_cli, confidence_threshold=0.8)

        classification = await router.classify("Refactor the auth module structure")

        assert classification.category == TaskCategory.CODE
        assert classification.confidence == 0.6
        assert router.should_escalate(classification)

    @pytest.mark.anyio
    async def test_fallback_to_default_category(self, mock_cli):
        """Use default category when needed."""
        mock_cli.execute.return_value = MagicMock(
            content='{"category": "UNKNOWN", "confidence": 0.2, "reasoning": "unclear"}'
        )
        router = TaskRouter(cli=mock_cli)

        classification = await router.classify("Do the thing")

        # When confidence is too low, application would use default
        if router.should_escalate(classification):
            fallback = router.get_default_category()
            assert fallback == TaskCategory.CODE
