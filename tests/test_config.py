"""Tests for auto_gsd.config module."""
import os
import pytest
from pathlib import Path

from auto_gsd.config import Settings, get_settings


class TestSettings:
    """Test Settings class."""

    def test_default_values(self, clean_env):
        """Settings have sensible defaults."""
        settings = Settings()

        assert settings.debug is False
        assert settings.log_level == "INFO"
        assert settings.cli_timeout_seconds == 300
        assert settings.api_timeout_seconds == 30
        assert settings.planning_dir == Path(".planning")

    def test_env_var_loading(self, clean_env, monkeypatch):
        """Settings load from AUTO_GSD_ prefixed env vars."""
        monkeypatch.setenv("AUTO_GSD_DEBUG", "true")
        monkeypatch.setenv("AUTO_GSD_LOG_LEVEL", "DEBUG")
        monkeypatch.setenv("AUTO_GSD_CLI_TIMEOUT_SECONDS", "600")

        settings = Settings()

        assert settings.debug is True
        assert settings.log_level == "DEBUG"
        assert settings.cli_timeout_seconds == 600

    def test_config_file_loading(self, clean_env, temp_config_file):
        """Settings load from config.json file."""
        config_path = temp_config_file({
            "debug": True,
            "log_level": "WARNING",
            "cli_timeout_seconds": 120,
        })

        settings = Settings.from_config_file(config_path)

        assert settings.debug is True
        assert settings.log_level == "WARNING"
        assert settings.cli_timeout_seconds == 120

    def test_env_vars_override_config_file(self, clean_env, monkeypatch, temp_config_file):
        """Env vars take precedence over config file values."""
        config_path = temp_config_file({
            "debug": False,
            "log_level": "ERROR",
        })
        monkeypatch.setenv("AUTO_GSD_DEBUG", "true")

        settings = Settings.from_config_file(config_path)

        # Env var overrides file
        assert settings.debug is True
        # File value used when no env var
        assert settings.log_level == "ERROR"

    def test_missing_config_file_uses_defaults(self, clean_env, tmp_path):
        """Missing config file falls back to defaults."""
        nonexistent = tmp_path / "nonexistent.json"

        settings = Settings.from_config_file(nonexistent)

        assert settings.debug is False
        assert settings.cli_timeout_seconds == 300

    def test_invalid_type_raises_error(self, clean_env, monkeypatch):
        """Invalid env var types raise validation error."""
        monkeypatch.setenv("AUTO_GSD_CLI_TIMEOUT_SECONDS", "not-a-number")

        with pytest.raises(Exception):  # pydantic ValidationError
            Settings()


class TestGetSettings:
    """Test get_settings singleton."""

    def test_returns_settings_instance(self, clean_env):
        """get_settings returns Settings instance."""
        # Clear cache
        get_settings.cache_clear()

        settings = get_settings()

        assert isinstance(settings, Settings)

    def test_caches_instance(self, clean_env):
        """get_settings returns same instance on repeated calls."""
        get_settings.cache_clear()

        first = get_settings()
        second = get_settings()

        assert first is second


class TestTimeoutDefaults:
    """Test timeout configuration for CLI operations."""

    def test_cli_timeout_default_300s(self, clean_env):
        """CLI timeout defaults to 300 seconds (5 minutes)."""
        settings = Settings()
        assert settings.cli_timeout_seconds == 300

    def test_api_timeout_default_30s(self, clean_env):
        """API timeout defaults to 30 seconds."""
        settings = Settings()
        assert settings.api_timeout_seconds == 30

    def test_timeout_documented_in_env_example(self):
        """Timeout settings documented in .env.example."""
        env_example = Path(".env.example")
        if env_example.exists():
            content = env_example.read_text()
            assert "CLI_TIMEOUT_SECONDS" in content
            assert "300" in content


class TestLogLevelValidation:
    """Test log level validation."""

    def test_valid_log_levels(self, clean_env, monkeypatch):
        """Valid log levels are accepted."""
        for level in ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]:
            monkeypatch.setenv("AUTO_GSD_LOG_LEVEL", level)
            settings = Settings()
            assert settings.log_level == level

    def test_case_insensitive_log_level(self, clean_env, monkeypatch):
        """Log levels are case insensitive."""
        monkeypatch.setenv("AUTO_GSD_LOG_LEVEL", "debug")
        settings = Settings()
        assert settings.log_level == "DEBUG"

    def test_invalid_log_level_raises(self, clean_env, monkeypatch):
        """Invalid log level raises validation error."""
        monkeypatch.setenv("AUTO_GSD_LOG_LEVEL", "INVALID")
        with pytest.raises(ValueError, match="Invalid log level"):
            Settings()


class TestRetrySettings:
    """Test retry configuration."""

    def test_max_retries_default(self, clean_env):
        """Max retries defaults to 3."""
        settings = Settings()
        assert settings.max_retries == 3

    def test_retry_base_delay_default(self, clean_env):
        """Retry base delay defaults to 1.0 seconds."""
        settings = Settings()
        assert settings.retry_base_delay == 1.0

    def test_max_retries_configurable(self, clean_env, monkeypatch):
        """Max retries is configurable via env var."""
        monkeypatch.setenv("AUTO_GSD_MAX_RETRIES", "5")
        settings = Settings()
        assert settings.max_retries == 5
