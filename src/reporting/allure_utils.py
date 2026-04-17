"""Helpers to enrich Allure reports with environment + categories metadata.

Called once per test session from `tests/conftest.py`.
"""

from __future__ import annotations

import platform
import sys

from src.config import get_settings
from src.core.logger import get_logger


def attach_environment_metadata() -> None:
    """Write `environment.properties` + `categories.json` into the Allure dir."""
    settings = get_settings()
    log = get_logger(__name__)

    env_file = settings.allure_results_dir / "environment.properties"
    categories_file = settings.allure_results_dir / "categories.json"
    settings.allure_results_dir.mkdir(parents=True, exist_ok=True)

    env_lines = [
        f"Platform={platform.system()} {platform.release()}",
        f"Python={sys.version.split()[0]}",
        f"Browser={settings.browser}",
        f"Headless={settings.headless}",
        f"BaseURL={settings.base_url}",
        f"AIProvider={settings.ai_provider}",
        f"CacheEnabled={settings.ai_cache_enabled}",
    ]
    env_file.write_text("\n".join(env_lines), encoding="utf-8")

    categories_file.write_text(
        """[
  {"name": "Assertion failures", "matchedStatuses": ["failed"], "messageRegex": ".*Expected.*"},
  {"name": "Timeouts",           "matchedStatuses": ["broken"], "messageRegex": ".*Timeout.*"},
  {"name": "Locator not found",  "matchedStatuses": ["broken"], "messageRegex": ".*LocatorNotFound.*"}
]
""",
        encoding="utf-8",
    )
    log.info(f"Allure metadata written to {settings.allure_results_dir}")
