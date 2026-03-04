"""Unit tests for shared/memory_tools.py — cross-agent memory tools."""
from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, patch

import pytest


@pytest.fixture
def mock_pool():
    pool = AsyncMock()
    with patch("src.shared.memory_tools.get_pool", return_value=pool):
        yield pool


class TestRememberFact:
    async def test_inserts_fact_into_memories(self, mock_pool):
        from src.shared.memory_tools import remember_fact

        mock_pool.execute = AsyncMock()
        mock_pool.fetchval = AsyncMock(return_value=None)

        result = await remember_fact.ainvoke({"fact": "Douglas tem 30 anos"})

        assert "Memorizado" in result
        mock_pool.execute.assert_called_once()
        call_sql = mock_pool.execute.call_args.args[0]
        assert "INSERT INTO memories" in call_sql

    async def test_default_category_is_fact(self, mock_pool):
        from src.shared.memory_tools import remember_fact

        mock_pool.execute = AsyncMock()
        mock_pool.fetchval = AsyncMock(return_value=None)

        await remember_fact.ainvoke({"fact": "Mora em São Paulo"})

        call_args = mock_pool.execute.call_args.args
        assert call_args[2] == "fact"

    async def test_accepts_valid_category(self, mock_pool):
        from src.shared.memory_tools import remember_fact

        mock_pool.execute = AsyncMock()
        mock_pool.fetchval = AsyncMock(return_value=None)

        result = await remember_fact.ainvoke({"fact": "Prefere treinar cedo", "category": "preference"})

        assert "Memorizado" in result
        call_args = mock_pool.execute.call_args.args
        assert call_args[2] == "preference"

    async def test_rejects_invalid_category(self, mock_pool):
        from src.shared.memory_tools import remember_fact

        result = await remember_fact.ainvoke({"fact": "test", "category": "invalid"})

        assert "Categoria inválida" in result
        mock_pool.execute.assert_not_called()

    async def test_accepts_all_valid_categories(self, mock_pool):
        from src.shared.memory_tools import VALID_CATEGORIES, remember_fact

        mock_pool.execute = AsyncMock()
        mock_pool.fetchval = AsyncMock(return_value=None)

        for cat in VALID_CATEGORIES:
            result = await remember_fact.ainvoke({"fact": f"test {cat}", "category": cat})
            assert "Memorizado" in result

    async def test_dedup_returns_already_registered(self, mock_pool):
        from src.shared.memory_tools import remember_fact

        mock_pool.fetchval = AsyncMock(return_value=uuid.uuid4())
        mock_pool.execute = AsyncMock()

        result = await remember_fact.ainvoke({"fact": "Douglas tem 30 anos"})

        assert "já registrada" in result
        mock_pool.execute.assert_not_called()

    async def test_inserts_when_no_duplicate(self, mock_pool):
        from src.shared.memory_tools import remember_fact

        mock_pool.fetchval = AsyncMock(return_value=None)
        mock_pool.execute = AsyncMock()

        result = await remember_fact.ainvoke({"fact": "Novo fato"})

        assert "Memorizado" in result
        mock_pool.execute.assert_called_once()


class TestRecallMemories:
    async def test_returns_formatted_memories(self, mock_pool):
        from src.shared.memory_tools import recall_memories

        mock_pool.fetch = AsyncMock(return_value=[
            {"content": "Douglas tem 30 anos", "memory_type": "fact", "created_at": "2025-01-01"},
            {"content": "Prefere treinar cedo", "memory_type": "preference", "created_at": "2025-01-02"},
        ])

        result = await recall_memories.ainvoke({"category": "general"})

        assert "[fact] Douglas tem 30 anos" in result
        assert "[preference] Prefere treinar cedo" in result

    async def test_returns_message_when_no_memories(self, mock_pool):
        from src.shared.memory_tools import recall_memories

        mock_pool.fetch = AsyncMock(return_value=[])

        result = await recall_memories.ainvoke({"category": "general"})

        assert "Nenhuma memória encontrada" in result

    async def test_filters_by_category(self, mock_pool):
        from src.shared.memory_tools import recall_memories

        mock_pool.fetch = AsyncMock(return_value=[
            {"content": "Treinar cedo", "memory_type": "preference", "created_at": "2025-01-01"},
        ])

        result = await recall_memories.ainvoke({"category": "preference"})

        assert "[preference]" in result
        # Should use category-filtered query
        call_sql = mock_pool.fetch.call_args.args[0]
        assert "memory_type = $2" in call_sql

    async def test_general_category_queries_all(self, mock_pool):
        from src.shared.memory_tools import recall_memories

        mock_pool.fetch = AsyncMock(return_value=[])

        await recall_memories.ainvoke({"category": "general"})

        call_sql = mock_pool.fetch.call_args.args[0]
        assert "memory_type = $2" not in call_sql

    async def test_respects_limit_parameter(self, mock_pool):
        from src.shared.memory_tools import recall_memories

        mock_pool.fetch = AsyncMock(return_value=[])

        await recall_memories.ainvoke({"category": "general", "limit": 5})

        call_args = mock_pool.fetch.call_args.args
        assert call_args[2] == 5

    async def test_default_limit_is_10(self, mock_pool):
        from src.shared.memory_tools import recall_memories

        mock_pool.fetch = AsyncMock(return_value=[])

        await recall_memories.ainvoke({"category": "general"})

        call_args = mock_pool.fetch.call_args.args
        assert call_args[2] == 10
