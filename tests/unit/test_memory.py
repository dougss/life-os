"""Unit tests for shared/memory.py — checkpointer and memory store."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


class TestGetCheckpointer:
    def test_returns_in_memory_saver_when_no_conn_string(self):
        from langgraph.checkpoint.memory import InMemorySaver

        from src.shared.memory import get_checkpointer

        result = get_checkpointer(None)
        assert isinstance(result, InMemorySaver)

    def test_returns_postgres_saver_when_conn_string_given(self):
        mock_saver = MagicMock()

        with patch(
            "src.shared.memory.PostgresSaver.from_conn_string",
            return_value=mock_saver,
        ):
            from src.shared.memory import get_checkpointer

            result = get_checkpointer("postgresql://user:pass@localhost/db")

        assert result is mock_saver

    def test_none_conn_string_does_not_attempt_postgres(self):
        with patch("src.shared.memory.PostgresSaver") as mock_cls:
            from src.shared.memory import get_checkpointer

            get_checkpointer(None)

        mock_cls.from_conn_string.assert_not_called()


class TestSetupCheckpointer:
    def test_calls_setup_on_postgres_saver(self):
        mock_saver = MagicMock()

        with patch(
            "src.shared.memory.PostgresSaver.from_conn_string",
            return_value=mock_saver,
        ):
            from src.shared.memory import get_checkpointer, setup_checkpointer

            saver = get_checkpointer("postgresql://user:pass@localhost/db")
            setup_checkpointer(saver)

        mock_saver.setup.assert_called_once()

    def test_setup_is_noop_for_in_memory_saver(self):
        from langgraph.checkpoint.memory import InMemorySaver

        from src.shared.memory import get_checkpointer, setup_checkpointer

        saver = get_checkpointer(None)
        # Must not raise
        setup_checkpointer(saver)
        assert isinstance(saver, InMemorySaver)


class TestGetMemoryStore:
    def test_returns_store_object(self):
        from src.shared.memory import get_memory_store

        store = get_memory_store()
        assert store is not None

    def test_store_has_expected_interface(self):
        from src.shared.memory import get_memory_store

        store = get_memory_store()
        assert hasattr(store, "put") or hasattr(store, "search") or hasattr(store, "get")


class TestGetAsyncCheckpointer:
    async def test_yields_async_postgres_saver(self):
        mock_saver = AsyncMock()
        mock_cm = AsyncMock()
        mock_cm.__aenter__ = AsyncMock(return_value=mock_saver)
        mock_cm.__aexit__ = AsyncMock(return_value=False)

        with patch(
            "src.shared.memory.AsyncPostgresSaver.from_conn_string",
            return_value=mock_cm,
        ):
            from src.shared.memory import get_async_checkpointer

            async with get_async_checkpointer("postgresql://u:p@h/d") as cp:
                assert cp is mock_saver

    async def test_does_not_call_setup(self):
        mock_saver = AsyncMock()
        mock_cm = AsyncMock()
        mock_cm.__aenter__ = AsyncMock(return_value=mock_saver)
        mock_cm.__aexit__ = AsyncMock(return_value=False)

        with patch(
            "src.shared.memory.AsyncPostgresSaver.from_conn_string",
            return_value=mock_cm,
        ):
            from src.shared.memory import get_async_checkpointer

            async with get_async_checkpointer("postgresql://u:p@h/d") as cp:
                cp.setup.assert_not_called()


class TestGetAsyncStore:
    async def test_yields_async_postgres_store(self):
        mock_store = AsyncMock()
        mock_cm = AsyncMock()
        mock_cm.__aenter__ = AsyncMock(return_value=mock_store)
        mock_cm.__aexit__ = AsyncMock(return_value=False)

        with patch(
            "src.shared.memory.AsyncPostgresStore.from_conn_string",
            return_value=mock_cm,
        ):
            from src.shared.memory import get_async_store

            async with get_async_store("postgresql://u:p@h/d") as store:
                assert store is mock_store

    async def test_does_not_call_setup(self):
        mock_store = AsyncMock()
        mock_cm = AsyncMock()
        mock_cm.__aenter__ = AsyncMock(return_value=mock_store)
        mock_cm.__aexit__ = AsyncMock(return_value=False)

        with patch(
            "src.shared.memory.AsyncPostgresStore.from_conn_string",
            return_value=mock_cm,
        ):
            from src.shared.memory import get_async_store

            async with get_async_store("postgresql://u:p@h/d") as store:
                store.setup.assert_not_called()
