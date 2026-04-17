"""Deterministic template-based test generator.

If every DSL step maps to a primitive action (no AI_EXTENDED), we generate
the test module *without calling the LLM*. This is the main token saver:
for ~80% of everyday login / CRUD / nav tests, AI usage drops to zero.
"""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from src.dsl.models import DSLStep, StepAction, TestDSL


_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


class TemplateEngine:
    def __init__(self, directory: Path | None = None) -> None:
        self._env = Environment(
            loader=FileSystemLoader(str(directory or _TEMPLATES_DIR)),
            autoescape=select_autoescape(enabled_extensions=()),
            undefined=StrictUndefined,
            keep_trailing_newline=True,
        )
        self._env.filters["py_str"] = _py_str
        self._env.filters["step_call"] = _step_call

    def render(self, dsl: TestDSL) -> str:
        template = self._env.get_template("pytest_test.py.j2")
        return template.render(
            dsl=dsl,
            steps=dsl.steps,
            jira_key=dsl.jira_key,
            function_name=_function_name(dsl.jira_key),
            title=dsl.title,
            markers=dsl.markers(),
        )


def _function_name(jira_key: str) -> str:
    return "test_" + jira_key.lower().replace("-", "_")


def _py_str(value: str) -> str:
    """Quote any string as a safe Python literal."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _step_call(step: DSLStep) -> str:
    """Translate a single DSL step into a BasePage method call."""
    if step.action is StepAction.NAVIGATE:
        return f"page_obj.goto({_py_str(step.target or '/')})"
    if step.action is StepAction.FILL:
        return f"page_obj.fill({_py_str(step.target)}, {_py_str(step.value)})"
    if step.action is StepAction.CLICK:
        if step.target == "common.button_by_text":
            text = step.value or step.description
            return (
                f"page_obj.click({_py_str(step.target)}, "
                f"text={_py_str(text)})"
            )
        return f"page_obj.click({_py_str(step.target)})"
    if step.action is StepAction.SELECT:
        return f"page_obj.select({_py_str(step.target)}, {_py_str(step.value)})"
    if step.action is StepAction.ASSERT_VISIBLE:
        return f"page_obj.expect_visible({_py_str(step.target)})"
    if step.action is StepAction.ASSERT_TEXT:
        return (
            f"page_obj.expect_text({_py_str(step.target)}, "
            f"{_py_str(step.value)})"
        )
    if step.action is StepAction.ASSERT_URL:
        return f"page_obj.expect_url_contains({_py_str(step.value)})"
    # AI_EXTENDED reaches the template only when the orchestrator chose to
    # keep the step as a TODO placeholder for a human reviewer.
    return (
        f"# TODO(intelliqa): AI-extended step needs human review -- "
        f"{step.description!r}\n    pass"
    )
