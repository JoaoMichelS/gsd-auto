"""Configuration management for Auto-GSD.

This module provides pydantic-settings based configuration that:
- Loads from environment variables (AUTO_GSD_ prefix)
- Optionally loads from config.json file
- Environment variables always take precedence over file config
- Uses lru_cache for singleton pattern
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Auto-GSD configuration settings.

    Settings are loaded from:
    1. Environment variables (AUTO_GSD_ prefix)
    2. .env file in current directory
    3. config.json file (optional)

    Priority: env vars > .env file > config.json defaults
    """

    model_config = SettingsConfigDict(
        env_prefix="AUTO_GSD_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Core settings
    debug: bool = Field(
        default=False,
        description="Enable debug mode for verbose logging",
    )
    log_level: str = Field(
        default="INFO",
        description="Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)",
    )

    # Timeout settings
    # CLI has no native timeout, we use subprocess timeout
    cli_timeout_seconds: int = Field(
        default=300,
        description="CLI subprocess timeout in seconds (default 5 minutes)",
        ge=1,
        le=3600,
    )
    api_timeout_seconds: int = Field(
        default=30,
        description="API call timeout in seconds",
        ge=1,
        le=300,
    )

    # Retry settings
    max_retries: int = Field(
        default=3,
        description="Maximum retry attempts for transient failures",
        ge=0,
        le=10,
    )
    retry_base_delay: float = Field(
        default=1.0,
        description="Base delay in seconds for exponential backoff",
        ge=0.1,
        le=60.0,
    )

    # Paths
    planning_dir: Path = Field(
        default=Path(".planning"),
        description="Planning directory path for state and context files",
    )
    gsd_path: Path | None = Field(
        default=None,
        description="Path to the JS GSD installation (auto-detected if not set)",
    )

    # GSD subprocess settings
    gsd_enabled: bool = Field(
        default=True,
        description="Enable JS GSD subprocess for coding tasks",
    )
    gsd_command: list[str] = Field(
        default=["node", "gsd.js"],
        description="Command to spawn the JS GSD subprocess",
    )
    gsd_timeout_seconds: int = Field(
        default=600,
        description="Timeout for GSD task execution (default 10 minutes)",
        ge=1,
        le=3600,
    )
    gsd_connect_timeout: float = Field(
        default=30.0,
        description="Timeout for GSD subprocess startup in seconds",
        ge=1.0,
        le=120.0,
    )
    gsd_fallback_to_claude: bool = Field(
        default=False,
        description="Fallback to Claude CLI if GSD fails",
    )

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        """Validate log level is a valid Python logging level."""
        valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper_v = v.upper()
        if upper_v not in valid_levels:
            raise ValueError(
                f"Invalid log level '{v}'. Must be one of: {', '.join(sorted(valid_levels))}"
            )
        return upper_v

    @classmethod
    def from_config_file(cls, path: Path | str = "config.json") -> Settings:
        """Load settings with config file override.

        Args:
            path: Path to config.json file. Defaults to config.json in current directory.

        Returns:
            Settings instance with config file values as defaults,
            overridden by environment variables.
        """
        path = Path(path)

        # Start with defaults from env vars
        env_settings = cls()

        if path.exists():
            with open(path, encoding="utf-8") as f:
                file_config = json.load(f)

            # Get only the explicitly set env values
            env_values = env_settings.model_dump(exclude_unset=True)

            # Merge: file config provides defaults, env vars override
            merged_config = {**file_config, **env_values}

            return cls(**merged_config)

        return env_settings

    def to_dict(self) -> dict[str, Any]:
        """Convert settings to dictionary for logging/debugging."""
        return self.model_dump(mode="json")


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance.

    This function uses lru_cache to ensure the same Settings instance
    is returned throughout the application lifecycle.

    Returns:
        Cached Settings instance loaded from env vars and config.json.
    """
    return Settings.from_config_file()


def clear_settings_cache() -> None:
    """Clear the settings cache.

    Call this function if you need to reload settings at runtime,
    for example after modifying environment variables in tests.
    """
    get_settings.cache_clear()
