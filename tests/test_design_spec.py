"""Tests for design specification dataclasses.

Tests DesignSpec and ComponentSpec classes including:
- Construction with all fields
- to_dict/from_dict serialization
- to_markdown generation with all sections
- Table formatting in markdown
- File saving
- Handling of missing optional fields
"""
import json
import pytest
from pathlib import Path

from auto_gsd.design_spec import ComponentSpec, DesignSpec


class TestComponentSpec:
    """Tests for ComponentSpec dataclass."""

    def test_construction_minimal(self):
        """Test ComponentSpec with required fields only."""
        spec = ComponentSpec(
            name="Button",
            type="button",
            description="A clickable button",
        )
        assert spec.name == "Button"
        assert spec.type == "button"
        assert spec.description == "A clickable button"
        assert spec.props == {}
        assert spec.styling == {}
        assert spec.behavior == ""
        assert spec.accessibility == ""

    def test_construction_full(self):
        """Test ComponentSpec with all fields."""
        spec = ComponentSpec(
            name="PrimaryButton",
            type="button",
            description="Main call-to-action button",
            props={"label": "string", "onClick": "() => void"},
            styling={"background": "#007bff", "border-radius": "4px"},
            behavior="Ripple effect on click",
            accessibility="ARIA label required",
        )
        assert spec.name == "PrimaryButton"
        assert spec.props["label"] == "string"
        assert spec.styling["background"] == "#007bff"
        assert spec.behavior == "Ripple effect on click"
        assert spec.accessibility == "ARIA label required"

    def test_to_dict(self):
        """Test ComponentSpec serialization to dict."""
        spec = ComponentSpec(
            name="Input",
            type="input",
            description="Text input field",
            props={"value": "string", "onChange": "function"},
            styling={"border": "1px solid #ccc"},
            behavior="Focus highlights border",
            accessibility="Label association required",
        )
        result = spec.to_dict()

        assert result["name"] == "Input"
        assert result["type"] == "input"
        assert result["description"] == "Text input field"
        assert result["props"] == {"value": "string", "onChange": "function"}
        assert result["styling"] == {"border": "1px solid #ccc"}
        assert result["behavior"] == "Focus highlights border"
        assert result["accessibility"] == "Label association required"

    def test_from_dict_full(self):
        """Test ComponentSpec creation from dict with all fields."""
        data = {
            "name": "Card",
            "type": "card",
            "description": "Content container",
            "props": {"title": "string", "children": "ReactNode"},
            "styling": {"shadow": "0 2px 4px rgba(0,0,0,0.1)"},
            "behavior": "Hover lifts slightly",
            "accessibility": "Semantic region",
        }
        spec = ComponentSpec.from_dict(data)

        assert spec.name == "Card"
        assert spec.type == "card"
        assert spec.props["title"] == "string"
        assert spec.styling["shadow"] == "0 2px 4px rgba(0,0,0,0.1)"

    def test_from_dict_missing_optional(self):
        """Test ComponentSpec handles missing optional fields."""
        data = {
            "name": "Label",
            "type": "text",
            "description": "Static text label",
        }
        spec = ComponentSpec.from_dict(data)

        assert spec.name == "Label"
        assert spec.props == {}
        assert spec.styling == {}
        assert spec.behavior == ""
        assert spec.accessibility == ""

    def test_roundtrip_serialization(self):
        """Test to_dict and from_dict roundtrip."""
        original = ComponentSpec(
            name="Modal",
            type="modal",
            description="Dialog overlay",
            props={"isOpen": "boolean", "onClose": "() => void"},
            styling={"z-index": "1000"},
            behavior="ESC key closes",
            accessibility="Focus trap when open",
        )
        data = original.to_dict()
        restored = ComponentSpec.from_dict(data)

        assert restored.name == original.name
        assert restored.type == original.type
        assert restored.props == original.props
        assert restored.styling == original.styling
        assert restored.behavior == original.behavior
        assert restored.accessibility == original.accessibility


