"""Tests for Design Agent implementation.

Tests DesignAgent class including:
- Construction and output directory creation
- Design prompt execution via mock CLI
- JSON parsing from various response formats
- DesignSpec creation from parsed JSON
- File saving to output directory
- Error handling for invalid responses
"""
import json
import pytest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from auto_gsd.design_agent import DesignAgent, DESIGN_ANALYSIS_PROMPT
from auto_gsd.design_spec import DesignSpec, ComponentSpec
from auto_gsd.gemini_cli import GeminiCLIWrapper, GeminiCLIResponse, GeminiCLIUsage


@pytest.fixture
def mock_gemini_cli():
    """Create a mock GeminiCLIWrapper."""
    mock = MagicMock(spec=GeminiCLIWrapper)
    mock.execute = AsyncMock()
    return mock


@pytest.fixture
def sample_design_json():
    """Sample design specification JSON from LLM."""
    return {
        "summary": "Modern login form with email and password fields",
        "layout": "Centered card layout, max-width 400px, vertical stack",
        "color_palette": {
            "primary": "#007bff",
            "secondary": "#6c757d",
            "background": "#ffffff",
            "text": "#212529",
            "error": "#dc3545",
        },
        "typography": {
            "heading1": "Inter, 24px, 600",
            "heading2": "Inter, 18px, 600",
            "body": "Inter, 14px, 400",
        },
        "spacing": {
            "xs": "4px",
            "sm": "8px",
            "md": "16px",
            "lg": "24px",
        },
        "components": [
            {
                "name": "LoginForm",
                "type": "form",
                "description": "Main login form container",
                "props": {"onSubmit": "(data: LoginData) => Promise<void>"},
                "styling": {"padding": "24px", "border-radius": "8px"},
                "behavior": "Validates on submit, shows loading state",
                "accessibility": "Form role with aria-label",
            },
            {
                "name": "EmailInput",
                "type": "input",
                "description": "Email address input field",
                "props": {"value": "string", "onChange": "(value: string) => void"},
                "styling": {"width": "100%", "padding": "12px"},
                "behavior": "Email format validation on blur",
                "accessibility": "Associated label, error announcement",
            },
        ],
        "implementation_notes": "Use React Hook Form for validation, Tailwind for styling",
        "file_structure": [
            "src/components/Login/",
            "src/components/Login/LoginForm.tsx",
            "src/components/Login/EmailInput.tsx",
        ],
        "dependencies": ["react-hook-form@7.x", "@hookform/resolvers@3.x"],
        "design_rationale": "Minimalist design for better conversion rates",
    }


@pytest.fixture
def sample_design_response(sample_design_json):
    """Create a mock GeminiCLIResponse with design JSON."""
    return GeminiCLIResponse(
        content=json.dumps(sample_design_json),
        usage=GeminiCLIUsage(
            prompt_tokens=500,
            candidates_tokens=300,
            total_tokens=800,
        ),
    )


class TestDesignAgentConstruction:
    """Tests for DesignAgent construction."""

    def test_creates_output_dir(self, mock_gemini_cli, tmp_path):
        """Test DesignAgent creates output directory if not exists."""
        output_dir = tmp_path / "designs" / "nested"
        assert not output_dir.exists()

        agent = DesignAgent(mock_gemini_cli, output_dir)

        assert output_dir.exists()
        assert agent.output_dir == output_dir

    def test_uses_existing_output_dir(self, mock_gemini_cli, tmp_path):
        """Test DesignAgent works with existing output directory."""
        output_dir = tmp_path / "existing"
        output_dir.mkdir()

        agent = DesignAgent(mock_gemini_cli, output_dir)

        assert agent.output_dir == output_dir

    def test_stores_cli_reference(self, mock_gemini_cli, tmp_path):
        """Test DesignAgent stores CLI reference."""
        agent = DesignAgent(mock_gemini_cli, tmp_path)

        # Access private attribute for testing
        assert agent._cli is mock_gemini_cli


