---
phase: 07-gemini-design
plan: 03
subsystem: design-handoff
tags: [design-spec, coder-agent, handoff, prompt-template, llm-04]

dependency_graph:
  requires: ["07-01", "07-02"]
  provides: ["design-to-coder-handoff", "coder-prompt-formatting"]
  affects: ["orchestrator-integration", "coder-agent-workflow"]

tech_stack:
  added: []
  patterns: ["string.Template for safe prompt formatting", "handoff validation pattern"]

key_files:
  created:
    - src/auto_gsd/design_handoff.py
    - tests/test_design_handoff.py
  modified: []

decisions:
  - id: "use-string-template"
    decision: "Use string.Template for coder prompt"
    rationale: "Safe substitution without code execution risk, consistent with prompt_template.py"
  - id: "task-id-sanitization"
    decision: "Sanitize task_id by replacing / and \\ with _"
    rationale: "Filesystem safety, consistent with design_spec.py save() method"
  - id: "warn-on-empty-spec"
    decision: "Emit warning on empty spec but proceed"
    rationale: "Allow workflow to continue while alerting developer to potential issue"

metrics:
  tasks_completed: 2
  tasks_total: 2
  tests_passing: 38
  duration: "~2 minutes"
  completed: "2026-01-22"
---

# Phase 7 Plan 3: Design Handoff Summary

**One-liner:** Design-to-Coder handoff utilities with spec loading and structured coder prompts for LLM-04.

## Tasks Completed

| Task | Name | Commit | Key Files |
|------|------|--------|-----------|
| 1 | Create DesignHandoff with spec loading and prompt formatting | 153feb9 | design_handoff.py (272 lines) |
| 2 | Add comprehensive tests for design handoff | 70a2bf9 | test_design_handoff.py (572 lines) |

## Implementation Details

### design_handoff.py (272 lines)

Created design-to-coder handoff utilities:

1. **CODER_WITH_DESIGN_PROMPT constant (string.Template)**
   - Takes: design_spec_content, task_description
   - Instructs Coder to follow design specification exactly
   - Emphasizes: exact colors, typography, spacing
   - Requires: implement all accessibility requirements
   - Follow file structure recommendation
   - Install required dependencies first

2. **load_design_spec(spec_path: Path) -> str**
   - Read design_specs.md file content
   - Raise FileNotFoundError with helpful message if missing
   - Return content string

3. **DesignHandoff class**
   - `__init__(design_dir: Path)`: Store and validate design directory
   - `find_spec(task_id: str) -> Path | None`: Find spec file for task_id
   - `load_spec(task_id: str) -> str`: Load spec content with warnings on empty
   - `has_spec(task_id: str) -> bool`: Check if spec exists
   - `format_coder_prompt(task_id: str, task_description: str) -> str`: Format complete prompt
   - `list_specs() -> list[str]`: List all task_ids with specs

4. **format_coder_prompt(design_spec_content: str, task_description: str) -> str**
   - Standalone function for prompt formatting
   - Uses CODER_WITH_DESIGN_PROMPT template

### test_design_handoff.py (572 lines)

Comprehensive test suite with 38 tests:

- **load_design_spec tests (4)**: File loading, missing files, error messages
- **DesignHandoff.__init__ tests (3)**: Valid directory, non-existent, file path
- **DesignHandoff.find_spec tests (4)**: Existing specs, missing specs, path sanitization
- **DesignHandoff.load_spec tests (4)**: Content loading, missing specs, empty spec warnings
- **DesignHandoff.has_spec tests (2)**: Existence checks
- **DesignHandoff.format_coder_prompt tests (5)**: Prompt formatting with design content
- **DesignHandoff.list_specs tests (4)**: Listing, filtering, sorting
- **format_coder_prompt function tests (4)**: Multiline content, special characters
- **CODER_WITH_DESIGN_PROMPT template tests (8)**: All required sections verified

## Decisions Made

| Decision | Rationale |
|----------|-----------|
| Use string.Template for coder prompt | Safe substitution without code execution risk, consistent with prompt_template.py |
| Sanitize task_id with / and \\ to _ | Filesystem safety, consistent with design_spec.py save() method |
| Warn on empty spec but proceed | Allow workflow to continue while alerting developer to potential issue |

## Key Patterns

1. **Handoff validation pattern**: Check `has_spec()` before attempting handoff
2. **Task ID sanitization**: Consistent with design_spec.py for safe filenames
3. **string.Template**: Safe variable substitution for LLM prompts

## Verification Results

All verification checks passed:

- [x] `python3 -m pytest tests/test_design_handoff.py -v` passes all tests (38/38)
- [x] `python3 -c "from auto_gsd.design_handoff import DesignHandoff"` imports without error
- [x] DesignHandoff.format_coder_prompt produces prompt with design content
- [x] Coder prompt template includes all required instructions (colors, typography, spacing, accessibility, file structure, dependencies)

## Requirements Satisfied

- **LLM-04**: Coder Agent follows design_specs.md
  - DesignHandoff loads design specifications
  - CODER_WITH_DESIGN_PROMPT instructs Coder to follow spec exactly
  - Handoff validation ensures spec exists before coding starts

## Deviations from Plan

None - plan executed exactly as written.

## Next Phase Readiness

Design handoff is ready for integration:

1. **Orchestrator can use DesignHandoff** to check for specs and format prompts
2. **Coder Agent receives structured prompts** with design context
3. **Design Agent -> Coder Agent pipeline** is complete (07-01 + 07-02 + 07-03)

Integration points:
- Orchestrator DESIGNING state uses DesignAgent (07-02)
- Orchestrator CODING state uses DesignHandoff (07-03)
- Both share task_id for spec file naming

---
*Summary generated: 2026-01-22*
