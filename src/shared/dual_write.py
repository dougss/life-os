"""Dual-write — persist messages to readable tables alongside LangGraph checkpoints."""
from __future__ import annotations

import json
import logging
from uuid import UUID

from src.shared.database import get_pool

logger = logging.getLogger(__name__)

DEFAULT_USER_ID = "00000000-0000-0000-0000-000000000001"


async def ensure_conversation(
    thread_id: str,
    user_id: str = DEFAULT_USER_ID,
) -> UUID:
    """Get or create a conversation row for a LangGraph thread_id.

    Returns:
        The conversation UUID.
    """
    pool = get_pool()
    row = await pool.fetchrow(
        "SELECT id FROM conversations WHERE langgraph_thread_id = $1",
        thread_id,
    )
    if row is not None:
        return row["id"]

    row = await pool.fetchrow(
        """INSERT INTO conversations (user_id, langgraph_thread_id, status)
           VALUES ($1::uuid, $2, 'active')
           RETURNING id""",
        user_id,
        thread_id,
    )
    return row["id"]


async def save_user_message(conversation_id: UUID, content: str) -> UUID:
    """Insert a user message and return its id."""
    pool = get_pool()
    row = await pool.fetchrow(
        """INSERT INTO messages (conversation_id, role, content)
           VALUES ($1, 'user', $2)
           RETURNING id""",
        conversation_id,
        content,
    )
    return row["id"]


async def save_assistant_message(
    conversation_id: UUID,
    content: str,
    metadata: dict | None = None,
) -> UUID:
    """Insert an assistant message and return its id."""
    pool = get_pool()
    meta_json = json.dumps(metadata) if metadata else "{}"
    row = await pool.fetchrow(
        """INSERT INTO messages (conversation_id, role, content, metadata)
           VALUES ($1, 'assistant', $2, $3::jsonb)
           RETURNING id""",
        conversation_id,
        content,
        meta_json,
    )
    return row["id"]


async def save_tool_message(
    conversation_id: UUID,
    tool_name: str,
    content: str,
) -> UUID:
    """Insert a tool message and return its id."""
    pool = get_pool()
    meta_json = json.dumps({"tool_name": tool_name})
    row = await pool.fetchrow(
        """INSERT INTO messages (conversation_id, role, content, metadata)
           VALUES ($1, 'tool', $2, $3::jsonb)
           RETURNING id""",
        conversation_id,
        content,
        meta_json,
    )
    return row["id"]


async def update_conversation_title(conversation_id: UUID, title: str) -> None:
    """Set the conversation title (typically from the first user message)."""
    pool = get_pool()
    await pool.execute(
        "UPDATE conversations SET title = $2 WHERE id = $1",
        conversation_id,
        title[:256],
    )
