# Auto-GSD

Autonomous multi-LLM orchestration layer for the GSD (Get Shit Done) system.

## Overview

Auto-GSD provides a Python-based orchestration layer that coordinates multiple LLM agents (Claude, Gemini) to autonomously execute planning-based workflows with feedback loops and human escalation capabilities.

## Installation

```bash
pip install -e .
```

For development:

```bash
pip install -e ".[dev]"
```

## Requirements

- Python >= 3.11
- pydantic >= 2.12
- pydantic-settings >= 2.0
- python-dotenv >= 1.0

## Configuration

Configuration can be set via environment variables (with `AUTO_GSD_` prefix) or a `config.json` file:

```bash
# Environment variables
export AUTO_GSD_DEBUG=true
export AUTO_GSD_LOG_LEVEL=DEBUG
export AUTO_GSD_CLI_TIMEOUT_SECONDS=600
```

## License

MIT
