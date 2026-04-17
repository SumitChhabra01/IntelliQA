"""Locator registry with dotted-path keys and parameterisable selectors.

Design notes
------------
* The registry is a nested dict keyed by `module.sub.element`.
* Each leaf is either a plain string selector or a list of fallback
  selectors (for Phase 2 self-healing -- Phase 1 uses the first one).
* Values may contain `{placeholder}` tokens, resolved via `.format(**params)`.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from src.core.errors import LocatorNotFoundError


# ---------------------------------------------------------------------------
# Registry source -- one canonical dict. In Phase 2 this may be loaded from
# YAML/JSON or synced from a design-system catalogue. The *shape* stays the
# same so callers never change.
# ---------------------------------------------------------------------------
_LOCATORS: dict[str, Any] = {
    "login": {
        "username": "input[name='username']",
        "password": "input[name='password']",
        "submit": "button[type='submit']",
        "error_banner": "[data-testid='login-error']",
    },
    "nav": {
        "user_menu": "[data-testid='user-menu']",
        "logout": "[data-testid='logout']",
        "link_by_text": "a:has-text('{text}')",
    },
    "dashboard": {
        "welcome": "[data-testid='welcome-banner']",
        "card_by_title": "[data-testid='card'] >> text='{title}'",
    },
    "common": {
        "button_by_text": "button:has-text('{text}')",
        "input_by_label": "label:has-text('{label}') >> xpath=following::input[1]",
        "toast": "[role='alert']",
    },
}


class LocatorRegistry:
    """Resolves dotted keys to Playwright selectors."""

    def __init__(self, source: dict[str, Any] | None = None) -> None:
        self._source = source if source is not None else _LOCATORS

    def resolve(self, key: str, **params: Any) -> str:
        parts = key.split(".")
        node: Any = self._source
        for part in parts:
            if not isinstance(node, dict) or part not in node:
                raise LocatorNotFoundError(
                    f"Locator key '{key}' not found in registry"
                )
            node = node[part]

        if isinstance(node, list):
            if not node:
                raise LocatorNotFoundError(f"Locator key '{key}' has empty fallback list")
            node = node[0]  # Phase 1: pick primary; fallback chain is Phase 2.

        if not isinstance(node, str):
            raise LocatorNotFoundError(
                f"Locator key '{key}' did not resolve to a string selector"
            )

        try:
            return node.format(**params) if params else node
        except KeyError as exc:
            raise LocatorNotFoundError(
                f"Missing parameter {exc} for locator '{key}'"
            ) from exc

    def keys(self) -> list[str]:
        """Flat list of dotted keys -- useful for prompt context-pruning."""
        result: list[str] = []

        def _walk(prefix: str, node: Any) -> None:
            if isinstance(node, dict):
                for k, v in node.items():
                    _walk(f"{prefix}.{k}" if prefix else k, v)
            else:
                result.append(prefix)

        _walk("", self._source)
        return sorted(result)

    def subset(self, modules: list[str]) -> dict[str, str]:
        """Return a flat {key: selector} map restricted to given top-level modules.

        Used by the AI generator to send ONLY relevant locators (token saver).
        """
        flat: dict[str, str] = {}
        for mod in modules:
            node = self._source.get(mod)
            if not isinstance(node, dict):
                continue
            for k in self.keys():
                if k.startswith(f"{mod}."):
                    flat[k] = self.resolve(k) if "{" not in self._raw(k) else self._raw(k)
        return flat

    def _raw(self, key: str) -> str:
        node: Any = self._source
        for part in key.split("."):
            node = node[part]
        if isinstance(node, list):
            node = node[0]
        return node  # type: ignore[return-value]


@lru_cache(maxsize=1)
def get_registry() -> LocatorRegistry:
    return LocatorRegistry()
