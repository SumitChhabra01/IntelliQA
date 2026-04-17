"""Generator orchestrator -- the brain of the generation flow.

Flow (all stages deterministic except the optional AI stages):

    1. fetch JIRA   -> JiraIssue
    2. build DSL    -> TestDSL          (deterministic, cacheable)
    3. cache lookup -> short-circuit if unchanged
    4. deterministic template generation if DSL is fully primitive
    5. otherwise run AIPipelineService (plan -> generate -> validate)
    6. always run local CodeValidator before persisting
    7. write test file + cache metadata

Token-optimisation summary:
    * Stage 1 -> Stage 2 are 100% local.
    * Stage 3 may skip AI entirely (the ~80% case).
    * When AI IS used, prompts only receive the DSL + a SUBSET of locators.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.ai.cache.ai_cache import AICache
from src.ai.providers.base import IAIProvider
from src.ai.providers.factory import get_provider
from src.ai.services.pipeline import AIPipelineService
from src.ai.validators.code_validator import CodeValidator, ValidationResult
from src.config import Settings, get_settings
from src.core.errors import GenerationError
from src.core.helpers import safe_identifier, write_text_atomic
from src.core.logger import get_logger
from src.dsl.models import TestDSL
from src.dsl.transformer import JiraToDSL
from src.generator.template_engine import TemplateEngine
from src.jira.client import JiraClient


@dataclass(slots=True)
class GenerationReport:
    jira_key: str
    file: Path
    strategy: str               # "cache" | "template" | "ai"
    provider: str
    validation: ValidationResult


class GeneratorOrchestrator:
    def __init__(
        self,
        *,
        settings: Settings | None = None,
        jira_client: JiraClient | None = None,
        transformer: JiraToDSL | None = None,
        template_engine: TemplateEngine | None = None,
        provider: IAIProvider | None = None,
        pipeline: AIPipelineService | None = None,
        cache: AICache | None = None,
        validator: CodeValidator | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.log = get_logger(__name__)
        self.jira = jira_client or JiraClient(self.settings)
        self.transformer = transformer or JiraToDSL()
        self.templates = template_engine or TemplateEngine()
        self.provider = provider or get_provider(self.settings)
        self.pipeline = pipeline or AIPipelineService(self.provider)
        self.cache = cache or AICache(self.settings)
        self.validator = validator or CodeValidator()

    # ---------------------------------------------------------------- public
    def generate(self, jira_key: str) -> GenerationReport:
        self.log.info(f"[stage 1] fetch {jira_key}")
        issue = self.jira.get_issue(jira_key)

        self.log.info(f"[stage 2] build DSL {jira_key}")
        dsl = self.transformer.transform(issue)
        dsl_payload = dsl.model_dump(mode="json")

        cache_key = self.cache.compute_key(dsl_payload, self.provider.name)
        if (hit := self.cache.get(cache_key)) is not None:
            self.log.info(f"[stage 3] cache HIT for {jira_key} ({cache_key[:10]}...)")
            validation = self.validator.validate(hit.code)
            path = self._persist(jira_key, hit.code)
            return GenerationReport(jira_key, path, "cache", hit.provider, validation)

        if dsl.deterministic():
            self.log.info(f"[stage 3] deterministic template for {jira_key} (no AI call)")
            code = self.templates.render(dsl)
            validation = self.validator.validate(code)
            if not validation.ok:
                raise GenerationError(
                    f"Template output failed validation for {jira_key}: {validation.errors}"
                )
            path = self._persist(jira_key, code)
            self.cache.put(
                key=cache_key,
                jira_key=jira_key,
                dsl=dsl_payload,
                plan={},
                code=code,
                provider="template",
            )
            return GenerationReport(jira_key, path, "template", "template", validation)

        self.log.info(f"[stage 3] AI pipeline for {jira_key} (non-trivial DSL)")
        result = self.pipeline.run(dsl, template_hints=_pick_hint(dsl))

        code = result.code.strip() or self.templates.render(dsl)  # graceful fallback
        validation = self.validator.validate(code)
        if not validation.ok:
            raise GenerationError(
                f"Generated code failed validation for {jira_key}: {validation.errors}"
            )

        path = self._persist(jira_key, code)
        self.cache.put(
            key=cache_key,
            jira_key=jira_key,
            dsl=dsl_payload,
            plan=result.plan.to_dict(),
            code=code,
            provider=self.provider.name,
        )
        return GenerationReport(jira_key, path, "ai", self.provider.name, validation)

    def validate_only(self, jira_key: str) -> TestDSL:
        issue = self.jira.get_issue(jira_key)
        return self.transformer.transform(issue)

    # --------------------------------------------------------------- helpers
    def _persist(self, jira_key: str, code: str) -> Path:
        filename = f"test_{safe_identifier(jira_key)}.py"
        path = self.settings.generated_tests_dir / filename
        write_text_atomic(path, code)
        self.log.info(f"wrote {path.relative_to(self.settings.project_root)}")
        return path


def _pick_hint(dsl: TestDSL) -> str:
    """Pick a small flow hint to inject into the generator prompt."""
    tags = " ".join(dsl.tags).lower()
    hints_dir = Path(__file__).resolve().parents[1] / "ai" / "prompts"
    if "login" in tags:
        return (hints_dir / "login_flow.txt").read_text(encoding="utf-8")
    if any(x in tags for x in ("create", "update", "delete", "crud")):
        return (hints_dir / "crud_flow.txt").read_text(encoding="utf-8")
    return (hints_dir / "generic_flow.txt").read_text(encoding="utf-8")
