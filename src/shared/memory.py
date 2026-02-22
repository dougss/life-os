"""LangGraph persistence — checkpointer and memory store."""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.store.memory import InMemoryStore
from langgraph.store.postgres.aio import AsyncPostgresStore


def get_checkpointer(conn_string: str | None = None) -> Any:
    """Create a LangGraph checkpointer (sync, for tests).

    Args:
        conn_string: PostgreSQL connection string. If None, returns InMemorySaver.

    Returns:
        PostgresSaver for production, InMemorySaver for tests/development.
    """
    if conn_string is None:
        return InMemorySaver()
    return PostgresSaver.from_conn_string(conn_string)


def setup_checkpointer(checkpointer: Any) -> None:
    """Call checkpointer.setup() if it supports it (PostgresSaver needs this once).

    Args:
        checkpointer: Any LangGraph checkpointer instance.
    """
    if hasattr(checkpointer, "setup"):
        checkpointer.setup()


def get_memory_store() -> InMemoryStore:
    """Create an in-memory store (for tests/development).

    Returns:
        InMemoryStore instance.
    """
    return InMemoryStore()


@asynccontextmanager
async def get_async_checkpointer(
    conn_string: str,
) -> AsyncGenerator[AsyncPostgresSaver, None]:
    """Async context manager for AsyncPostgresSaver.

    setup() is NOT called here — the caller (lifespan) is responsible for that.
    """
    async with AsyncPostgresSaver.from_conn_string(conn_string) as checkpointer:
        yield checkpointer


@asynccontextmanager
async def get_async_store(
    conn_string: str,
) -> AsyncGenerator[AsyncPostgresStore, None]:
    """Async context manager for AsyncPostgresStore.

    setup() is NOT called here — the caller (lifespan) is responsible for that.
    """
    async with AsyncPostgresStore.from_conn_string(conn_string) as store:
        yield store
