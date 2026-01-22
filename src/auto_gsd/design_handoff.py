"""Design-to-Coder handoff utilities for LLM-04.

Provides utilities for loading design specifications and formatting
prompts for the Coder Agent. Enables the Coder Agent to receive
structured design specifications as context for implementation.

Based on 07-RESEARCH.md:
- DesignHandoff loads design_specs.md and formats for Coder Agent
- Coder prompt includes design spec content as context
- Handoff validation ensures design spec exists before coding starts
- Design spec path is resolved relative to task working directory

Pattern based on design_spec.py and prompt_template.py.
"""
from __future__ import annotations

import warnings
from pathlib import Path
from string import Template

from .logging import get_logger


logger = get_logger(__name__)


# Prompt template for Coder Agent with design specification context
CODER_WITH_DESIGN_PROMPT = Template("""You are implementing a UI component based on a design specification.

## Design Specification

$design_spec_content

## Task Description

$task_description

## Implementation Requirements

You MUST follow the design specification exactly:

1. **Colors**: Use the exact color values specified in the Color Palette section
2. **Typography**: Match font families, sizes, and weights exactly as specified
3. **Spacing**: Use the exact spacing values defined in the design
4. **Layout**: Implement the layout structure as described
5. **Components**: Build each component with the specified props, styling, and behavior
6. **Accessibility**: Implement ALL accessibility requirements (ARIA labels, keyboard navigation, focus states)

## Implementation Steps

1. First, install any dependencies listed in the Implementation Guidance section
2. Create the file structure as recommended in the design spec
3. Implement each component following the exact specifications
4. Ensure all accessibility requirements are met
5. Test that the implementation matches the design visually and functionally

Begin implementation now. Follow the design specification precisely.
""")


def load_design_spec(spec_path: Path) -> str:
    """Read design specification file content.

    Args:
        spec_path: Path to the design_specs.md file.

    Returns:
        Content of the design specification file.

    Raises:
        FileNotFoundError: If the design spec file does not exist.
    """
    if not spec_path.exists():
        raise FileNotFoundError(
            f"Design specification not found: {spec_path}. "
            f"Ensure the Design Agent has generated the spec before handoff to Coder."
        )

    content = spec_path.read_text()
    logger.debug("Loaded design spec", path=str(spec_path), size=len(content))
    return content


def format_coder_prompt(design_spec_content: str, task_description: str) -> str:
    """Format a prompt for the Coder Agent with design specification context.

    Standalone function for prompt formatting without DesignHandoff class.

    Args:
        design_spec_content: Content of the design specification (markdown).
        task_description: Description of the task to implement.

    Returns:
        Formatted prompt string for the Coder Agent.
    """
    return CODER_WITH_DESIGN_PROMPT.safe_substitute(
        design_spec_content=design_spec_content,
        task_description=task_description,
    )


class DesignHandoff:
    """Design-to-Coder handoff manager.

    Manages the handoff of design specifications from the Design Agent
    to the Coder Agent. Handles finding, loading, and formatting
    design specs for consumption by the Coder Agent.

    Usage:
        handoff = DesignHandoff(Path("./designs"))
        if handoff.has_spec("task-123"):
            prompt = handoff.format_coder_prompt("task-123", "Create login form")
            # Send prompt to Coder Agent
    """

    def __init__(self, design_dir: Path) -> None:
        """Initialize DesignHandoff with a design directory.

        Args:
            design_dir: Directory containing design specification files.

        Raises:
            ValueError: If design_dir does not exist.
        """
        if not design_dir.exists():
            raise ValueError(
                f"Design directory does not exist: {design_dir}. "
                f"Create the directory or specify a valid path."
            )

        if not design_dir.is_dir():
            raise ValueError(
                f"Design path is not a directory: {design_dir}. "
                f"Specify a directory path, not a file."
            )

        self._design_dir = design_dir
        logger.debug("DesignHandoff initialized", design_dir=str(design_dir))

    @property
    def design_dir(self) -> Path:
        """Get the design directory path."""
        return self._design_dir

    def _get_spec_filename(self, task_id: str) -> str:
        """Generate the design spec filename for a task ID.

        Args:
            task_id: Unique identifier for the task.

        Returns:
            Filename for the design spec (e.g., "task-123_design_specs.md").
        """
        # Sanitize task_id for filesystem safety
        safe_task_id = task_id.replace("/", "_").replace("\\", "_")
        return f"{safe_task_id}_design_specs.md"

    def find_spec(self, task_id: str) -> Path | None:
        """Find the design specification file for a task.

        Args:
            task_id: Unique identifier for the task.

        Returns:
            Path to the design spec file if it exists, None otherwise.
        """
        spec_filename = self._get_spec_filename(task_id)
        spec_path = self._design_dir / spec_filename

        if spec_path.exists():
            logger.debug("Found design spec", task_id=task_id, path=str(spec_path))
            return spec_path

        logger.debug("Design spec not found", task_id=task_id, expected=str(spec_path))
        return None

    def has_spec(self, task_id: str) -> bool:
        """Check if a design specification exists for a task.

        Args:
            task_id: Unique identifier for the task.

        Returns:
            True if the design spec exists, False otherwise.
        """
        return self.find_spec(task_id) is not None

    def load_spec(self, task_id: str) -> str:
        """Load the design specification content for a task.

        Args:
            task_id: Unique identifier for the task.

        Returns:
            Content of the design specification file.

        Raises:
            FileNotFoundError: If no design spec exists for the task.
        """
        spec_path = self.find_spec(task_id)

        if spec_path is None:
            spec_filename = self._get_spec_filename(task_id)
            expected_path = self._design_dir / spec_filename
            raise FileNotFoundError(
                f"No design specification found for task '{task_id}'. "
                f"Expected file: {expected_path}. "
                f"Ensure the Design Agent has generated the spec before handoff."
            )

        content = spec_path.read_text()

        # Warn on empty spec but proceed
        if not content.strip():
            warnings.warn(
                f"Design specification for task '{task_id}' is empty. "
                f"The Coder Agent may not have sufficient guidance.",
                UserWarning,
                stacklevel=2,
            )
            logger.warning("Empty design spec", task_id=task_id, path=str(spec_path))

        logger.debug("Loaded spec for task", task_id=task_id, size=len(content))
        return content

    def format_coder_prompt(self, task_id: str, task_description: str) -> str:
        """Format a complete prompt for the Coder Agent.

        Loads the design specification for the task and renders it
        into a prompt template suitable for the Coder Agent.

        Args:
            task_id: Unique identifier for the task.
            task_description: Description of the task to implement.

        Returns:
            Formatted prompt string for the Coder Agent.

        Raises:
            FileNotFoundError: If no design spec exists for the task.
        """
        design_content = self.load_spec(task_id)
        prompt = format_coder_prompt(design_content, task_description)

        logger.info(
            "Formatted coder prompt",
            task_id=task_id,
            design_size=len(design_content),
            prompt_size=len(prompt),
        )
        return prompt

    def list_specs(self) -> list[str]:
        """List all task IDs that have design specifications.

        Scans the design directory for files matching the naming pattern
        and extracts task IDs.

        Returns:
            List of task IDs with design specs in the directory.
        """
        task_ids: list[str] = []

        for path in self._design_dir.iterdir():
            if path.is_file() and path.name.endswith("_design_specs.md"):
                # Extract task_id from filename
                # Filename format: {task_id}_design_specs.md
                task_id = path.name[:-len("_design_specs.md")]
                task_ids.append(task_id)

        logger.debug("Listed design specs", count=len(task_ids), dir=str(self._design_dir))
        return sorted(task_ids)