class TestDesignAgentDesign:
    """Tests for DesignAgent.design() method."""

    @pytest.mark.anyio
    async def test_design_calls_cli_execute(
        self,
        mock_gemini_cli,
        sample_design_response,
        tmp_path,
    ):
        """Test design() calls cli.execute with correct prompt."""
        mock_gemini_cli.execute.return_value = sample_design_response
        agent = DesignAgent(mock_gemini_cli, tmp_path)

        await agent.design(
            task_id="task-001",
            task_description="Create login page",
            context="React with Tailwind",
        )

        # Verify CLI was called
        mock_gemini_cli.execute.assert_called_once()

        # Check prompt contains task description and context
        call_args = mock_gemini_cli.execute.call_args
        prompt = call_args[0][0]  # First positional argument
        assert "Create login page" in prompt
        assert "React with Tailwind" in prompt

    @pytest.mark.anyio
    async def test_design_parses_json_response(
        self,
        mock_gemini_cli,
        sample_design_response,
        tmp_path,
    ):
        """Test design() parses JSON from response."""
        mock_gemini_cli.execute.return_value = sample_design_response
        agent = DesignAgent(mock_gemini_cli, tmp_path)

        spec = await agent.design(
            task_id="task-001",
            task_description="Create login page",
        )

        assert spec.task_id == "task-001"
        assert spec.summary == "Modern login form with email and password fields"
        assert spec.color_palette["primary"] == "#007bff"
        assert len(spec.components) == 2

    @pytest.mark.anyio
    async def test_design_returns_design_spec(
        self,
        mock_gemini_cli,
        sample_design_response,
        tmp_path,
    ):
        """Test design() returns DesignSpec with correct fields."""
        mock_gemini_cli.execute.return_value = sample_design_response
        agent = DesignAgent(mock_gemini_cli, tmp_path)

        spec = await agent.design(
            task_id="task-001",
            task_description="Create login page",
            context="React app",
        )

        assert isinstance(spec, DesignSpec)
        assert spec.task_id == "task-001"
        assert spec.task_description == "Create login page"
        assert spec.layout == "Centered card layout, max-width 400px, vertical stack"
        assert spec.typography["heading1"] == "Inter, 24px, 600"
        assert spec.spacing["md"] == "16px"
        assert spec.implementation_notes == "Use React Hook Form for validation, Tailwind for styling"
        assert len(spec.file_structure) == 3
        assert len(spec.dependencies) == 2
        assert spec.design_rationale == "Minimalist design for better conversion rates"

    @pytest.mark.anyio
    async def test_design_saves_spec_to_output_dir(
        self,
        mock_gemini_cli,
        sample_design_response,
        tmp_path,
    ):
        """Test design() saves spec to output directory."""
        mock_gemini_cli.execute.return_value = sample_design_response
        agent = DesignAgent(mock_gemini_cli, tmp_path)

        spec = await agent.design(
            task_id="task-001",
            task_description="Create login page",
        )

        # Check file was created
        expected_path = tmp_path / "task-001_design_specs.md"
        assert expected_path.exists()

        # Check content
        content = expected_path.read_text()
        assert "# Design Specification: task-001" in content
        assert "Modern login form" in content

    @pytest.mark.anyio
    async def test_design_default_context(
        self,
        mock_gemini_cli,
        sample_design_response,
        tmp_path,
    ):
        """Test design() uses default context when none provided."""
        mock_gemini_cli.execute.return_value = sample_design_response
        agent = DesignAgent(mock_gemini_cli, tmp_path)

        await agent.design(
            task_id="task-001",
            task_description="Create login page",
        )

        # Check prompt uses default context
        prompt = mock_gemini_cli.execute.call_args[0][0]
        assert "No additional context provided" in prompt

    @pytest.mark.anyio
    async def test_design_components_parsed_correctly(
        self,
        mock_gemini_cli,
        sample_design_response,
        tmp_path,
    ):
        """Test components are parsed into ComponentSpec objects."""
        mock_gemini_cli.execute.return_value = sample_design_response
        agent = DesignAgent(mock_gemini_cli, tmp_path)

        spec = await agent.design(
            task_id="task-001",
            task_description="Create login page",
        )

        assert len(spec.components) == 2
        assert all(isinstance(c, ComponentSpec) for c in spec.components)

        login_form = spec.components[0]
        assert login_form.name == "LoginForm"
        assert login_form.type == "form"
        assert login_form.props["onSubmit"] == "(data: LoginData) => Promise<void>"
        assert login_form.styling["padding"] == "24px"
        assert login_form.behavior == "Validates on submit, shows loading state"
        assert login_form.accessibility == "Form role with aria-label"


