"""Simple, durable JSON file cache keyed by DSL hash.

Design goals:
    * Deterministic key -> no duplicate AI calls for identical inputs.
    * Human-readable on disk so engineers can inspect / diff cache entries.
    * Atomic writes -- partial files never poison the cache.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config import Settings, get_settings
from src.core.errors import CacheError
from src.core.helpers import read_json, stable_hash, write_json
from src.core.logger import get_logger


@dataclass(slots=True)
class CacheEntry:
    key: str
    created_at: str
    jira_key: str
    dsl: dict[str, Any]
    plan: dict[str, Any]
    code: str
    provider: str


class AICache:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.log = get_logger(__name__)
        self.root: Path = self.settings.ai_cache_dir
        self.root.mkdir(parents=True, exist_ok=True)

    @property
    def enabled(self) -> bool:
        return self.settings.ai_cache_enabled

    def compute_key(self, dsl_payload: dict[str, Any], provider_name: str) -> str:
        return stable_hash({"dsl": dsl_payload, "provider": provider_name})

    def get(self, key: str) -> CacheEntry | None:
        if not self.enabled:
            return None
        path = self._path(key)
        if not path.exists():
            return None
        try:
            data = read_json(path)
            return CacheEntry(**data)
        except Exception as exc:  # noqa: BLE001
            raise CacheError(f"Failed to read cache entry {key}: {exc}") from exc

    def put(
        self,
        *,
        key: str,
        jira_key: str,
        dsl: dict[str, Any],
        plan: dict[str, Any],
        code: str,
        provider: str,
    ) -> CacheEntry:
        entry = CacheEntry(
            key=key,
            created_at=datetime.now(timezone.utc).isoformat(),
            jira_key=jira_key,
            dsl=dsl,
            plan=plan,
            code=code,
            provider=provider,
        )
        if not self.enabled:
            return entry
        try:
            write_json(self._path(key), asdict(entry))
            self.log.info(f"cached {jira_key} -> {key[:10]}...")
        except Exception as exc:  # noqa: BLE001
            raise CacheError(f"Failed to write cache entry {key}: {exc}") from exc
        return entry

    def clear(self) -> int:
        removed = 0
        for p in self.root.glob("*.json"):
            p.unlink(missing_ok=True)
            removed += 1
        self.log.info(f"cache cleared ({removed} entries)")
        return removed

    def _path(self, key: str) -> Path:
        return self.root / f"{key}.json"
