"""Static, non-AI validation of generated test modules.

Running these checks *locally* before accepting model output prevents us
from persisting broken code even if the model misbehaves. Everything here
is cheap, deterministic, and unit-testable.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field


@dataclass(slots=True)
class ValidationResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def combined(self) -> list[str]:
        return [f"ERROR: {e}" for e in self.errors] + [f"WARN: {w}" for w in self.warnings]


_FORBIDDEN_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\btime\.sleep\("), "hard wait `time.sleep` detected"),
    (re.compile(r"\bpage\.wait_for_timeout\("), "hard wait `wait_for_timeout` detected"),
]

_REQUIRED_SUBSTRINGS = (
    "def test_",
)


class CodeValidator:
    """Combines AST parsing with lightweight text checks."""

    def validate(self, code: str) -> ValidationResult:
        errors: list[str] = []
        warnings: list[str] = []

        if not code.strip():
            return ValidationResult(ok=False, errors=["generated code is empty"])

        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            return ValidationResult(
                ok=False, errors=[f"SyntaxError: {exc.msg} at line {exc.lineno}"]
            )

        for required in _REQUIRED_SUBSTRINGS:
            if required not in code:
                errors.append(f"missing required token '{required}'")

        for pattern, message in _FORBIDDEN_PATTERNS:
            if pattern.search(code):
                warnings.append(message)

        if not _has_any_assertion(tree):
            errors.append("no assertion / expect_* call detected")

        if _count_functions_named_test(tree) == 0:
            errors.append("no pytest test function (name starts with 'test_') found")

        return ValidationResult(ok=not errors, errors=errors, warnings=warnings)


def _has_any_assertion(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            return True
        if isinstance(node, ast.Call):
            func = node.func
            name = ""
            if isinstance(func, ast.Attribute):
                name = func.attr
            elif isinstance(func, ast.Name):
                name = func.id
            if name.startswith("expect_") or name in {"expect"}:
                return True
    return False


def _count_functions_named_test(tree: ast.AST) -> int:
    return sum(
        1
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
    )
