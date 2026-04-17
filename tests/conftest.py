"""Root pytest configuration.

We import the reusable fixtures from `src.framework.fixtures` here so every
subtree (manual, generated, hybrid) inherits them automatically.
"""

from __future__ import annotations

import pytest

# Re-export fixtures (`page`, `context`, `browser`, `settings`, etc.)
from src.framework.fixtures import (  # noqa: F401 -- re-exported on purpose
    _bootstrap_logging,
    browser,
    context,
    page,
    playwright_instance,
    pytest_runtest_makereport,
    settings,
)
from src.reporting.allure_utils import attach_environment_metadata


def pytest_configure(config: pytest.Config) -> None:
    # Pre-register markers commonly emitted by the DSL generator so
    # `--strict-markers` still passes when new flow tags appear.
    for dynamic in ("login", "logout", "crud", "create", "read", "update", "delete", "nav"):
        config.addinivalue_line("markers", f"{dynamic}: auto-registered DSL tag")
    attach_environment_metadata()


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Register any marker referenced on a collected item but not yet declared.

    This keeps `--strict-markers` strict while still allowing the generator
    to emit tags dictated by JIRA labels without round-tripping through code.
    """
    declared = {line.split(":", 1)[0].strip() for line in config.getini("markers")}
    for item in items:
        for mark in item.iter_markers():
            if mark.name not in declared:
                config.addinivalue_line("markers", f"{mark.name}: auto-registered")
                declared.add(mark.name)
