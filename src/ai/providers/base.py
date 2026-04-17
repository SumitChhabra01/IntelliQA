"""Abstract AI provider contract.

Keeping this interface tiny and stable lets us:
    * Swap Claude for another model (GPT, Gemini, local) without touching services.
    * Mock it cheaply in unit tests.
    * Route between models in future phases without breaking callers.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from src.dsl.models import TestDSL


@dataclass(slots=True)
class StepPlan:
    """Intermediate output from Stage 2 (planner).

    Deliberately tiny -- we only pass forward what Stage 3 (codegen) needs,
    keeping the downstream prompt small.
    """

    page_objects: list[str] = field(default_factory=list)
    required_locator_modules: list[str] = field(default_factory=list)
    assertions: list[str] = field(default_factory=list)
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_objects": self.page_objects,
            "required_locator_modules": self.required_locator_modules,
            "assertions": self.assertions,
            "notes": self.notes,
        }


class IAIProvider(ABC):
    """Minimal, SOLID-friendly AI contract.

    Each method corresponds to ONE pipeline stage, so a provider is free to
    use a different model / temperature per stage (token optimisation).
    """

    name: str = "abstract"

    @abstractmethod
    def plan(self, dsl: TestDSL, *, locator_keys: list[str]) -> StepPlan:
        """Stage 2: produce a compact execution plan from DSL."""

    @abstractmethod
    def generate(
        self,
        dsl: TestDSL,
        plan: StepPlan,
        *,
        locator_snippet: dict[str, str],
        template_hints: str,
    ) -> str:
        """Stage 3: produce pytest-Playwright source code."""

    @abstractmethod
    def validate(self, code: str) -> list[str]:
        """Stage 4: return a list of issues (empty list = OK).

        Providers MAY short-circuit this stage and rely on deterministic
        validators. See `src.ai.validators.code_validator`.
        """