class TestDesignAgentJsonParsing:
    """Tests for DesignAgent._parse_design_json() method."""

    @pytest.fixture
    def agent(self, mock_gemini_cli, tmp_path):
        """Create agent for testing."""
        return DesignAgent(mock_gemini_cli, tmp_path)

    def test_parse_clean_json(self, agent, sample_design_json):
        """Test parsing clean JSON string."""
        json_str = json.dumps(sample_design_json)

        result = agent._parse_design_json(json_str)

        assert result["summary"] == sample_design_json["summary"]
        assert result["color_palette"] == sample_design_json["color_palette"]

    def test_parse_json_in_markdown_code_block(self, agent, sample_design_json):
        """Test parsing JSON wrapped in markdown code block."""
        content = f"```json\n{json.dumps(sample_design_json)}\n```"

        result = agent._parse_design_json(content)

        assert result["summary"] == sample_design_json["summary"]

    def test_parse_json_in_code_block_no_lang(self, agent, sample_design_json):
        """Test parsing JSON in code block without language specifier."""
        content = f"```\n{json.dumps(sample_design_json)}\n```"

        result = agent._parse_design_json(content)

        assert result["summary"] == sample_design_json["summary"]

    def test_parse_json_with_surrounding_text(self, agent, sample_design_json):
        """Test parsing JSON with explanatory text around it."""
        content = f"""Here is the design specification:

{json.dumps(sample_design_json)}

I hope this helps with implementation."""

        result = agent._parse_design_json(content)

        assert result["summary"] == sample_design_json["summary"]

    def test_parse_json_with_leading_text(self, agent, sample_design_json):
        """Test parsing JSON with text before it."""
        content = f"Based on your requirements, here is the specification:\n\n{json.dumps(sample_design_json)}"

        result = agent._parse_design_json(content)

        assert result["summary"] == sample_design_json["summary"]

    def test_parse_json_with_nested_braces(self, agent):
        """Test parsing JSON containing nested objects."""
        nested_json = {
            "summary": "Test",
            "color_palette": {
                "primary": {"light": "#fff", "dark": "#000"},
            },
            "components": [],
        }
        content = json.dumps(nested_json)

        result = agent._parse_design_json(content)

        assert result["color_palette"]["primary"]["light"] == "#fff"

    def test_parse_json_with_strings_containing_braces(self, agent):
        """Test parsing JSON with strings containing braces."""
        json_with_braces = {
            "summary": "Use {variable} syntax for templates",
            "implementation_notes": "const fn = () => { return value; }",
            "components": [],
        }
        content = json.dumps(json_with_braces)

        result = agent._parse_design_json(content)

        assert "{variable}" in result["summary"]
        assert "{ return" in result["implementation_notes"]

    def test_parse_raises_on_no_json(self, agent):
        """Test _parse_design_json raises ValueError when no JSON found."""
        content = "This is just plain text without any JSON."

        with pytest.raises(ValueError, match="No JSON found"):
            agent._parse_design_json(content)

    def test_parse_raises_on_invalid_json(self, agent):
        """Test _parse_design_json raises ValueError on malformed JSON."""
        content = '{"summary": "incomplete json'

        with pytest.raises(ValueError):
            agent._parse_design_json(content)

    def test_parse_raises_on_unbalanced_braces(self, agent):
        """Test _parse_design_json raises ValueError on unbalanced braces."""
        content = '{"summary": "test", "nested": {'

        with pytest.raises(ValueError, match="Unbalanced braces"):
            agent._parse_design_json(content)


