"""Read-only asyncpg connection pool for the finAI database (Supabase PostgreSQL on port 5433)."""
from __future__ import annotations

import logging

import asyncpg

logger = logging.getLogger(__name__)

_finai_pool: asyncpg.Pool | None = None
_finai_user_id: str | None = None


async def init_finai_pool(dsn: str, **kwargs) -> asyncpg.Pool:
    """Create a read-only connection pool to the finAI database."""
    global _finai_pool
    _finai_pool = await asyncpg.create_pool(dsn, min_size=1, max_size=5, **kwargs)
    logger.info("finAI database pool initialized")
    return _finai_pool


def get_finai_pool() -> asyncpg.Pool:
    """Return the finAI connection pool. Raises if not initialized."""
    if _finai_pool is None:
        raise RuntimeError("finAI database pool not initialized. Call init_finai_pool() first.")
    return _finai_pool


async def get_finai_user_id() -> str:
    """Return the Douglas user_id from finAI's auth.users (cached after first call)."""
    global _finai_user_id
    if _finai_user_id is not None:
        return _finai_user_id

    pool = get_finai_pool()
    row = await pool.fetchrow(
        "SELECT id::text FROM auth.users WHERE email NOT LIKE '%e2e%' AND email NOT LIKE '%test%' ORDER BY created_at ASC LIMIT 1"
    )
    if not row:
        raise RuntimeError("No user found in finAI auth.users")

    _finai_user_id = row["id"]
    logger.info("finAI user_id resolved: %s", _finai_user_id)
    return _finai_user_id


async def close_finai_pool() -> None:
    """Close the finAI connection pool."""
    global _finai_pool, _finai_user_id
    if _finai_pool is not None:
        await _finai_pool.close()
        _finai_pool = None
        _finai_user_id = None
