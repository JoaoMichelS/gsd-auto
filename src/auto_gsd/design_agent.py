"""Design Agent for producing UI/UX design specifications.

Provides DesignAgent class that uses GeminiCLIWrapper to analyze UI tasks
and produce structured design specifications that the Coder Agent can follow.

Based on 07-RESEARCH.md:
- Uses Gemini's visual reasoning capabilities
- Produces design_specs.md files via DesignSpec dataclass
- Structured JSON prompts for consistent LLM responses
- Robust JSON extraction from LLM responses

Pattern follows router.py for JSON extraction and prompt handling.
"""
from __future__ import annotations

import json
from pathlib import Path
from string import Template

from .design_spec import DesignSpec, ComponentSpec
from .gemini_cli import GeminiCLIWrapper
from .logging import get_logger
from .prompt_template import PromptTemplate

logger = get_logger(__name__)


# Design analysis prompt template
# Uses string.Template syntax ($variable) for safe substitution
DESIGN_ANALYSIS_PROMPT = """You are a senior UI/UX designer analyzing a design task.

## Task
$task_description

## Context
$context

## Instructions
Analyze this task and produce a detailed design specification including:
1. Overall visual direction and layout approach
2. Color palette with specific hex values
3. Typography scale and font choices
4. Component specifications with props and styling
5. Implementation guidance for developers
6. Accessibility considerations

Respond ONLY with valid JSON in this exact format:
{
  "summary": "High-level design direction (1-2 sentences)",
  "layout": "Layout description with specific dimensions/breakpoints",
  "color_palette": {"primary": "#hex", "secondary": "#hex", "background": "#hex", "text": "#hex", "error": "#hex"},
  "typography": {"heading1": "font-family, size, weight", "heading2": "font-family, size, weight", "body": "font-family, size, weight"},
  "spacing": {"xs": "Npx", "sm": "Npx", "md": "Npx", "lg": "Npx"},
  "components": [
    {
      "name": "ComponentName",
      "type": "button|input|card|form|modal|...",
      "description": "What this component does",
      "props": {"propName": "type"},
      "styling": {"property": "value"},
      "behavior": "Interaction description",
      "accessibility": "ARIA and keyboard requirements"
    }
  ],
  "implementation_notes": "Key implementation guidance for developers",
  "file_structure": ["src/components/FeatureName/", "src/components/FeatureName/Component.tsx", "..."],
  "dependencies": ["library@version", "..."],
  "design_rationale": "Why these design choices were made"
}

IMPORTANT: Respond with ONLY the JSON object. No explanatory text before or after.
"""


class DesignAgent:
    """Design Agent using Gemini for UI/UX visual reasoning.

    Produces design_specs.md files that the Coder Agent follows.
    Uses GeminiCLIWrapper to execute design analysis prompts and
    parses responses into structured DesignSpec objects.

    Usage:
        cli = GeminiCLIWrapper(model="gemini-2.5-flash")
        agent = DesignAgent(cli, output_dir=Path("./designs"))

        spec = await agent.design(
            task_id="task-001",
            task_description="Create user login page",
            context="React app with Tailwind CSS",
        )
        print(f"Design saved to: {spec.save(agent.output_dir)}")

    Attributes:
        output_dir: Directory where design spec files are saved.
    """

    def __init__(
        self,
        cli: GeminiCLIWrapper,
        output_dir: Path,
    ) -> None:
        """Initialize Design Agent.

        Args:
            cli: GeminiCLIWrapper for executing design prompts.
            output_dir: Directory for design spec output files.
                       Created if it doesn't exist.
        """
        self._cli = cli
        self._output_dir = output_dir
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self._template = PromptTemplate(
            name="design_analysis",
            template=DESIGN_ANALYSIS_PROMPT,
            required_vars=["task_description", "context"],
            description="Analyze UI task and produce design specification",
        )

    @property
    def output_dir(self) -> Path:
        """Get the output directory for design specs."""
        return self._output_dir

    async def design(
        self,
        task_id: str,
        task_description: str,
        context: str = "",
    ) -> DesignSpec:
        """Produce design specification for a UI task.

        Executes the design analysis prompt using Gemini, parses the
        JSON response into a DesignSpec, saves it to the output directory,
        and returns the spec.

        Args:
            task_id: Unique task identifier (used in filename).
            task_description: Description of the UI task to design.
            context: Additional context (existing code, tech stack, etc.).
                    Defaults to empty string.

        Returns:
            DesignSpec with complete design specification.

        Raises:
            TransientError: If Gemini CLI has a transient error (retry).
            PermanentError: If Gemini CLI has a permanent error.
            ValueError: If response cannot be parsed as valid design JSON.
        """
        # Render prompt with variables
        prompt = self._template.render(
            task_description=task_description,
            context=context or "No additional context provided.",
        )

        logger.debug(
            "Executing design prompt",
            task_id=task_id,
            prompt_length=len(prompt),
        )

        # Execute design prompt with Gemini
        response = await self._cli.execute(prompt)

        logger.debug(
            "Received design response",
            task_id=task_id,
            response_length=len(response.content),
        )

        # Parse design JSON from response
        spec_data = self._parse_design_json(response.content)

        # Build DesignSpec from parsed data
        spec = DesignSpec.from_dict(spec_data, task_id, task_description)

        # Save spec to output directory
        spec_path = spec.save(self._output_dir)

        logger.info(
            "Design spec generated",
            task_id=task_id,
            spec_path=str(spec_path),
            component_count=len(spec.components),
            color_count=len(spec.color_palette),
        )

        return spec

    def _parse_design_json(self, content: str) -> dict:
        """Extract and parse JSON from LLM response.

        Handles various response formats:
        - Clean JSON
        - JSON in markdown code blocks
        - JSON with surrounding explanatory text

        Uses brace-matching to extract JSON objects (similar to
        router.py _extract_json pattern).

        Args:
            content: Raw response content from Gemini.

        Returns:
            Parsed JSON dictionary.

        Raises:
            ValueError: If no valid JSON found or JSON is malformed.
        """
        content = content.strip()

        # Try direct parse first (clean JSON)
        if content.startswith("{"):
            try:
                return json.loads(content)
            except json.JSONDecodeError:
                pass  # Fall through to brace matching

        # Remove markdown code blocks if present
        # Handle ```json\n{...}\n``` and ```{...}```
        import re
        code_block_pattern = r"```(?:json)?\s*(\{[\s\S]*?\})\s*```"
        code_match = re.search(code_block_pattern, content)
        if code_match:
            try:
                return json.loads(code_match.group(1).strip())
            except json.JSONDecodeError:
                pass  # Fall through to brace matching

        # Find JSON by brace matching
        start = content.find("{")
        if start == -1:
            raise ValueError("No JSON found in design response")

        # Track brace depth to find matching closing brace
        depth = 0
        in_string = False
        escape = False
        end = start

        for i, char in enumerate(content[start:], start=start):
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
                    end = i
                    break

        if depth != 0:
            raise ValueError(
                f"Unbalanced braces in design response: {content[:100]}..."
            )

        json_str = content[start : end + 1]

        try:
            return json.loads(json_str)
        except json.JSONDecodeError as e:
            raise ValueError(
                f"Failed to parse design JSON: {e}. Content: {json_str[:100]}..."
            ) from e
