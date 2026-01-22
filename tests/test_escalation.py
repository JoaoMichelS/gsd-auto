"""Tests for the escalation module.

Covers EscalationContext, EscalationHandler, and webhook notifications.
"""
import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from auto_gsd.escalation import EscalationContext, EscalationHandler


# =============================================================================
# EscalationContext Tests
# =============================================================================


class TestEscalationContext:
    """Tests for EscalationContext dataclass."""

    def test_construction_with_all_fields(self) -> None:
        """Test creating context with all fields."""
        context = EscalationContext(
            task_id="task-123",
            task_description="Implement feature X",
            retry_count=3,
            last_error="AssertionError: expected True",
            qa_history=[{"attempt": 1, "verdict": "fail"}],
            files_modified=["src/feature.py", "tests/test_feature.py"],
            timestamp="2026-01-22T10:00:00+00:00",
        )

        assert context.task_id == "task-123"
        assert context.task_description == "Implement feature X"
        assert context.retry_count == 3
        assert context.last_error == "AssertionError: expected True"
        assert context.qa_history == [{"attempt": 1, "verdict": "fail"}]
        assert context.files_modified == ["src/feature.py", "tests/test_feature.py"]
        assert context.timestamp == "2026-01-22T10:00:00+00:00"

    def test_construction_with_defaults(self) -> None:
        """Test creating context with default values."""
        context = EscalationContext(
            task_id="task-456",
            task_description="Fix bug Y",
            retry_count=2,
            last_error="IndexError: list out of range",
        )

        assert context.task_id == "task-456"
        assert context.qa_history == []
        assert context.files_modified == []
        # Timestamp should be auto-generated
        assert context.timestamp is not None
        assert "T" in context.timestamp

    def test_to_dict_returns_serializable_dict(self) -> None:
        """Test to_dict returns JSON-serializable dictionary."""
        context = EscalationContext(
            task_id="task-789",
            task_description="Add tests",
            retry_count=1,
            last_error="No error",
            qa_history=[{"result": "pass"}],
            files_modified=["test.py"],
            timestamp="2026-01-22T12:00:00Z",
        )

        result = context.to_dict()

        assert isinstance(result, dict)
        assert result["task_id"] == "task-789"
        assert result["task_description"] == "Add tests"
        assert result["retry_count"] == 1
        assert result["last_error"] == "No error"
        assert result["qa_history"] == [{"result": "pass"}]
        assert result["files_modified"] == ["test.py"]
        assert result["timestamp"] == "2026-01-22T12:00:00Z"

        # Verify it's JSON serializable
        json_str = json.dumps(result)
        assert "task-789" in json_str

    def test_to_markdown_includes_all_sections(self) -> None:
        """Test to_markdown includes all required sections."""
        context = EscalationContext(
            task_id="task-md-test",
            task_description="Implement markdown export",
            retry_count=5,
            last_error="TypeError: unexpected argument",
            qa_history=[{"attempt": 1, "verdict": "fail", "output": "error"}],
            files_modified=["markdown.py"],
            timestamp="2026-01-22T15:30:00Z",
        )

        md = context.to_markdown()

        # Check header
        assert "# Escalation Required" in md
        assert "task-md-test" in md
        assert "2026-01-22T15:30:00Z" in md
        assert "**Retry Count:** 5" in md

        # Check task description section
        assert "## Task Description" in md
        assert "Implement markdown export" in md

        # Check last error section (code block)
        assert "## Last Error" in md
        assert "```" in md
        assert "TypeError: unexpected argument" in md

        # Check files modified list
        assert "## Files Modified" in md
        assert "`markdown.py`" in md

        # Check QA history
        assert "## QA History" in md
        assert "### Attempt 1" in md

        # Check footer
        assert "Human intervention required" in md

    def test_to_markdown_formats_qa_history_correctly(self) -> None:
        """Test QA history is formatted as JSON code blocks."""
        context = EscalationContext(
            task_id="qa-test",
            task_description="Test QA formatting",
            retry_count=2,
            last_error="Error",
            qa_history=[
                {"attempt": 1, "verdict": "fail", "error": "First error"},
                {"attempt": 2, "verdict": "fail", "error": "Second error"},
            ],
        )

        md = context.to_markdown()

        assert "### Attempt 1" in md
        assert "### Attempt 2" in md
        assert "First error" in md
        assert "Second error" in md
        # Should be in JSON format
        assert "```json" in md

    def test_to_markdown_handles_empty_qa_history(self) -> None:
        """Test markdown generation with empty QA history."""
        context = EscalationContext(
            task_id="empty-qa",
            task_description="No QA attempts",
            retry_count=0,
            last_error="N/A",
            qa_history=[],
        )

        md = context.to_markdown()

        assert "No QA history recorded" in md

    def test_to_markdown_handles_empty_files_modified(self) -> None:
        """Test markdown generation with no modified files."""
        context = EscalationContext(
            task_id="no-files",
            task_description="Nothing modified",
            retry_count=1,
            last_error="Error",
            files_modified=[],
        )

        md = context.to_markdown()

        assert "No files modified" in md


