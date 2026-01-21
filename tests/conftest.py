"""Pytest configuration and fixtures for Auto-GSD tests."""
import os
import pytest
from pathlib import Path
import json


@pytest.fixture
def clean_env(monkeypatch):
    """Remove all AUTO_GSD_ env vars for clean test state."""
    for key in list(os.environ.keys()):
        if key.startswith("AUTO_GSD_"):
            monkeypatch.delenv(key)
    yield


@pytest.fixture
def temp_config_file(tmp_path):
    """Create a temporary config.json file."""
    config_path = tmp_path / "config.json"

    def _create_config(content: dict):
        config_path.write_text(json.dumps(content))
        return config_path

    return _create_config


@pytest.fixture
def capture_logs(capfd):
    """Capture and parse JSON log output."""
    from auto_gsd.logging import setup_logging

    setup_logging("DEBUG")

    def _get_logs():
        _, stderr = capfd.readouterr()
        logs = []
        for line in stderr.strip().split("\n"):
            if line:
                logs.append(json.loads(line))
        return logs

    return _get_logs
