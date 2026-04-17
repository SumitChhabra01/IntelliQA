"""JIRA integration (modular & replaceable).

`JiraClient` is the only type exposed. Everything else (auth, transport,
retry policy) is internal detail so the rest of the platform can depend on
a narrow, stable interface.
"""

from src.jira.client import JiraClient, JiraIssue

__all__ = ["JiraClient", "JiraIssue"]
