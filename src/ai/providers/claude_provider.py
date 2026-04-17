"""Claude (Anthropic) provider.

Uses small, stage-specific prompts loaded from `src/ai/prompts/` via
`PromptRegistry`. If the `anthropic` SDK or API key is missing we raise a
clear `AIProviderError` -- the factory will fall back to `MockProvider`.
"""

from __future__ import annotations

import json
from typing import Any

from src.ai.prompts.registry import PromptRegistry
from src.ai.providers.base import IAIProvider, StepPlan
from src.config import Settings, get_settings
from src.core.errors import AIProviderError
from src.core.helpers import truncate
from src.core.logger import get_logger
from src.dsl.models import TestDSL


class ClaudeProvider(IAIProvider):
    name = "claude"

    def __init__(
        self,
        settings: Settings | None = None,
        prompts: PromptRegistry | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.prompts = prompts or PromptRegistry()
        self.log = get_logger(__name__)

        if not self.settings.claude_is_configured():
            raise AIProviderError("CLAUDE_API_KEY is not set")

        try:
            import anthropic  # noqa: WPS433 -- lazy import, optional dep
        except ImportError as exc:
            raise AIProviderError(
                "anthropic SDK not installed. Run `pip install anthropic`."
            ) from exc

        self._client = anthropic.Anthropic(
            api_key=self.settings.claude_api_key.get_secret_value()
        )
        self._model = self.settings.claude_model

    # ------------------------------------------------------------------ Stage 2
    def plan(self, dsl: TestDSL, *, locator_keys: list[str]) -> StepPlan:
        prompt = self.prompts.render(
            "planner",
            title=dsl.title,
            jira_key=dsl.jira_key,
            tags=", ".join(dsl.tags),
            steps="\n".join(f"- {s.action.value}: {s.description}" for s in dsl.steps),
            locator_keys="\n".join(locator_keys[:80]),  # bounded
        )
        raw = self._complete(prompt, stage="plan")
        return _parse_plan(raw)

    # ------------------------------------------------------------------ Stage 3
    def generate(
        self,
        dsl: TestDSL,
        plan: StepPlan,
        *,
        locator_snippet: dict[str, str],
        template_hints: str,
    ) -> str:
        prompt = self.prompts.render(
            "generator",
            jira_key=dsl.jira_key,
            title=dsl.title,
            dsl_json=truncate(dsl.model_dump_json(indent=2), 3500),
            plan_json=truncate(json.dumps(plan.to_dict(), indent=2), 1500),
            locators=truncate(json.dumps(locator_snippet, indent=2), 1500),
            templates=truncate(template_hints, 2000),
        )
        return self._complete(prompt, stage="generate")

    # ------------------------------------------------------------------ Stage 4
    def validate(self, code: str) -> list[str]:
        prompt = self.prompts.render("validator", code=truncate(code, 4000))
        raw = self._complete(prompt, stage="validate")
        return [line.strip(" -*") for line in raw.splitlines() if line.strip()]

    # ------------------------------------------------------------------ internals
    def _complete(self, prompt: str, *, stage: str) -> str:
        self.log.info(f"[claude:{stage}] request ({len(prompt)} chars)")
        try:
            response: Any = self._client.messages.create(
                model=self._model,
                max_tokens=self.settings.ai_max_tokens_per_stage,
                temperature=self.settings.ai_temperature,
                messages=[{"role": "user", "content": prompt}],
            )
        except Exception as exc:  # noqa: BLE001 -- SDK raises heterogeneous types.
            raise AIProviderError(f"Claude call failed at stage '{stage}': {exc}") from exc

        parts = getattr(response, "content", None) or []
        texts = [
            getattr(p, "text", "") for p in parts if getattr(p, "type", "") == "text"
        ]
        return "".join(texts).strip()


def _parse_plan(raw: str) -> StepPlan:
    """Accepts JSON or a best-effort fallback so malformed output is non-fatal."""
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.lower().startswith("json"):
            raw = raw[4:]
    try:
        data = json.loads(raw)
        return StepPlan(
            page_objects=list(data.get("page_objects", [])),
            required_locator_modules=list(data.get("required_locator_modules", [])),
            assertions=list(data.get("assertions", [])),
            notes=str(data.get("notes", "")),
        )
    except json.JSONDecodeError:
        return StepPlan(notes=f"Unparseable plan; raw={raw[:200]}")
