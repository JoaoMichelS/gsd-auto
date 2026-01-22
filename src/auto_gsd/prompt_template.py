"""Prompt template system for structured prompt construction.

Provides PromptTemplate and PromptLibrary classes for managing
prompts with variable substitution. Uses Python's string.Template
for safe variable substitution (no code execution risk).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from string import Template
from typing import Any


@dataclass
class PromptTemplate:
    """Template for constructing prompts with variable substitution.

    Uses Python string.Template for safe variable substitution.
    Variables are marked with $variable or ${variable} syntax.

    Example:
        template = PromptTemplate(
            name="classify_task",
            template="Classify this task: $task_description\\nOptions: $options",
            required_vars=["task_description", "options"],
        )
        prompt = template.render(
            task_description="Fix login bug",
            options="bug_fix, feature, refactor",
        )
    """

    name: str
    template: str
    required_vars: list[str] = field(default_factory=list)
    description: str = ""

    def render(self, **variables: str) -> str:
        """Render template with provided variables.

        Args:
            **variables: Variable names and values to substitute.

        Returns:
            Rendered prompt string.

        Raises:
            ValueError: If required variables are missing.
        """
        # Check required variables
        missing = [v for v in self.required_vars if v not in variables]
        if missing:
            raise ValueError(f"Missing required variables: {missing}")

        # Use string.Template for safe substitution
        t = Template(self.template)
        return t.safe_substitute(**variables)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "name": self.name,
            "template": self.template,
            "required_vars": self.required_vars,
            "description": self.description,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PromptTemplate:
        """Create from dictionary.

        Args:
            data: Dictionary containing template data.

        Returns:
            PromptTemplate instance.
        """
        return cls(
            name=data["name"],
            template=data["template"],
            required_vars=data.get("required_vars", []),
            description=data.get("description", ""),
        )


class PromptLibrary:
    """Collection of prompt templates.

    Usage:
        library = PromptLibrary()
        library.add(PromptTemplate(name="classify", ...))
        prompt = library.render("classify", task="Fix bug")
    """

    def __init__(self) -> None:
        """Initialize empty template library."""
        self._templates: dict[str, PromptTemplate] = {}

    def add(self, template: PromptTemplate) -> None:
        """Add template to library.

        Args:
            template: PromptTemplate to add.
        """
        self._templates[template.name] = template

    def get(self, name: str) -> PromptTemplate:
        """Get template by name.

        Args:
            name: Name of the template to retrieve.

        Returns:
            The requested PromptTemplate.

        Raises:
            KeyError: If template not found.
        """
        if name not in self._templates:
            raise KeyError(f"Template not found: {name}")
        return self._templates[name]

    def render(self, template_name: str, **variables: str) -> str:
        """Render a template by name.

        Args:
            template_name: Name of the template to render.
            **variables: Variables to substitute in the template.

        Returns:
            Rendered prompt string.

        Raises:
            KeyError: If template not found.
            ValueError: If required variables are missing.
        """
        return self.get(template_name).render(**variables)

    def list_templates(self) -> list[str]:
        """List all template names.

        Returns:
            List of template names in the library.
        """
        return list(self._templates.keys())

    def __len__(self) -> int:
        """Return number of templates in library."""
        return len(self._templates)

    def __contains__(self, name: str) -> bool:
        """Check if template exists in library."""
        return name in self._templates
