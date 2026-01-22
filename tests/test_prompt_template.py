"""Tests for prompt template system."""
import pytest

from auto_gsd.prompt_template import PromptLibrary, PromptTemplate


class TestPromptTemplate:
    """Tests for PromptTemplate class."""

    def test_create_minimal(self):
        """Template creates with minimal args."""
        template = PromptTemplate(name="test", template="Hello")
        assert template.name == "test"
        assert template.template == "Hello"
        assert template.required_vars == []
        assert template.description == ""

    def test_create_with_all_fields(self):
        """Template creates with all fields."""
        template = PromptTemplate(
            name="greet",
            template="Hello $name",
            required_vars=["name"],
            description="A greeting template",
        )
        assert template.name == "greet"
        assert template.required_vars == ["name"]
        assert template.description == "A greeting template"

    def test_render_simple(self):
        """Template renders simple variable."""
        template = PromptTemplate(
            name="test",
            template="Hello $name",
            required_vars=["name"],
        )
        result = template.render(name="World")
        assert result == "Hello World"

    def test_render_multiple_vars(self):
        """Template renders multiple variables."""
        template = PromptTemplate(
            name="test",
            template="$greeting $name!",
            required_vars=["greeting", "name"],
        )
        result = template.render(greeting="Hi", name="Claude")
        assert result == "Hi Claude!"

    def test_render_braced_variable(self):
        """Template renders braced variable syntax."""
        template = PromptTemplate(
            name="test",
            template="Hello ${name}World",
            required_vars=["name"],
        )
        result = template.render(name=" ")
        assert result == "Hello  World"

    def test_render_missing_required_raises(self):
        """Template raises on missing required variable."""
        template = PromptTemplate(
            name="test",
            template="Hello $name",
            required_vars=["name"],
        )
        with pytest.raises(ValueError, match="Missing required variables"):
            template.render()

    def test_render_missing_multiple_required_raises(self):
        """Template raises listing all missing variables."""
        template = PromptTemplate(
            name="test",
            template="$a $b $c",
            required_vars=["a", "b", "c"],
        )
        with pytest.raises(ValueError) as exc_info:
            template.render(a="A")
        assert "b" in str(exc_info.value)
        assert "c" in str(exc_info.value)

    def test_render_extra_vars_ignored(self):
        """Template ignores extra variables."""
        template = PromptTemplate(
            name="test",
            template="Hello $name",
            required_vars=["name"],
        )
        result = template.render(name="World", extra="ignored", another="also_ignored")
        assert result == "Hello World"

    def test_render_optional_var_missing(self):
        """Template handles missing optional variable with safe_substitute."""
        template = PromptTemplate(
            name="test",
            template="Hello $name, $greeting",
            required_vars=["name"],  # greeting is optional
        )
        result = template.render(name="World")
        # safe_substitute leaves unmatched vars as-is
        assert "Hello World" in result
        assert "$greeting" in result

    def test_render_preserves_newlines(self):
        """Template preserves newlines in output."""
        template = PromptTemplate(
            name="test",
            template="Line 1: $a\nLine 2: $b\nLine 3: $c",
            required_vars=["a", "b", "c"],
        )
        result = template.render(a="A", b="B", c="C")
        assert result == "Line 1: A\nLine 2: B\nLine 3: C"

    def test_render_with_special_chars(self):
        """Template handles special characters in values."""
        template = PromptTemplate(
            name="test",
            template="Input: $text",
            required_vars=["text"],
        )
        # Test with JSON-like content
        result = template.render(text='{"key": "value"}')
        assert result == 'Input: {"key": "value"}'

    def test_render_with_dollar_sign_in_value(self):
        """Template handles dollar signs in variable values."""
        template = PromptTemplate(
            name="test",
            template="Price: $price",
            required_vars=["price"],
        )
        result = template.render(price="$100")
        assert result == "Price: $100"

    def test_to_dict(self):
        """Template serializes to dict."""
        template = PromptTemplate(
            name="test",
            template="Hello $name",
            required_vars=["name"],
            description="A test",
        )
        d = template.to_dict()
        assert d["name"] == "test"
        assert d["template"] == "Hello $name"
        assert d["required_vars"] == ["name"]
        assert d["description"] == "A test"

    def test_from_dict(self):
        """Template deserializes from dict."""
        d = {
            "name": "test",
            "template": "Hello $name",
            "required_vars": ["name"],
            "description": "A test",
        }
        template = PromptTemplate.from_dict(d)
        assert template.name == "test"
        assert template.template == "Hello $name"
        assert template.required_vars == ["name"]
        assert template.description == "A test"

    def test_from_dict_handles_missing_optional_fields(self):
        """Template handles missing optional fields in dict."""
        d = {
            "name": "test",
            "template": "Hello",
        }
        template = PromptTemplate.from_dict(d)
        assert template.required_vars == []
        assert template.description == ""

    def test_to_dict_from_dict_roundtrip(self):
        """Template survives serialization roundtrip."""
        original = PromptTemplate(
            name="test",
            template="Hello $name",
            required_vars=["name"],
            description="A test template",
        )
        d = original.to_dict()
        restored = PromptTemplate.from_dict(d)
        assert restored.name == original.name
        assert restored.template == original.template
        assert restored.required_vars == original.required_vars
        assert restored.description == original.description

    def test_render_empty_template(self):
        """Template renders empty template."""
        template = PromptTemplate(name="empty", template="")
        result = template.render()
        assert result == ""

    def test_render_no_variables(self):
        """Template renders template with no variables."""
        template = PromptTemplate(
            name="static",
            template="This is a static prompt with no variables.",
        )
        result = template.render()
        assert result == "This is a static prompt with no variables."