# =============================================================================
# EscalationHandler.__init__ Tests
# =============================================================================


class TestEscalationHandlerInit:
    """Tests for EscalationHandler initialization."""

    def test_creates_escalation_dir_if_missing(self, tmp_path: Path) -> None:
        """Test directory is created if it doesn't exist."""
        escalation_dir = tmp_path / "new_escalations"
        assert not escalation_dir.exists()

        handler = EscalationHandler(escalation_dir)

        assert escalation_dir.exists()
        assert escalation_dir.is_dir()

    def test_works_with_existing_directory(self, tmp_path: Path) -> None:
        """Test handler works with pre-existing directory."""
        escalation_dir = tmp_path / "existing"
        escalation_dir.mkdir()

        handler = EscalationHandler(escalation_dir)

        assert escalation_dir.exists()

    def test_stores_webhook_url_none(self, tmp_path: Path) -> None:
        """Test webhook_url can be None."""
        handler = EscalationHandler(tmp_path, webhook_url=None)

        assert handler._webhook_url is None

    def test_stores_webhook_url_string(self, tmp_path: Path) -> None:
        """Test webhook_url can be a string."""
        url = "https://hooks.slack.com/services/xxx/yyy/zzz"
        handler = EscalationHandler(tmp_path, webhook_url=url)

        assert handler._webhook_url == url


# =============================================================================
# EscalationHandler.escalate() Tests
# =============================================================================


class TestEscalationHandlerEscalate:
    """Tests for escalate() method."""

    @pytest.fixture
    def handler(self, tmp_path: Path) -> EscalationHandler:
        """Create handler with temp directory."""
        return EscalationHandler(tmp_path)

    @pytest.fixture
    def context(self) -> EscalationContext:
        """Create sample escalation context."""
        return EscalationContext(
            task_id="test-task",
            task_description="Test task description",
            retry_count=3,
            last_error="Test error message",
            qa_history=[{"attempt": 1, "result": "fail"}],
            files_modified=["test.py"],
            timestamp="2026-01-22T10:00:00Z",
        )

    @pytest.mark.anyio
    async def test_creates_markdown_file_with_correct_content(
        self, handler: EscalationHandler, context: EscalationContext, tmp_path: Path
    ) -> None:
        """Test markdown file is created with expected content."""
        md_path, json_path = await handler.escalate(context)

        assert md_path.exists()
        content = md_path.read_text()
        assert "# Escalation Required" in content
        assert "test-task" in content
        assert "Test task description" in content
        assert "Test error message" in content

    @pytest.mark.anyio
    async def test_creates_json_file_with_correct_content(
        self, handler: EscalationHandler, context: EscalationContext, tmp_path: Path
    ) -> None:
        """Test JSON file is created with expected content."""
        md_path, json_path = await handler.escalate(context)

        assert json_path.exists()
        data = json.loads(json_path.read_text())
        assert data["task_id"] == "test-task"
        assert data["task_description"] == "Test task description"
        assert data["retry_count"] == 3

    @pytest.mark.anyio
    async def test_returns_both_file_paths(
        self, handler: EscalationHandler, context: EscalationContext
    ) -> None:
        """Test returns tuple of (md_path, json_path)."""
        result = await handler.escalate(context)

        assert isinstance(result, tuple)
        assert len(result) == 2
        md_path, json_path = result
        assert md_path.suffix == ".md"
        assert json_path.suffix == ".json"

    @pytest.mark.anyio
    async def test_files_exist_after_call(
        self, handler: EscalationHandler, context: EscalationContext
    ) -> None:
        """Test both files exist after escalate() returns."""
        md_path, json_path = await handler.escalate(context)

        assert md_path.exists()
        assert json_path.exists()

    @pytest.mark.anyio
    async def test_logs_warning_with_task_id(
        self, handler: EscalationHandler, context: EscalationContext
    ) -> None:
        """Test WARNING is logged with task_id."""
        with patch("auto_gsd.escalation.logger") as mock_logger:
            await handler.escalate(context)

            mock_logger.warning.assert_called()
            call_args = mock_logger.warning.call_args
            assert "Human escalation created" in call_args[0][0]
            assert call_args[1]["task_id"] == "test-task"

    @pytest.mark.anyio
    async def test_sanitizes_task_id_in_filename(
        self, handler: EscalationHandler, tmp_path: Path
    ) -> None:
        """Test task IDs with special chars are sanitized."""
        context = EscalationContext(
            task_id="task/with\\slashes",
            task_description="Test",
            retry_count=1,
            last_error="Error",
            timestamp="2026-01-22T10:00:00Z",
        )

        md_path, json_path = await handler.escalate(context)

        # Slashes should be replaced with underscores
        assert "/" not in md_path.name
        assert "\\" not in md_path.name


