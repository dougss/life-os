"""Shared tool utilities."""
from __future__ import annotations

import functools
import logging
from typing import Any, Callable

logger = logging.getLogger(__name__)


def safe_tool_call(func: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap async tool to always return str, even on error."""

    @functools.wraps(func)
    async def wrapper(*args: Any, **kwargs: Any) -> str:
        try:
            return await func(*args, **kwargs)
        except Exception as exc:
            logger.exception("Tool '%s' failed", func.__name__)
            return f"Erro ao executar {func.__name__}: {type(exc).__name__} -- {exc}"

    return wrapper