class TestDesignSpec:
    """Tests for DesignSpec dataclass."""

    @pytest.fixture
    def sample_components(self):
        """Sample component specs for testing."""
        return [
            ComponentSpec(
                name="LoginForm",
                type="form",
                description="Main login form container",
                props={"onSubmit": "(data: LoginData) => void"},
                styling={"padding": "2rem"},
                behavior="Validates on submit",
                accessibility="Form role with aria-label",
            ),
            ComponentSpec(
                name="EmailInput",
                type="input",
                description="Email address input",
                props={"value": "string", "onChange": "function"},
                styling={"width": "100%"},
                behavior="Email validation on blur",
                accessibility="Associated label required",
            ),
        ]

    @pytest.fixture
    def sample_design_spec(self, sample_components):
        """Sample DesignSpec for testing."""
        return DesignSpec(
            task_id="task-001",
            task_description="Create user login page",
            summary="Modern login form with email/password authentication",
            layout="Centered card layout, max-width 400px",
            color_palette={
                "primary": "#007bff",
                "secondary": "#6c757d",
                "error": "#dc3545",
            },
            typography={
                "heading": "Inter, 24px, 600",
                "body": "Inter, 14px, 400",
            },
            spacing={
                "sm": "8px",
                "md": "16px",
                "lg": "24px",
            },
            components=sample_components,
            implementation_notes="Use React Hook Form for validation",
            file_structure=[
                "src/components/Login/",
                "src/components/Login/LoginForm.tsx",
                "src/components/Login/LoginForm.test.tsx",
            ],
            dependencies=["react-hook-form@7.x", "@hookform/resolvers"],
            design_rationale="Minimalist design for better conversion",
        )

    def test_construction_minimal(self):
        """Test DesignSpec with required fields only."""
        spec = DesignSpec(
            task_id="task-min",
            task_description="Minimal task",
            summary="Minimal design",
        )
        assert spec.task_id == "task-min"
        assert spec.task_description == "Minimal task"
        assert spec.summary == "Minimal design"
        assert spec.layout == ""
        assert spec.color_palette == {}
        assert spec.components == []

    def test_construction_full(self, sample_design_spec):
        """Test DesignSpec with all fields."""
        spec = sample_design_spec
        assert spec.task_id == "task-001"
        assert spec.task_description == "Create user login page"
        assert spec.summary == "Modern login form with email/password authentication"
        assert spec.layout == "Centered card layout, max-width 400px"
        assert spec.color_palette["primary"] == "#007bff"
        assert spec.typography["heading"] == "Inter, 24px, 600"
        assert spec.spacing["md"] == "16px"
        assert len(spec.components) == 2
        assert spec.implementation_notes == "Use React Hook Form for validation"
        assert len(spec.file_structure) == 3
        assert len(spec.dependencies) == 2
        assert spec.design_rationale == "Minimalist design for better conversion"

    def test_to_dict(self, sample_design_spec):
        """Test DesignSpec serialization to dict."""
        result = sample_design_spec.to_dict()

        assert result["task_id"] == "task-001"
        assert result["task_description"] == "Create user login page"
        assert result["summary"] == "Modern login form with email/password authentication"
        assert result["layout"] == "Centered card layout, max-width 400px"
        assert result["color_palette"]["primary"] == "#007bff"
        assert result["typography"]["heading"] == "Inter, 24px, 600"
        assert result["spacing"]["lg"] == "24px"
        assert len(result["components"]) == 2
        assert result["components"][0]["name"] == "LoginForm"
        assert result["implementation_notes"] == "Use React Hook Form for validation"
        assert result["file_structure"][0] == "src/components/Login/"
        assert result["dependencies"][0] == "react-hook-form@7.x"
        assert result["design_rationale"] == "Minimalist design for better conversion"

    def test_from_dict_full(self):
        """Test DesignSpec.from_dict parses valid dict."""
        data = {
            "summary": "Dashboard with charts",
            "layout": "Grid layout, 3 columns",
            "color_palette": {"primary": "#4CAF50"},
            "typography": {"title": "Roboto, 18px"},
            "spacing": {"gap": "12px"},
            "components": [
                {
                    "name": "ChartCard",
                    "type": "card",
                    "description": "Chart container",
                    "props": {"data": "ChartData[]"},
                    "styling": {"border-radius": "8px"},
                    "behavior": "Tooltip on hover",
                    "accessibility": "ARIA live region for updates",
                }
            ],
            "implementation_notes": "Use Chart.js",
            "file_structure": ["src/dashboard/"],
            "dependencies": ["chart.js@4.x"],
            "design_rationale": "Data visualization best practices",
        }
        spec = DesignSpec.from_dict(data, "task-dash", "Create dashboard")

        assert spec.task_id == "task-dash"
        assert spec.task_description == "Create dashboard"
        assert spec.summary == "Dashboard with charts"
        assert spec.layout == "Grid layout, 3 columns"
        assert spec.color_palette["primary"] == "#4CAF50"
        assert len(spec.components) == 1
        assert spec.components[0].name == "ChartCard"
        assert spec.components[0].props["data"] == "ChartData[]"

    def test_from_dict_missing_optional(self):
        """Test DesignSpec.from_dict handles missing optional fields."""
        data = {
            "summary": "Simple page",
        }
        spec = DesignSpec.from_dict(data, "task-simple", "Simple task")

        assert spec.task_id == "task-simple"
        assert spec.summary == "Simple page"
        assert spec.layout == ""
        assert spec.color_palette == {}
        assert spec.typography == {}
        assert spec.spacing == {}
        assert spec.components == []
        assert spec.implementation_notes == ""
        assert spec.file_structure == []
        assert spec.dependencies == []
        assert spec.design_rationale == ""

    def test_from_dict_components_parsed(self):
        """Test components are parsed into ComponentSpec list."""
        data = {
            "summary": "Form with inputs",
            "components": [
                {"name": "Input1", "type": "input", "description": "First input"},
                {"name": "Input2", "type": "input", "description": "Second input"},
            ],
        }
        spec = DesignSpec.from_dict(data, "task-form", "Create form")

        assert len(spec.components) == 2
        assert all(isinstance(c, ComponentSpec) for c in spec.components)
        assert spec.components[0].name == "Input1"
        assert spec.components[1].name == "Input2"

    def test_to_markdown_includes_all_sections(self, sample_design_spec):
        """Test to_markdown includes all sections."""
        md = sample_design_spec.to_markdown()

        # Check header
        assert "# Design Specification: task-001" in md
        assert "**Task:** Create user login page" in md

        # Check summary
        assert "## Summary" in md
        assert "Modern login form with email/password authentication" in md

        # Check visual design
        assert "## Visual Design" in md
        assert "### Layout" in md
        assert "Centered card layout, max-width 400px" in md

        # Check color palette
        assert "### Color Palette" in md
        assert "| primary | `#007bff` |" in md

        # Check typography
        assert "### Typography" in md
        assert "| heading | Inter, 24px, 600 |" in md

        # Check spacing
        assert "### Spacing" in md
        assert "| md | `16px` |" in md

        # Check components
        assert "## Components" in md
        assert "### LoginForm" in md
        assert "**Type:** form" in md
        assert "### EmailInput" in md

        # Check implementation
        assert "## Implementation Guidance" in md
        assert "Use React Hook Form for validation" in md
        assert "### File Structure" in md
        assert "src/components/Login/" in md
        assert "### Dependencies" in md
        assert "- react-hook-form@7.x" in md

        # Check rationale
        assert "## Design Rationale" in md
        assert "Minimalist design for better conversion" in md

        # Check footer
        assert "*Generated by Design Agent*" in md

    def test_to_markdown_formats_tables_correctly(self, sample_design_spec):
        """Test to_markdown formats tables correctly."""
        md = sample_design_spec.to_markdown()

        # Color palette table
        assert "| Name | Value |" in md
        assert "|------|-------|" in md

        # Typography table
        assert "| Element | Specification |" in md
        assert "|---------|---------------|" in md

    def test_to_markdown_component_props_typescript(self, sample_design_spec):
        """Test component props are formatted as TypeScript."""
        md = sample_design_spec.to_markdown()

        assert "**Props:**" in md
        assert "```typescript" in md
        assert "onSubmit: (data: LoginData) => void;" in md

    def test_to_markdown_minimal(self):
        """Test to_markdown with minimal spec."""
        spec = DesignSpec(
            task_id="task-min",
            task_description="Minimal task",
            summary="Minimal design",
        )
        md = spec.to_markdown()

        assert "# Design Specification: task-min" in md
        assert "## Summary" in md
        assert "Minimal design" in md
        assert "## Visual Design" in md
        assert "## Implementation Guidance" in md
        # Should not have optional sections
        assert "### Color Palette" not in md
        assert "### Typography" not in md
        assert "## Components" not in md
        assert "## Design Rationale" not in md

    def test_save_creates_file(self, sample_design_spec, tmp_path):
        """Test save creates file with correct content."""
        output_path = sample_design_spec.save(tmp_path)

        assert output_path.exists()
        assert output_path.name == "task-001_design_specs.md"

        content = output_path.read_text()
        assert "# Design Specification: task-001" in content
        assert "Modern login form" in content

    def test_save_creates_directory(self, sample_design_spec, tmp_path):
        """Test save creates output directory if it doesn't exist."""
        nested_dir = tmp_path / "nested" / "output"
        output_path = sample_design_spec.save(nested_dir)

        assert nested_dir.exists()
        assert output_path.exists()

    def test_save_sanitizes_task_id(self, tmp_path):
        """Test save sanitizes task_id with path separators."""
        spec = DesignSpec(
            task_id="task/with/slashes",
            task_description="Task with slashes in ID",
            summary="Test sanitization",
        )
        output_path = spec.save(tmp_path)

        # Slashes should be replaced with underscores
        assert output_path.name == "task_with_slashes_design_specs.md"
        assert output_path.exists()

    def test_to_json(self, sample_design_spec):
        """Test to_json produces valid JSON."""
        json_str = sample_design_spec.to_json()
        data = json.loads(json_str)

        assert data["task_id"] == "task-001"
        assert len(data["components"]) == 2

    def test_roundtrip_serialization(self, sample_design_spec):
        """Test to_dict and from_dict roundtrip."""
        data = sample_design_spec.to_dict()
        restored = DesignSpec.from_dict(
            data,
            sample_design_spec.task_id,
            sample_design_spec.task_description,
        )

        assert restored.task_id == sample_design_spec.task_id
        assert restored.summary == sample_design_spec.summary
        assert restored.layout == sample_design_spec.layout
        assert restored.color_palette == sample_design_spec.color_palette
        assert len(restored.components) == len(sample_design_spec.components)
        assert restored.components[0].name == sample_design_spec.components[0].name