# =============================================================================
# EscalationHandler._notify_webhook() Tests
# =============================================================================


# Try to import httpx, skip tests if not available
try:
    import httpx
    HTTPX_AVAILABLE = True
except ImportError:
    HTTPX_AVAILABLE = False


def create_mock_httpx_module():
    """Create a mock httpx module with AsyncClient."""
    mock_httpx = MagicMock()
    mock_client = AsyncMock()
    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()
    mock_client.post.return_value = mock_response
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None
    mock_httpx.AsyncClient.return_value = mock_client
    return mock_httpx, mock_client


class TestEscalationHandlerWebhook:
    """Tests for webhook notification."""

    @pytest.mark.anyio
    async def test_sends_post_to_webhook_url(self, tmp_path: Path) -> None:
        """Test POST request is sent to webhook URL."""
        webhook_url = "https://hooks.slack.com/test"
        handler = EscalationHandler(tmp_path, webhook_url=webhook_url)
        context = EscalationContext(
            task_id="webhook-test",
            task_description="Test webhook",
            retry_count=2,
            last_error="Error",
        )

        mock_httpx, mock_client = create_mock_httpx_module()

        import sys
        with patch.dict(sys.modules, {"httpx": mock_httpx}):
            await handler._notify_webhook(context, tmp_path / "test.md")

            mock_client.post.assert_called_once()
            call_args = mock_client.post.call_args
            assert call_args[0][0] == webhook_url

    @pytest.mark.anyio
    async def test_payload_is_slack_compatible(self, tmp_path: Path) -> None:
        """Test webhook payload matches Slack format."""
        handler = EscalationHandler(tmp_path, webhook_url="https://hooks.slack.com/test")
        context = EscalationContext(
            task_id="slack-test",
            task_description="Test Slack format",
            retry_count=3,
            last_error="Error",
        )

        mock_httpx, mock_client = create_mock_httpx_module()

        import sys
        with patch.dict(sys.modules, {"httpx": mock_httpx}):
            await handler._notify_webhook(context, tmp_path / "test.md")

            call_kwargs = mock_client.post.call_args[1]
            payload = call_kwargs["json"]

            # Slack format requires "text" and "blocks"
            assert "text" in payload
            assert "blocks" in payload
            assert payload["text"] == "Escalation required for task slack-test"
            assert isinstance(payload["blocks"], list)
            assert payload["blocks"][0]["type"] == "section"

    @pytest.mark.anyio
    async def test_handles_httpx_errors_gracefully(self, tmp_path: Path) -> None:
        """Test httpx errors are caught and logged."""
        handler = EscalationHandler(tmp_path, webhook_url="https://hooks.slack.com/test")
        context = EscalationContext(
            task_id="error-test",
            task_description="Test error handling",
            retry_count=1,
            last_error="Error",
        )

        mock_httpx, mock_client = create_mock_httpx_module()
        mock_client.post.side_effect = Exception("Connection failed")

        import sys
        with patch.dict(sys.modules, {"httpx": mock_httpx}):
            # Should not raise
            await handler._notify_webhook(context, tmp_path / "test.md")

    @pytest.mark.anyio
    async def test_handles_missing_httpx(self, tmp_path: Path) -> None:
        """Test graceful handling when httpx is not installed."""
        handler = EscalationHandler(tmp_path, webhook_url="https://hooks.slack.com/test")
        context = EscalationContext(
            task_id="missing-httpx",
            task_description="Test missing import",
            retry_count=1,
            last_error="Error",
        )

        # Create a mock that raises ImportError when accessed
        def mock_import(name, *args, **kwargs):
            if name == "httpx":
                raise ImportError("No module named 'httpx'")
            return original_import(name, *args, **kwargs)

        import builtins
        original_import = builtins.__import__

        import sys
        # Remove httpx from sys.modules if it exists
        httpx_modules = [k for k in sys.modules if k == "httpx" or k.startswith("httpx.")]
        saved_modules = {k: sys.modules.pop(k) for k in httpx_modules}

        try:
            with patch.object(builtins, "__import__", side_effect=mock_import):
                with patch("auto_gsd.escalation.logger") as mock_logger:
                    await handler._notify_webhook(context, tmp_path / "test.md")
                    mock_logger.warning.assert_called()
                    # Check the warning was about missing httpx
                    call_args = mock_logger.warning.call_args
                    assert "httpx not installed" in call_args[0][0]
        finally:
            # Restore modules
            sys.modules.update(saved_modules)

    @pytest.mark.anyio
    async def test_timeout_is_10_seconds(self, tmp_path: Path) -> None:
        """Test webhook request has 10 second timeout."""
        handler = EscalationHandler(tmp_path, webhook_url="https://hooks.slack.com/test")
        context = EscalationContext(
            task_id="timeout-test",
            task_description="Test timeout",
            retry_count=1,
            last_error="Error",
        )

        mock_httpx, mock_client = create_mock_httpx_module()

        import sys
        with patch.dict(sys.modules, {"httpx": mock_httpx}):
            await handler._notify_webhook(context, tmp_path / "test.md")

            call_kwargs = mock_client.post.call_args[1]
            assert call_kwargs["timeout"] == 10.0

    @pytest.mark.anyio
    async def test_truncates_long_task_descriptions(self, tmp_path: Path) -> None:
        """Test long task descriptions are truncated in webhook."""
        handler = EscalationHandler(tmp_path, webhook_url="https://hooks.slack.com/test")
        long_description = "A" * 500  # Very long description
        context = EscalationContext(
            task_id="truncate-test",
            task_description=long_description,
            retry_count=1,
            last_error="Error",
        )

        mock_httpx, mock_client = create_mock_httpx_module()

        import sys
        with patch.dict(sys.modules, {"httpx": mock_httpx}):
            await handler._notify_webhook(context, tmp_path / "test.md")

            call_kwargs = mock_client.post.call_args[1]
            payload = call_kwargs["json"]
            text = payload["blocks"][0]["text"]["text"]
            # Description should be truncated to 200 chars + "..."
            assert "..." in text


