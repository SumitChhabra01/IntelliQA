"""Centralised locator registry.

Locators are kept out of test code so that:
  * UI changes are localised to one file per module/page.
  * AI-generated tests reference stable registry keys, not brittle selectors.
  * Future phases can add fallback chains / self-healing without touching tests.
"""

from src.locators.registry import LocatorRegistry, get_registry

__all__ = ["LocatorRegistry", "get_registry"]