class TestDesignAgentIntegration:
    """Integration tests for DesignAgent."""

    @pytest.mark.anyio
    async def test_full_design_flow(self, mock_gemini_cli, sample_design_json, tmp_path):
        """Test complete design flow: prompt -> response -> spec -> file."""
        # Setup mock response
        response = GeminiCLIResponse(
            content=json.dumps(sample_design_json),
            usage=GeminiCLIUsage(
                prompt_tokens=500,
                candidates_tokens=400,
                total_tokens=900,
            ),
        )
        mock_gemini_cli.execute.return_value = response

        # Create agent and run design
        agent = DesignAgent(mock_gemini_cli, tmp_path)
        spec = await agent.design(
            task_id="integration-test",
            task_description="Create a user dashboard",
            context="Next.js app with Tailwind CSS and shadcn/ui",
        )

        # Verify spec
        assert spec.task_id == "integration-test"
        assert spec.task_description == "Create a user dashboard"
        assert len(spec.components) == 2
        assert spec.color_palette["primary"] == "#007bff"

        # Verify file
        file_path = tmp_path / "integration-test_design_specs.md"
        assert file_path.exists()

        content = file_path.read_text()
        assert "# Design Specification: integration-test" in content
        assert "## Components" in content
        assert "### LoginForm" in content
        assert "### EmailInput" in content

    @pytest.mark.anyio
    async def test_design_with_code_block_response(
        self, mock_gemini_cli, sample_design_json, tmp_path
    ):
        """Test design handles JSON wrapped in code block."""
        # Setup mock response with code block
        response = GeminiCLIResponse(
            content=f"Here is your design:\n\n```json\n{json.dumps(sample_design_json)}\n```\n\nLet me know if you need changes.",
            usage=GeminiCLIUsage(total_tokens=800),
        )
        mock_gemini_cli.execute.return_value = response

        agent = DesignAgent(mock_gemini_cli, tmp_path)
        spec = await agent.design(
            task_id="code-block-test",
            task_description="Test task",
        )

        assert spec.summary == sample_design_json["summary"]
        assert len(spec.components) == 2

    @pytest.mark.anyio
    async def test_design_with_minimal_json(self, mock_gemini_cli, tmp_path):
        """Test design handles minimal JSON response."""
        minimal_json = {
            "summary": "Simple page",
            "layout": "Single column",
            "components": [],
        }
        response = GeminiCLIResponse(
            content=json.dumps(minimal_json),
            usage=GeminiCLIUsage(),
        )
        mock_gemini_cli.execute.return_value = response

        agent = DesignAgent(mock_gemini_cli, tmp_path)
        spec = await agent.design(
            task_id="minimal-test",
            task_description="Minimal task",
        )

        assert spec.summary == "Simple page"
        assert spec.layout == "Single column"
        assert spec.components == []
        assert spec.color_palette == {}


class TestDesignAnalysisPrompt:
    """Tests for the design analysis prompt template."""

    def test_prompt_template_exists(self):
        """Test DESIGN_ANALYSIS_PROMPT is defined."""
        assert DESIGN_ANALYSIS_PROMPT is not None
        assert len(DESIGN_ANALYSIS_PROMPT) > 100

    def test_prompt_contains_required_instructions(self):
        """Test prompt contains required design instructions."""
        assert "visual direction" in DESIGN_ANALYSIS_PROMPT.lower()
        assert "color palette" in DESIGN_ANALYSIS_PROMPT.lower()
        assert "typography" in DESIGN_ANALYSIS_PROMPT.lower()
        assert "component" in DESIGN_ANALYSIS_PROMPT.lower()
        assert "accessibility" in DESIGN_ANALYSIS_PROMPT.lower()

    def test_prompt_specifies_json_format(self):
        """Test prompt specifies JSON response format."""
        assert "JSON" in DESIGN_ANALYSIS_PROMPT
        assert "summary" in DESIGN_ANALYSIS_PROMPT
        assert "color_palette" in DESIGN_ANALYSIS_PROMPT
        assert "components" in DESIGN_ANALYSIS_PROMPT

    def test_prompt_has_template_variables(self):
        """Test prompt has required template variables."""
        assert "$task_description" in DESIGN_ANALYSIS_PROMPT
        assert "$context" in DESIGN_ANALYSIS_PROMPT
