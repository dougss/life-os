"""Unit tests for shared/dual_write.py — dual-write to conversations/messages."""
from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.fixture
def mock_pool():
    pool = AsyncMock()
    with patch("src.shared.dual_write.get_pool", return_value=pool):
        yield pool


class TestEnsureConversation:
    async def test_returns_existing_conversation_id(self, mock_pool):
        from src.shared.dual_write import ensure_conversation

        existing_id = uuid.uuid4()
        mock_pool.fetchrow = AsyncMock(return_value={"id": existing_id})

        result = await ensure_conversation("thread-1")

        assert result == existing_id
        mock_pool.fetchrow.assert_called_once()

    async def test_creates_new_conversation_when_not_found(self, mock_pool):
        from src.shared.dual_write import ensure_conversation

        new_id = uuid.uuid4()
        # First call (SELECT) returns None, second call (INSERT) returns new row
        mock_pool.fetchrow = AsyncMock(
            side_effect=[None, {"id": new_id}]
        )

        result = await ensure_conversation("thread-new")

        assert result == new_id
        assert mock_pool.fetchrow.call_count == 2
        # Second call should be the INSERT
        insert_call = mock_pool.fetchrow.call_args_list[1]
        assert "INSERT INTO conversations" in insert_call.args[0]

    async def test_uses_default_user_id(self, mock_pool):
        from src.shared.dual_write import DEFAULT_USER_ID, ensure_conversation

        mock_pool.fetchrow = AsyncMock(
            side_effect=[None, {"id": uuid.uuid4()}]
        )

        await ensure_conversation("thread-x")

        insert_call = mock_pool.fetchrow.call_args_list[1]
        assert insert_call.args[1] == DEFAULT_USER_ID

    async def test_uses_custom_user_id(self, mock_pool):
        from src.shared.dual_write import ensure_conversation

        custom_uid = "11111111-1111-1111-1111-111111111111"
        mock_pool.fetchrow = AsyncMock(
            side_effect=[None, {"id": uuid.uuid4()}]
        )

        await ensure_conversation("thread-y", user_id=custom_uid)

        insert_call = mock_pool.fetchrow.call_args_list[1]
        assert insert_call.args[1] == custom_uid


class TestSaveUserMessage:
    async def test_returns_message_uuid(self, mock_pool):
        from src.shared.dual_write import save_user_message

        msg_id = uuid.uuid4()
        mock_pool.fetchrow = AsyncMock(return_value={"id": msg_id})

        result = await save_user_message(uuid.uuid4(), "Hello!")

        assert result == msg_id

    async def test_inserts_with_user_role(self, mock_pool):
        from src.shared.dual_write import save_user_message

        mock_pool.fetchrow = AsyncMock(return_value={"id": uuid.uuid4()})

        await save_user_message(uuid.uuid4(), "Test message")

        call_sql = mock_pool.fetchrow.call_args.args[0]
        assert "'user'" in call_sql


class TestSaveAssistantMessage:
    async def test_returns_message_uuid(self, mock_pool):
        from src.shared.dual_write import save_assistant_message

        msg_id = uuid.uuid4()
        mock_pool.fetchrow = AsyncMock(return_value={"id": msg_id})

        result = await save_assistant_message(uuid.uuid4(), "Reply")

        assert result == msg_id

    async def test_passes_metadata_as_json(self, mock_pool):
        from src.shared.dual_write import save_assistant_message

        mock_pool.fetchrow = AsyncMock(return_value={"id": uuid.uuid4()})

        await save_assistant_message(
            uuid.uuid4(), "Reply", metadata={"model": "claude"}
        )

        call_args = mock_pool.fetchrow.call_args.args
        assert '"model"' in call_args[3]

    async def test_defaults_to_empty_metadata(self, mock_pool):
        from src.shared.dual_write import save_assistant_message

        mock_pool.fetchrow = AsyncMock(return_value={"id": uuid.uuid4()})

        await save_assistant_message(uuid.uuid4(), "Reply")

        call_args = mock_pool.fetchrow.call_args.args
        assert call_args[3] == "{}"


class TestSaveToolMessage:
    async def test_returns_message_uuid(self, mock_pool):
        from src.shared.dual_write import save_tool_message

        msg_id = uuid.uuid4()
        mock_pool.fetchrow = AsyncMock(return_value={"id": msg_id})

        result = await save_tool_message(uuid.uuid4(), "search_goals", "Found 3 goals")

        assert result == msg_id

    async def test_includes_tool_name_in_metadata(self, mock_pool):
        from src.shared.dual_write import save_tool_message

        mock_pool.fetchrow = AsyncMock(return_value={"id": uuid.uuid4()})

        await save_tool_message(uuid.uuid4(), "log_workout", "Logged")

        call_args = mock_pool.fetchrow.call_args.args
        assert '"tool_name"' in call_args[3]
        assert '"log_workout"' in call_args[3]


class TestUpdateConversationTitle:
    async def test_updates_title(self, mock_pool):
        from src.shared.dual_write import update_conversation_title

        conv_id = uuid.uuid4()
        mock_pool.execute = AsyncMock()

        await update_conversation_title(conv_id, "My first conversation")

        mock_pool.execute.assert_called_once()
        call_args = mock_pool.execute.call_args.args
        assert call_args[1] == conv_id
        assert call_args[2] == "My first conversation"

    async def test_truncates_long_title(self, mock_pool):
        from src.shared.dual_write import update_conversation_title

        mock_pool.execute = AsyncMock()
        long_title = "x" * 500

        await update_conversation_title(uuid.uuid4(), long_title)

        call_args = mock_pool.execute.call_args.args
        assert len(call_args[2]) == 256