# =============================================================================
# EscalationHandler.list_escalations() Tests
# =============================================================================


class TestEscalationHandlerList:
    """Tests for list_escalations() method."""

    def test_returns_empty_list_when_no_escalations(self, tmp_path: Path) -> None:
        """Test empty list when directory has no escalation files."""
        handler = EscalationHandler(tmp_path)

        result = handler.list_escalations()

        assert result == []

    def test_returns_sorted_list_of_md_files(self, tmp_path: Path) -> None:
        """Test returns sorted .md files."""
        handler = EscalationHandler(tmp_path)

        # Create some escalation files
        (tmp_path / "escalation_task1_2026-01-22.md").touch()
        (tmp_path / "escalation_task2_2026-01-23.md").touch()
        (tmp_path / "escalation_task0_2026-01-21.md").touch()

        result = handler.list_escalations()

        assert len(result) == 3
        # Should be sorted alphabetically (which is also chronologically for our naming)
        assert result[0].name == "escalation_task0_2026-01-21.md"
        assert result[2].name == "escalation_task2_2026-01-23.md"

    def test_ignores_json_files(self, tmp_path: Path) -> None:
        """Test only .md files are returned, not .json."""
        handler = EscalationHandler(tmp_path)

        # Create both file types
        (tmp_path / "escalation_task1_2026-01-22.md").touch()
        (tmp_path / "escalation_task1_2026-01-22.json").touch()

        result = handler.list_escalations()

        assert len(result) == 1
        assert result[0].suffix == ".md"

    def test_only_matches_escalation_prefix(self, tmp_path: Path) -> None:
        """Test only files with escalation_ prefix are returned."""
        handler = EscalationHandler(tmp_path)

        # Create various files
        (tmp_path / "escalation_task1_2026.md").touch()
        (tmp_path / "other_file.md").touch()
        (tmp_path / "readme.md").touch()

        result = handler.list_escalations()

        assert len(result) == 1
        assert "escalation_" in result[0].name