class TestDesignSpecEdgeCases:
    """Edge case tests for DesignSpec."""

    def test_empty_components_list(self):
        """Test handling of empty components list."""
        spec = DesignSpec(
            task_id="task-empty",
            task_description="No components",
            summary="Design without components",
            components=[],
        )
        md = spec.to_markdown()

        # Should not have Components section header without components
        assert "## Components" not in md

    def test_component_with_empty_optional_fields(self):
        """Test component with all optional fields empty."""
        comp = ComponentSpec(
            name="Simple",
            type="div",
            description="Simple container",
        )
        spec = DesignSpec(
            task_id="task-simple-comp",
            task_description="Simple component",
            summary="Minimal component",
            components=[comp],
        )
        md = spec.to_markdown()

        assert "### Simple" in md
        assert "**Type:** div" in md
        # Should not have optional sections
        assert "**Props:**" not in md
        assert "**Styling:**" not in md
        assert "**Behavior:**" not in md
        assert "**Accessibility:**" not in md

    def test_special_characters_in_content(self):
        """Test handling of special markdown characters."""
        spec = DesignSpec(
            task_id="task-special",
            task_description="Task with `code` and **bold**",
            summary="Summary with | pipes | in text",
            color_palette={"primary": "#007bff"},
        )
        md = spec.to_markdown()

        # Content should be preserved as-is
        assert "`code`" in md
        assert "**bold**" in md
        assert "| pipes |" in md

    def test_unicode_content(self):
        """Test handling of unicode characters."""
        spec = DesignSpec(
            task_id="task-unicode",
            task_description="Create login with icons",
            summary="Design with icons and emojis",
            layout="Layout with arrows and special chars",
        )
        md = spec.to_markdown()

        assert "Design with icons and emojis" in md
