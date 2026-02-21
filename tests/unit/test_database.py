"""Unit tests for the asyncpg pool singleton."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_init_pool_creates_pool():
    from src.shared.database import init_pool

    mock_pool = MagicMock()
    with patch("src.shared.database.asyncpg.create_pool", new=AsyncMock(return_value=mock_pool)):
        pool = await init_pool("postgresql://test")
    assert pool is mock_pool


@pytest.mark.asyncio
async def test_get_pool_raises_before_init():
    from src.shared.database import get_pool

    with pytest.raises(RuntimeError, match="not initialized"):
        get_pool()


@pytest.mark.asyncio
async def test_get_pool_returns_pool_after_init():
    from src.shared.database import init_pool, get_pool

    mock_pool = MagicMock()
    with patch("src.shared.database.asyncpg.create_pool", new=AsyncMock(return_value=mock_pool)):
        await init_pool("postgresql://test")

    assert get_pool() is mock_pool


@pytest.mark.asyncio
async def test_close_pool_clears_singleton():
    from src.shared.database import init_pool, close_pool, get_pool
    import src.shared.database as db_mod

    mock_pool = AsyncMock()
    with patch("src.shared.database.asyncpg.create_pool", new=AsyncMock(return_value=mock_pool)):
        await init_pool("postgresql://test")

    await close_pool()
    assert db_mod._pool is None


@pytest.mark.asyncio
async def test_close_pool_noop_when_not_initialized():
    from src.shared.database import close_pool

    # Should not raise
    await close_pool()