# =============================================================================
# EscalationHandler.resolve_escalation() Tests
# =============================================================================


class TestEscalationHandlerResolve:
    """Tests for resolve_escalation() method."""

    def test_moves_files_to_resolved_subdirectory(self, tmp_path: Path) -> None:
        """Test files are moved to resolved/ subdirectory."""
        handler = EscalationHandler(tmp_path)

        # Create escalation files
        md_path = tmp_path / "escalation_test.md"
        json_path = tmp_path / "escalation_test.json"
        md_path.write_text("# Escalation")
        json_path.write_text("{}")

        handler.resolve_escalation(md_path)

        # Original files should not exist
        assert not md_path.exists()
        assert not json_path.exists()

        # Files should be in resolved/
        resolved_dir = tmp_path / "resolved"
        assert (resolved_dir / "escalation_test.md").exists()
        assert (resolved_dir / "escalation_test.json").exists()

    def test_creates_resolved_dir_if_missing(self, tmp_path: Path) -> None:
        """Test resolved/ directory is created if it doesn't exist."""
        handler = EscalationHandler(tmp_path)

        resolved_dir = tmp_path / "resolved"
        assert not resolved_dir.exists()

        # Create escalation file
        md_path = tmp_path / "escalation_create_resolved.md"
        md_path.write_text("# Escalation")

        handler.resolve_escalation(md_path)

        assert resolved_dir.exists()

    def test_logs_resolution(self, tmp_path: Path) -> None:
        """Test resolution is logged."""
        handler = EscalationHandler(tmp_path)

        md_path = tmp_path / "escalation_log_test.md"
        md_path.write_text("# Escalation")

        with patch("auto_gsd.escalation.logger") as mock_logger:
            handler.resolve_escalation(md_path)

            mock_logger.info.assert_called()
            call_args = mock_logger.info.call_args
            assert "Escalation resolved" in call_args[0][0]

    def test_raises_file_not_found_for_missing_file(self, tmp_path: Path) -> None:
        """Test FileNotFoundError for non-existent escalation file."""
        handler = EscalationHandler(tmp_path)

        missing_path = tmp_path / "escalation_missing.md"

        with pytest.raises(FileNotFoundError):
            handler.resolve_escalation(missing_path)

    def test_works_without_json_file(self, tmp_path: Path) -> None:
        """Test resolve works when only .md file exists (no .json)."""
        handler = EscalationHandler(tmp_path)

        md_path = tmp_path / "escalation_md_only.md"
        md_path.write_text("# Escalation")

        # Should not raise
        handler.resolve_escalation(md_path)

        resolved_dir = tmp_path / "resolved"
        assert (resolved_dir / "escalation_md_only.md").exists()
