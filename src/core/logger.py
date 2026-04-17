"""Structured logging built on `loguru`.

- One stdout sink (pretty, coloured) for developer UX.
- One rotating file sink in `output/logs/intelliqa.log` for CI forensics.
- Optional JSON mode (`LOG_JSON=true`) for ingestion by ELK / Loki.
"""

from __future__ import annotations

import sys
from typing import Any

from loguru import logger as _loguru_logger

from src.config import get_settings


_CONFIGURED = False


def init_logging() -> None:
    """Configure sinks once per process. Idempotent."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    settings = get_settings()
    _loguru_logger.remove()

    console_format = (
        "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
        "<level>{level: <8}</level> | "
        "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
        "<level>{message}</level>"
    )

    if settings.log_json:
        _loguru_logger.add(
            sys.stdout,
            level=settings.log_level,
            serialize=True,
            backtrace=False,
            diagnose=False,
        )
    else:
        _loguru_logger.add(
            sys.stdout,
            level=settings.log_level,
            format=console_format,
            colorize=True,
            backtrace=False,
            diagnose=False,
        )

    _loguru_logger.add(
        settings.logs_dir / "intelliqa.log",
        level=settings.log_level,
        rotation="10 MB",
        retention=10,
        compression="zip",
        enqueue=True,
        backtrace=True,
        diagnose=False,
    )
    _CONFIGURED = True


def get_logger(name: str) -> Any:
    """Return a logger bound to `name`.

    Using a `bind` ensures `{name}` appears in every log record, making grep
    across subsystems trivial (e.g. `name=src.ai.services`).
    """
    init_logging()
    return _loguru_logger.bind(name=name)
