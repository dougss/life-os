"""Shared tool utilities."""
from __future__ import annotations

import functools
import logging
from datetime import date, datetime
from typing import Any, Callable

logger = logging.getLogger(__name__)


def parse_datetime(value: str | None) -> datetime | None:
    """Convert an ISO 8601 string to a datetime object for asyncpg compatibility."""
    if value is None:
        return None
    return datetime.fromisoformat(value)


def parse_date(value: str | None) -> date | None:
    """Convert a YYYY-MM-DD string to a date object for asyncpg compatibility."""
    if value is None:
        return None
    return date.fromisoformat(value)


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
