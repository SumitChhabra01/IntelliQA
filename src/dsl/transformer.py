"""JIRA -> DSL transformer.

This module converts free-form JIRA text into a structured `TestDSL` using
*deterministic heuristics*, not an LLM. Determinism matters because:

1. Identical JIRA always produces identical DSL -> identical cache key.
2. The LLM (if used at all) consumes this DSL instead of raw JIRA,
   so prompts stay short and focused.
3. Unit-tests can cover the transformer without any network.
"""

from __future__ import annotations

import re

from src.core.errors import DSLValidationError
from src.core.logger import get_logger
from src.dsl.models import DSLStep, StepAction, TestDSL
from src.jira.client import JiraIssue


# ---- Keyword -> action mapping (ordered: longer/more-specific first) ------
_ACTION_PATTERNS: list[tuple[re.Pattern[str], StepAction]] = [
    (re.compile(r"\b(navigate|go to|open|visit)\b", re.I), StepAction.NAVIGATE),
    (re.compile(r"\b(fill|enter|type)\b", re.I), StepAction.FILL),
    (re.compile(r"\b(click|press|tap|submit)\b", re.I), StepAction.CLICK),
    (re.compile(r"\b(select|choose)\b", re.I), StepAction.SELECT),
    (re.compile(r"\b(url|redirected to)\b.*\bcontain", re.I), StepAction.ASSERT_URL),
    (re.compile(r"\b(see|should see|displays?)\b.*\btext\b", re.I), StepAction.ASSERT_TEXT),
    (re.compile(r"\b(assert|verify|expect|should see|is visible)\b", re.I), StepAction.ASSERT_VISIBLE),
]

# Heuristics for pulling values/targets from a sentence like:
#   "Fill username with 'demo_user'"
#   "Click submit"
#   "Navigate to /login"
_QUOTED_RE = re.compile(r"['\"]([^'\"]+)['\"]")
_URL_RE = re.compile(r"(https?://\S+|/[A-Za-z0-9_\-/]*)")


class JiraToDSL:
    """Pure function-style transformer (no hidden state)."""

    def __init__(self) -> None:
        self.log = get_logger(__name__)

    def transform(self, issue: JiraIssue) -> TestDSL:
        if not issue.key:
            raise DSLValidationError("JIRA issue has no key")

        raw_steps = issue.steps or self._fallback_steps(issue)
        if not raw_steps:
            raise DSLValidationError(
                f"{issue.key} has no actionable steps in description or AC"
            )

        dsl_steps: list[DSLStep] = []
        for line in raw_steps:
            step = self._parse_step(line)
            if step is not None:
                dsl_steps.append(step)

        if not dsl_steps:
            raise DSLValidationError(
                f"{issue.key}: no step lines matched the DSL grammar"
            )

        tags = sorted({*(l.lower() for l in issue.labels), *_infer_tags(issue)})
        modules = _infer_locator_modules(dsl_steps)

        dsl = TestDSL(
            jira_key=issue.key,
            title=issue.summary or f"Test for {issue.key}",
            description=issue.description,
            tags=tags,
            steps=dsl_steps,
            locator_modules=modules,
        )
        self.log.info(
            f"{issue.key}: built DSL with {len(dsl.steps)} steps "
            f"(deterministic={dsl.deterministic()}, tags={dsl.tags})"
        )
        return dsl

    # -------------------- internals --------------------
    def _parse_step(self, line: str) -> DSLStep | None:
        text = line.strip()
        if not text:
            return None

        action = _detect_action(text)
        if action is None:
            # Flag as AI_EXTENDED so the generator knows to enrich this step.
            return DSLStep(
                action=StepAction.AI_EXTENDED,
                description=text,
            )

        if action is StepAction.NAVIGATE:
            url_match = _URL_RE.search(text)
            return DSLStep(
                action=action,
                target=url_match.group(1) if url_match else "/",
                description=text,
            )

        if action in {StepAction.FILL, StepAction.SELECT}:
            target = _infer_registry_key(text)
            value = _first_quoted(text) or ""
            return DSLStep(action=action, target=target, value=value, description=text)

        if action is StepAction.CLICK:
            target = _infer_registry_key(text)
            return DSLStep(action=action, target=target, description=text)

        if action is StepAction.ASSERT_URL:
            value = _first_quoted(text) or (_URL_RE.search(text) or [""])[0]
            return DSLStep(action=action, value=value, description=text)

        if action is StepAction.ASSERT_TEXT:
            target = _infer_registry_key(text)
            value = _first_quoted(text) or ""
            return DSLStep(action=action, target=target, value=value, description=text)

        if action is StepAction.ASSERT_VISIBLE:
            target = _infer_registry_key(text)
            return DSLStep(action=action, target=target, description=text)

        return DSLStep(action=StepAction.AI_EXTENDED, description=text)

    def _fallback_steps(self, issue: JiraIssue) -> list[str]:
        text = f"{issue.description}\n{issue.acceptance_criteria}"
        return [line.strip() for line in text.splitlines() if line.strip()]


# ---- module-level helpers --------------------------------------------------
def _detect_action(text: str) -> StepAction | None:
    for pattern, action in _ACTION_PATTERNS:
        if pattern.search(text):
            return action
    return None


def _first_quoted(text: str) -> str | None:
    m = _QUOTED_RE.search(text)
    return m.group(1) if m else None


# Ordered: more specific phrases first so "welcome banner" wins over "banner".
_KEY_HINTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"welcome banner|dashboard", re.I), "dashboard.welcome"),
    (re.compile(r"user menu", re.I), "nav.user_menu"),
    (re.compile(r"logout", re.I), "nav.logout"),
    (re.compile(r"username|user name|email", re.I), "login.username"),
    (re.compile(r"password", re.I), "login.password"),
    (re.compile(r"submit|log ?in|sign ?in", re.I), "login.submit"),
    (re.compile(r"error", re.I), "login.error_banner"),
    (re.compile(r"toast|alert", re.I), "common.toast"),
]


def _infer_registry_key(text: str) -> str:
    for pattern, key in _KEY_HINTS:
        if pattern.search(text):
            return key
    quoted = _first_quoted(text)
    if quoted:
        return "common.button_by_text"
    return "common.button_by_text"


def _infer_locator_modules(steps: list[DSLStep]) -> list[str]:
    mods: set[str] = set()
    for s in steps:
        if s.target and "." in s.target:
            mods.add(s.target.split(".", 1)[0])
    return sorted(mods)


def _infer_tags(issue: JiraIssue) -> list[str]:
    inferred: set[str] = set()
    summary = (issue.summary or "").lower()
    if "smoke" in summary or "smoke" in " ".join(issue.labels).lower():
        inferred.add("smoke")
    if "regression" in summary:
        inferred.add("regression")
    if "login" in summary:
        inferred.add("login")
    return sorted(inferred)
