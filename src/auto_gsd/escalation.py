"""Human escalation handler for Auto-GSD.

When retry limits are exceeded, this module creates detailed escalation
files and optionally notifies via webhook. Implements COORD-02: human
escalation after N consecutive failures.
"""
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import json
import shutil

from .logging import get_logger

logger = get_logger(__name__)


@dataclass
class EscalationContext:
    """Full context for human escalation review.

    Contains all information needed for a human to understand and
    resolve a failed task that exceeded retry limits.

    Attributes:
        task_id: Unique identifier for the task.
        task_description: Human-readable description of what was being done.
        retry_count: Number of retry attempts made.
        last_error: The final error message/output from the last attempt.
        qa_history: List of all QA attempt results.
        files_modified: List of file paths that were modified during attempts.
        timestamp: ISO 8601 timestamp when escalation was created.
    """

    task_id: str
    task_description: str
    retry_count: int
    last_error: str
    qa_history: list[dict[str, Any]] = field(default_factory=list)
    files_modified: list[str] = field(default_factory=list)
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, Any]:
        """Serialize to dictionary for JSON output.

        Returns:
            Dictionary representation suitable for JSON serialization.
        """
        return asdict(self)

    def to_markdown(self) -> str:
        """Generate human-readable markdown escalation report.

        Returns:
            Formatted markdown string with all escalation details.
        """
        # Format QA history
        if self.qa_history:
            qa_attempts = "\n\n".join(
                f"### Attempt {i + 1}\n```json\n{json.dumps(qa, indent=2, default=str)}\n```"
                for i, qa in enumerate(self.qa_history)
            )
        else:
            qa_attempts = "_No QA history recorded._"

        # Format files modified
        if self.files_modified:
            files_list = "\n".join(f"- `{f}`" for f in self.files_modified)
        else:
            files_list = "_No files modified._"

        return f"""# Escalation Required

**Task ID:** `{self.task_id}`
**Timestamp:** {self.timestamp}
**Retry Count:** {self.retry_count}

## Task Description

{self.task_description}

## Last Error

```
{self.last_error}
```

## Files Modified

{files_list}

## QA History

{qa_attempts}

---

**Human intervention required.** Review the above and either fix manually or provide guidance.
"""


class EscalationHandler:
    """Handles human escalation with file + optional webhook notification.

    Creates structured escalation files (markdown and JSON) when retry
    limits are exceeded, and optionally sends webhook notifications to
    external systems like Slack.

    Attributes:
        _escalation_dir: Directory where escalation files are written.
        _webhook_url: Optional URL for webhook notifications.
    """

    def __init__(
        self,
        escalation_dir: Path,
        webhook_url: str | None = None,
    ) -> None:
        """Initialize the escalation handler.

        Args:
            escalation_dir: Directory for escalation files. Created if missing.
            webhook_url: Optional webhook URL for notifications (Slack-compatible).
        """
        self._escalation_dir = escalation_dir
        self._webhook_url = webhook_url

        # Create directory if it doesn't exist
        self._escalation_dir.mkdir(parents=True, exist_ok=True)
        logger.info(
            "Escalation handler initialized",
            escalation_dir=str(escalation_dir),
            webhook_configured=webhook_url is not None,
        )

    async def escalate(self, context: EscalationContext) -> tuple[Path, Path]:
        """Create escalation files and optionally notify via webhook.

        Creates both markdown (for human reading) and JSON (for programmatic
        access) files in the escalation directory.

        Args:
            context: Full escalation context with task details.

        Returns:
            Tuple of (markdown_path, json_path) for the created files.

        Raises:
            OSError: If file writing fails.
        """
        # Generate safe filename
        safe_timestamp = context.timestamp.replace(":", "-").replace("+", "_")
        safe_task_id = context.task_id.replace("/", "_").replace("\\", "_")
        base_name = f"escalation_{safe_task_id}_{safe_timestamp}"

        # Write markdown file
        md_path = self._escalation_dir / f"{base_name}.md"
        md_path.write_text(context.to_markdown(), encoding="utf-8")

        # Write JSON file
        json_path = self._escalation_dir / f"{base_name}.json"
        json_path.write_text(
            json.dumps(context.to_dict(), indent=2, default=str),
            encoding="utf-8",
        )

        # Log escalation
        logger.warning(
            "Human escalation created",
            task_id=context.task_id,
            filepath=str(md_path),
            retry_count=context.retry_count,
        )

        # Fire-and-forget webhook notification
        if self._webhook_url:
            # Import here to make httpx optional
            try:
                await self._notify_webhook(context, md_path)
            except Exception as e:
                # Don't raise - notification is best-effort
                logger.error(
                    "Webhook notification failed",
                    error=str(e),
                    task_id=context.task_id,
                )

        return md_path, json_path

    async def _notify_webhook(
        self,
        context: EscalationContext,
        filepath: Path,
    ) -> None:
        """Send webhook notification in Slack-compatible format.

        Args:
            context: Escalation context.
            filepath: Path to the escalation file.

        Raises:
            ImportError: If httpx is not installed.
            httpx.HTTPError: If webhook request fails.
        """
        try:
            import httpx
        except ImportError:
            logger.warning(
                "httpx not installed, webhook notification skipped",
                task_id=context.task_id,
            )
            return

        # Truncate long task descriptions for webhook
        description = context.task_description
        if len(description) > 200:
            description = description[:197] + "..."

        # Slack-compatible payload
        payload = {
            "text": f"Escalation required for task {context.task_id}",
            "blocks": [
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": (
                            f"*Task:* {description}\n"
                            f"*Retries:* {context.retry_count}\n"
                            f"*File:* `{filepath}`"
                        ),
                    },
                }
            ],
        }

        async with httpx.AsyncClient() as client:
            response = await client.post(
                self._webhook_url,
                json=payload,
                timeout=10.0,
            )
            response.raise_for_status()

        logger.info(
            "Webhook notification sent",
            task_id=context.task_id,
            webhook_url=self._webhook_url[:50] + "..." if len(self._webhook_url) > 50 else self._webhook_url,
        )

    def list_escalations(self) -> list[Path]:
        """List all escalation markdown files.

        Returns:
            Sorted list of .md file paths in escalation directory.
        """
        if not self._escalation_dir.exists():
            return []

        md_files = list(self._escalation_dir.glob("escalation_*.md"))
        return sorted(md_files)

    def resolve_escalation(self, filepath: Path) -> None:
        """Move escalation files to resolved/ subdirectory.

        Moves both the markdown and JSON files for the given escalation.

        Args:
            filepath: Path to the markdown escalation file.

        Raises:
            FileNotFoundError: If the escalation file doesn't exist.
        """
        if not filepath.exists():
            raise FileNotFoundError(f"Escalation file not found: {filepath}")

        # Create resolved directory
        resolved_dir = self._escalation_dir / "resolved"
        resolved_dir.mkdir(parents=True, exist_ok=True)

        # Move markdown file
        resolved_md = resolved_dir / filepath.name
        shutil.move(str(filepath), str(resolved_md))

        # Move JSON file if it exists
        json_path = filepath.with_suffix(".json")
        if json_path.exists():
            resolved_json = resolved_dir / json_path.name
            shutil.move(str(json_path), str(resolved_json))

        logger.info(
            "Escalation resolved",
            original=str(filepath),
            resolved_to=str(resolved_md),
        )
