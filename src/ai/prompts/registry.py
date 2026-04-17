"""Filesystem-backed prompt registry.

Each stage / flow has its own small `.txt` file. We render with Jinja2 so
authors can add conditionals without changing code. Rendered prompts are
capped at `AI_MAX_TOKENS_PER_STAGE * 4` characters (≈ 4 chars/token) as a
final safety net against prompt bloat.
"""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from src.config import get_settings
from src.core.errors import AIProviderError


_PROMPTS_DIR = Path(__file__).resolve().parent


class PromptRegistry:
    def __init__(self, directory: Path | None = None) -> None:
        self._dir = directory or _PROMPTS_DIR
        self._env = Environment(
            loader=FileSystemLoader(str(self._dir)),
            autoescape=select_autoescape(enabled_extensions=()),
            undefined=StrictUndefined,
            keep_trailing_newline=True,
        )
        self._settings = get_settings()

    def render(self, name: str, **context: object) -> str:
        path = self._dir / f"{name}.txt"
        if not path.exists():
            raise AIProviderError(f"Prompt template '{name}.txt' not found in {self._dir}")

        template = self._env.get_template(f"{name}.txt")
        rendered = template.render(**context)
        return self._cap(rendered)

    def available(self) -> list[str]:
        return sorted(p.stem for p in self._dir.glob("*.txt"))

    def _cap(self, text: str) -> str:
        cap_chars = self._settings.ai_max_tokens_per_stage * 4
        if len(text) <= cap_chars:
            return text
        return text[: cap_chars - 30] + "\n... [prompt truncated]\n"
