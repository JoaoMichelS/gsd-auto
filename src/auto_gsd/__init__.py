"""Auto-GSD: Autonomous multi-LLM orchestration for the GSD system.

This package provides a Python orchestration layer that wraps the existing
JS-based GSD (Get Shit Done) system, transforming it from a human-assisted
CLI into an autonomous multi-agent system.

Quick Start:
    from auto_gsd import AutoGSD

    async def main():
        gsd = AutoGSD()
        result = await gsd.run("Add dark mode toggle")
        print(result)

CLI Usage:
    python -m auto_gsd.runner --task "Add dark mode toggle"
"""

__version__ = "1.0.0"

# Essential imports for quick use
from .config import get_settings, clear_settings_cache
from .logging import get_logger
from .context import get_correlation_id, set_correlation_id
from .exceptions import AutoGSDError, TransientError, PermanentError

# Main runner - the primary entry point
from .runner import AutoGSD, AutoGSDConfig

__all__ = [
    "__version__",
    # Config
    "get_settings",
    "clear_settings_cache",
    # Logging
    "get_logger",
    "get_correlation_id",
    "set_correlation_id",
    # Exceptions
    "AutoGSDError",
    "TransientError",
    "PermanentError",
    # Runner (main entry point)
    "AutoGSD",
    "AutoGSDConfig",
]

# For advanced usage, import directly from submodules:
# from auto_gsd.orchestrator import Orchestrator, Task
# from auto_gsd.router import TaskRouter, TaskCategory
# from auto_gsd.qa_agent import QAAgent, QAVerdict
# from auto_gsd.design_agent import DesignAgent
# from auto_gsd.sandbox import DockerSandbox