class TestPromptLibrary:
    """Tests for PromptLibrary class."""

    def test_create_empty_library(self):
        """Library creates empty."""
        library = PromptLibrary()
        assert len(library) == 0
        assert library.list_templates() == []

    def test_add_and_get(self):
        """Library stores and retrieves templates."""
        library = PromptLibrary()
        template = PromptTemplate(name="greet", template="Hello $name")
        library.add(template)
        assert library.get("greet") == template

    def test_add_multiple(self):
        """Library stores multiple templates."""
        library = PromptLibrary()
        library.add(PromptTemplate(name="a", template="A"))
        library.add(PromptTemplate(name="b", template="B"))
        library.add(PromptTemplate(name="c", template="C"))
        assert len(library) == 3

    def test_add_replaces_existing(self):
        """Adding template with same name replaces existing."""
        library = PromptLibrary()
        library.add(PromptTemplate(name="greet", template="Hello"))
        library.add(PromptTemplate(name="greet", template="Hi"))
        assert library.get("greet").template == "Hi"

    def test_get_missing_raises(self):
        """Library raises on missing template."""
        library = PromptLibrary()
        with pytest.raises(KeyError, match="Template not found"):
            library.get("nonexistent")

    def test_render_by_name(self):
        """Library renders template by name."""
        library = PromptLibrary()
        library.add(PromptTemplate(
            name="greet",
            template="Hello $name",
            required_vars=["name"],
        ))
        result = library.render("greet", name="World")
        assert result == "Hello World"

    def test_render_missing_template_raises(self):
        """Library render raises on missing template."""
        library = PromptLibrary()
        with pytest.raises(KeyError, match="Template not found"):
            library.render("nonexistent", name="World")

    def test_render_missing_variable_raises(self):
        """Library render raises on missing required variable."""
        library = PromptLibrary()
        library.add(PromptTemplate(
            name="greet",
            template="Hello $name",
            required_vars=["name"],
        ))
        with pytest.raises(ValueError, match="Missing required variables"):
            library.render("greet")

    def test_list_templates(self):
        """Library lists all template names."""
        library = PromptLibrary()
        library.add(PromptTemplate(name="a", template="A"))
        library.add(PromptTemplate(name="b", template="B"))
        names = library.list_templates()
        assert "a" in names
        assert "b" in names
        assert len(names) == 2

    def test_list_templates_empty(self):
        """Library lists empty for new library."""
        library = PromptLibrary()
        assert library.list_templates() == []

    def test_contains(self):
        """Library supports 'in' operator."""
        library = PromptLibrary()
        library.add(PromptTemplate(name="greet", template="Hello"))
        assert "greet" in library
        assert "nonexistent" not in library

    def test_len(self):
        """Library supports len()."""
        library = PromptLibrary()
        assert len(library) == 0
        library.add(PromptTemplate(name="a", template="A"))
        assert len(library) == 1
        library.add(PromptTemplate(name="b", template="B"))
        assert len(library) == 2


class TestPromptTemplateEdgeCases:
    """Edge case tests for prompt templates."""

    def test_template_with_many_variables(self):
        """Template handles many variables."""
        template = PromptTemplate(
            name="many",
            template="$a $b $c $d $e $f $g $h $i $j",
            required_vars=["a", "b", "c", "d", "e", "f", "g", "h", "i", "j"],
        )
        result = template.render(
            a="1", b="2", c="3", d="4", e="5",
            f="6", g="7", h="8", i="9", j="10",
        )
        assert result == "1 2 3 4 5 6 7 8 9 10"

    def test_template_long_text(self):
        """Template handles long text."""
        long_text = "x" * 10000
        template = PromptTemplate(
            name="long",
            template="Start: $content :End",
            required_vars=["content"],
        )
        result = template.render(content=long_text)
        assert result.startswith("Start: ")
        assert result.endswith(" :End")
        assert len(result) == 10000 + 12  # "Start: " (7) + long_text + " :End" (5)

    def test_template_unicode(self):
        """Template handles unicode characters."""
        template = PromptTemplate(
            name="unicode",
            template="Message: $msg",
            required_vars=["msg"],
        )
        result = template.render(msg="Hello World!")
        assert result == "Message: Hello World!"

    def test_template_multiline_value(self):
        """Template handles multiline values."""
        template = PromptTemplate(
            name="multiline",
            template="Code:\n$code",
            required_vars=["code"],
        )
        code = "def hello():\n    print('Hello')\n    return True"
        result = template.render(code=code)
        assert "def hello():" in result
        assert "print('Hello')" in result
