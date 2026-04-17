"""Small, dependency-free utilities used across subsystems."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any


_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9]+")


def stable_hash(payload: Any) -> str:
    """Deterministic SHA-256 of any JSON-serialisable payload.

    Used as the cache key for AI generation so that identical DSLs never
    hit the model twice.
    """
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def safe_identifier(raw: str) -> str:
    """Return a filesystem/Python-safe identifier, e.g. RTM-101 -> RTM_101."""
    cleaned = _SAFE_ID_RE.sub("_", raw).strip("_")
    if not cleaned:
        return "unnamed"
    if cleaned[0].isdigit():
        cleaned = f"_{cleaned}"
    return cleaned


def write_text_atomic(path: Path, content: str) -> None:
    """Atomic write: write-to-tmp then rename, so partial files never appear."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    write_text_atomic(path, json.dumps(data, indent=2, sort_keys=True, default=str))


def truncate(text: str, max_chars: int) -> str:
    """Bounded-size truncation with visible marker -- used to cap prompt size."""
    if len(text) <= max_chars:
        return text
    head = text[: max_chars - 20]
    return f"{head}\n... [truncated]"
