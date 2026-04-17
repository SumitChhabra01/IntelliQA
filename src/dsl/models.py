"""Pydantic models defining the IntelliQA Test DSL.

The DSL is intentionally small (≈6 primitive actions) -- enough to cover
90% of UI flows deterministically, while leaving an `AI_EXTENDED` escape
hatch for genuinely complex behaviour that justifies an LLM call.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StepAction(str, Enum):
    NAVIGATE = "navigate"
    FILL = "fill"
    CLICK = "click"
    SELECT = "select"
    ASSERT_VISIBLE = "assert_visible"
    ASSERT_TEXT = "assert_text"
    ASSERT_URL = "assert_url"
    AI_EXTENDED = "ai_extended"  # marker: this step needs AI-generated code


class DSLStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: StepAction
    # Canonical registry key (e.g. 'login.username') or a URL for NAVIGATE.
    target: str = ""
    value: str = ""
    description: str = ""
    params: dict[str, Any] = Field(default_factory=dict)

    def is_deterministic(self) -> bool:
        return self.action is not StepAction.AI_EXTENDED


class TestDSL(BaseModel):
    """Structured, deterministic representation of a single test case."""

    model_config = ConfigDict(extra="forbid")

    jira_key: str
    title: str
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    steps: list[DSLStep] = Field(default_factory=list)
    # Top-level locator modules the generator should have visibility into.
    locator_modules: list[str] = Field(default_factory=list)

    def deterministic(self) -> bool:
        """True if every step can be generated without any AI assistance."""
        return all(s.is_deterministic() for s in self.steps)

    def markers(self) -> list[str]:
        base = {"generated"}
        base.update(t.lower() for t in self.tags)
        return sorted(base)
