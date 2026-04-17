"""Thin, typed REST client for Atlassian JIRA Cloud.

Implements only what Phase 1 needs:
    * health_check()
    * get_issue(key)
    * get_issues(keys)

If JIRA is not configured we still allow local development by returning a
synthesised "stub" issue, clearly flagged, so the rest of the pipeline can
be exercised end-to-end without network access.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import requests
from requests.auth import HTTPBasicAuth

from src.config import Settings, get_settings
from src.core.errors import JiraClientError
from src.core.logger import get_logger


@dataclass(slots=True)
class JiraIssue:
    """Minimal, transport-agnostic representation of a JIRA ticket.

    We deliberately do NOT leak raw JIRA JSON beyond this module so that the
    DSL layer can be tested with synthetic issues and future providers (e.g.
    Azure DevOps) can satisfy the same shape.
    """

    key: str
    summary: str
    description: str
    labels: list[str]
    issue_type: str
    status: str
    acceptance_criteria: str = ""
    steps: list[str] | None = None
    raw: dict[str, Any] | None = None


class JiraClient:
    """REST client targeted at Atlassian Cloud `/rest/api/3`."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.log = get_logger(__name__)
        self._session = requests.Session()
        if self.settings.jira_is_configured():
            self._session.auth = HTTPBasicAuth(
                self.settings.jira_email,
                self.settings.jira_api_token.get_secret_value(),
            )
            self._session.headers.update({"Accept": "application/json"})

    # -------------------- public API --------------------
    def health_check(self) -> bool:
        if not self.settings.jira_is_configured():
            self.log.warning("JIRA not configured -- running in stub mode")
            return False
        try:
            resp = self._session.get(f"{self._base()}/myself", timeout=10)
            resp.raise_for_status()
            return True
        except requests.RequestException as exc:
            raise JiraClientError(f"JIRA health-check failed: {exc}") from exc

    def get_issue(self, key: str) -> JiraIssue:
        if not self.settings.jira_is_configured():
            return self._stub_issue(key)
        try:
            resp = self._session.get(f"{self._base()}/issue/{key}", timeout=15)
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise JiraClientError(f"Failed to fetch {key}: {exc}") from exc

        return self._to_issue(resp.json())

    def get_issues(self, keys: list[str]) -> list[JiraIssue]:
        return [self.get_issue(k) for k in keys]

    # -------------------- helpers --------------------
    def _base(self) -> str:
        return f"{self.settings.jira_base_url.rstrip('/')}/rest/api/3"

    def _to_issue(self, payload: dict[str, Any]) -> JiraIssue:
        fields = payload.get("fields", {})
        desc = _adf_to_text(fields.get("description"))
        ac = _extract_acceptance_criteria(desc)
        steps = _extract_steps(desc)

        return JiraIssue(
            key=payload.get("key", ""),
            summary=fields.get("summary", ""),
            description=desc,
            labels=list(fields.get("labels", []) or []),
            issue_type=(fields.get("issuetype") or {}).get("name", "Task"),
            status=(fields.get("status") or {}).get("name", "Unknown"),
            acceptance_criteria=ac,
            steps=steps,
            raw=payload,
        )

    def _stub_issue(self, key: str) -> JiraIssue:
        """Return a deterministic, well-formed stub issue for offline dev."""
        self.log.info(f"[stub-mode] returning synthesised issue for {key}")
        return JiraIssue(
            key=key,
            summary=f"[STUB] Successful login smoke for {key}",
            description=(
                "As a registered user I want to log in so that I can access the dashboard."
            ),
            labels=["smoke", "login"],
            issue_type="Test",
            status="To Do",
            acceptance_criteria=(
                "Given a valid user\n"
                "When they submit valid credentials\n"
                "Then they see the dashboard welcome banner"
            ),
            steps=[
                "Navigate to /login",
                "Fill username with 'demo_user'",
                "Fill password with 'demo_pass'",
                "Click submit",
                "Assert welcome banner is visible",
                "Assert url contains '/dashboard'",
            ],
            raw=None,
        )


# ---------------------------------------------------------------------------
# Helpers for Atlassian Document Format (ADF) -> plain text.
# Phase 1 supports the common subset; richer parsing can live in Phase 2.
# ---------------------------------------------------------------------------
def _adf_to_text(node: Any) -> str:
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "\n".join(_adf_to_text(n) for n in node)
    if isinstance(node, dict):
        if node.get("type") == "text":
            return node.get("text", "")
        if "content" in node:
            joined = "\n".join(_adf_to_text(c) for c in node["content"])
            if node.get("type") in {"paragraph", "heading", "listItem"}:
                return joined + "\n"
            return joined
    return ""


def _extract_acceptance_criteria(description: str) -> str:
    marker = "acceptance criteria"
    lower = description.lower()
    idx = lower.find(marker)
    return description[idx + len(marker) :].strip(":\n ") if idx >= 0 else ""


def _extract_steps(description: str) -> list[str]:
    """Heuristic: any line starting with a number or a dash becomes a step."""
    steps: list[str] = []
    for line in description.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped[:2] in {"- ", "* "} or (stripped[0].isdigit() and "." in stripped[:3]):
            steps.append(stripped.lstrip("-*0123456789. ").strip())
    return steps
