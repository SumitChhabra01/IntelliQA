"""AI pipeline service -- orchestrates the multi-stage generation flow.

This service is a *thin* coordinator. It owns NO business logic itself; it
simply:
    1. Asks the provider for a plan.
    2. Asks the provider for code (passing only minimal context).
    3. Validates the code deterministically.

The generator orchestrator (see `src.generator.orchestrator`) decides WHEN
to invoke this service (e.g. skip it when the DSL is fully deterministic).
"""

from __future__ import annotations

from dataclasses import dataclass

from src.ai.providers.base import IAIProvider, StepPlan
from src.ai.validators.code_validator import CodeValidator, ValidationResult
from src.core.logger import get_logger
from src.dsl.models import TestDSL
from src.locators.registry import LocatorRegistry, get_registry


@dataclass(slots=True)
class PipelineResult:
    plan: StepPlan
    code: str
    validation: ValidationResult


class AIPipelineService:
    def __init__(
        self,
        provider: IAIProvider,
        *,
        registry: LocatorRegistry | None = None,
        validator: CodeValidator | None = None,
    ) -> None:
        self.provider = provider
        self.registry = registry or get_registry()
        self.validator = validator or CodeValidator()
        self.log = get_logger(__name__)

    def run(self, dsl: TestDSL, *, template_hints: str = "") -> PipelineResult:
        locator_keys = [
            k for k in self.registry.keys()
            if any(k.startswith(f"{m}.") for m in dsl.locator_modules)
        ] or self.registry.keys()[:20]

        self.log.info(f"[stage 2] plan {dsl.jira_key}")
        plan = self.provider.plan(dsl, locator_keys=locator_keys)

        self.log.info(f"[stage 3] generate {dsl.jira_key}")
        locator_snippet = self.registry.subset(plan.required_locator_modules or dsl.locator_modules)
        code = self.provider.generate(
            dsl,
            plan,
            locator_snippet=locator_snippet,
            template_hints=template_hints,
        )

        self.log.info(f"[stage 4] validate {dsl.jira_key}")
        validation = self.validator.validate(code) if code else ValidationResult(
            ok=False, errors=["provider returned empty code"]
        )

        return PipelineResult(plan=plan, code=code, validation=validation)
