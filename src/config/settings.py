"""Strongly-typed settings loaded from environment / .env.

All subsystems (framework, jira, ai, generator, reporting) read settings
from a single cached instance to guarantee one source of truth and to keep
secrets out of code.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Central, immutable application settings.

    Fields are grouped by concern. Secret-like values use `SecretStr` so they
    are never accidentally logged or serialized.
    """

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---- Application under test ----
    base_url: str = Field(default="https://example.com", alias="BASE_URL")
    headless: bool = Field(default=True, alias="HEADLESS")
    browser: Literal["chromium", "firefox", "webkit"] = Field(
        default="chromium", alias="BROWSER"
    )
    viewport_width: int = Field(default=1440, alias="VIEWPORT_WIDTH")
    viewport_height: int = Field(default=900, alias="VIEWPORT_HEIGHT")
    default_timeout_ms: int = Field(default=15_000, alias="DEFAULT_TIMEOUT_MS")
    navigation_timeout_ms: int = Field(default=30_000, alias="NAVIGATION_TIMEOUT_MS")

    # ---- JIRA ----
    jira_base_url: str = Field(default="", alias="JIRA_BASE_URL")
    jira_email: str = Field(default="", alias="JIRA_EMAIL")
    jira_api_token: SecretStr = Field(default=SecretStr(""), alias="JIRA_API_TOKEN")
    jira_project_key: str = Field(default="RTM", alias="JIRA_PROJECT_KEY")

    # ---- AI provider ----
    ai_provider: Literal["claude", "mock"] = Field(default="mock", alias="AI_PROVIDER")
    claude_api_key: SecretStr = Field(default=SecretStr(""), alias="CLAUDE_API_KEY")
    claude_model: str = Field(
        default="claude-3-5-sonnet-latest", alias="CLAUDE_MODEL"
    )
    ai_max_tokens_per_stage: int = Field(default=2000, alias="AI_MAX_TOKENS_PER_STAGE")
    ai_temperature: float = Field(default=0.2, alias="AI_TEMPERATURE")

    # ---- Caching ----
    ai_cache_enabled: bool = Field(default=True, alias="AI_CACHE_ENABLED")
    ai_cache_dir: Path = Field(
        default=PROJECT_ROOT / "output" / "cache", alias="AI_CACHE_DIR"
    )

    # ---- Logging ----
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        default="INFO", alias="LOG_LEVEL"
    )
    log_json: bool = Field(default=False, alias="LOG_JSON")

    # ---- Reporting ----
    allure_results_dir: Path = Field(
        default=PROJECT_ROOT / "output" / "allure-results",
        alias="ALLURE_RESULTS_DIR",
    )

    # ---- Derived paths (constants) ----
    @property
    def project_root(self) -> Path:
        return PROJECT_ROOT

    @property
    def logs_dir(self) -> Path:
        return PROJECT_ROOT / "output" / "logs"

    @property
    def generated_tests_dir(self) -> Path:
        return PROJECT_ROOT / "tests" / "generated"

    @property
    def manual_tests_dir(self) -> Path:
        return PROJECT_ROOT / "tests" / "manual"

    @property
    def hybrid_tests_dir(self) -> Path:
        return PROJECT_ROOT / "tests" / "hybrid"

    @field_validator("ai_cache_dir", "allure_results_dir", mode="before")
    @classmethod
    def _coerce_path(cls, value: object) -> Path:
        if isinstance(value, Path):
            return value
        if isinstance(value, str):
            p = Path(value)
            return p if p.is_absolute() else PROJECT_ROOT / p
        raise TypeError(f"Expected str or Path, got {type(value).__name__}")

    def jira_is_configured(self) -> bool:
        return bool(
            self.jira_base_url
            and self.jira_email
            and self.jira_api_token.get_secret_value()
        )

    def claude_is_configured(self) -> bool:
        return bool(self.claude_api_key.get_secret_value())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide cached settings instance."""
    settings = Settings()
    settings.ai_cache_dir.mkdir(parents=True, exist_ok=True)
    settings.allure_results_dir.mkdir(parents=True, exist_ok=True)
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    return settings
