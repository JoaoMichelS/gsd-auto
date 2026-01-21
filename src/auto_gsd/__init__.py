"""Auto-GSD: Autonomous multi-LLM orchestration for the GSD system.

This package provides a Python orchestration layer that wraps the existing
JS-based GSD (Get Shit Done) system, transforming it from a human-assisted
CLI into an autonomous multi-agent system.

Key features:
- Multi-LLM coordination (Claude for coding/QA, Gemini for design)
- Task routing based on task classification
- Autonomous execution with quality gates
- Human escalation when genuinely stuck
"""

__version__ = "0.1.0"
