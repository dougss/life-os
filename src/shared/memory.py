"""LangGraph persistence — checkpointer and memory store."""
from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.store.memory import InMemoryStore


def get_checkpointer(conn_string: str | None = None) -> Any:
    """Create a LangGraph checkpointer.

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
    """Create a LangGraph memory store for long-term cross-thread memory.

    Returns:
        InMemoryStore for Phase 3. Will be replaced by PostgresStore in Phase 6.
    """
    return InMemoryStore()
