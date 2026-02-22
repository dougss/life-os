"""Unit tests for threads API endpoints in src/api/main.py."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.fixture
def mock_pool():
    pool = AsyncMock()
    with patch("src.api.main.get_pool", return_value=pool):
        yield pool


@pytest.fixture
def mock_supervisor():
    supervisor = AsyncMock()
    with patch("src.api.main._get_supervisor", return_value=supervisor):
        yield supervisor


@pytest.fixture
async def client(mock_supervisor):
    """Create test client bypassing lifespan."""
    from src.api.main import create_app

    app = create_app()
    # Remove lifespan to avoid DB init
    app.router.lifespan_context = None  # type: ignore[assignment]

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as c:
        yield c


class TestListThreads:
    async def test_returns_threads_from_db(self, client, mock_pool):
        now = datetime.now(timezone.utc)
        conv_id = uuid.uuid4()
        mock_pool.fetch = AsyncMock(
            return_value=[
                {
                    "id": conv_id,
                    "langgraph_thread_id": "thread-1",
                    "title": "Minha conversa",
                    "status": "active",
                    "message_count": 3,
                    "created_at": now,
                    "updated_at": now,
                    "first_message": "Olá, como vai?",
                },
            ]
        )

        resp = await client.get("/api/threads")

        assert resp.status_code == 200
        body = resp.json()
        assert "data" in body
        assert len(body["data"]) == 1
        thread = body["data"][0]
        assert thread["id"] == "thread-1"
        assert thread["title"] == "Minha conversa"
        assert thread["message_count"] == 3
        assert thread["first_message"] == "Olá, como vai?"

    async def test_returns_empty_on_db_error(self, client, mock_pool):
        mock_pool.fetch = AsyncMock(side_effect=Exception("DB down"))

        resp = await client.get("/api/threads")

        assert resp.status_code == 200
        body = resp.json()
        assert body["data"] == []

    async def test_respects_limit_and_offset(self, client, mock_pool):
        mock_pool.fetch = AsyncMock(return_value=[])

        await client.get("/api/threads?limit=5&offset=10")

        call_args = mock_pool.fetch.call_args.args
        assert call_args[1] == 5  # limit
        assert call_args[2] == 10  # offset


class TestListThreadMessages:
    async def test_returns_ordered_messages(self, client, mock_pool):
        now = datetime.now(timezone.utc)
        msg_id = uuid.uuid4()
        mock_pool.fetch = AsyncMock(
            return_value=[
                {
                    "id": msg_id,
                    "role": "user",
                    "content": "Olá",
                    "metadata": "{}",
                    "created_at": now,
                },
                {
                    "id": uuid.uuid4(),
                    "role": "assistant",
                    "content": "Oi! Como posso ajudar?",
                    "metadata": "{}",
                    "created_at": now,
                },
            ]
        )

        resp = await client.get("/api/threads/thread-1/messages")

        assert resp.status_code == 200
        body = resp.json()
        assert len(body["data"]) == 2
        assert body["data"][0]["role"] == "user"
        assert body["data"][1]["role"] == "assistant"

    async def test_returns_empty_on_error(self, client, mock_pool):
        mock_pool.fetch = AsyncMock(side_effect=Exception("Not found"))

        resp = await client.get("/api/threads/nonexistent/messages")

        assert resp.status_code == 200
        assert resp.json()["data"] == []

    async def test_parses_json_metadata(self, client, mock_pool):
        mock_pool.fetch = AsyncMock(
            return_value=[
                {
                    "id": uuid.uuid4(),
                    "role": "tool",
                    "content": "Result",
                    "metadata": '{"tool_name": "search"}',
                    "created_at": datetime.now(timezone.utc),
                },
            ]
        )

        resp = await client.get("/api/threads/thread-1/messages")

        msg = resp.json()["data"][0]
        assert msg["metadata"] == {"tool_name": "search"}


class TestDeleteThread:
    async def test_archives_thread(self, client, mock_pool):
        mock_pool.execute = AsyncMock()

        resp = await client.delete("/api/threads/thread-1")

        assert resp.status_code == 204
        mock_pool.execute.assert_called_once()
        sql = mock_pool.execute.call_args.args[0]
        assert "archived" in sql

    async def test_handles_db_error_gracefully(self, client, mock_pool):
        mock_pool.execute = AsyncMock(side_effect=Exception("DB error"))

        resp = await client.delete("/api/threads/thread-1")

        assert resp.status_code == 204


class TestRenameThread:
    async def test_updates_title(self, client, mock_pool):
        mock_pool.execute = AsyncMock()

        resp = await client.patch(
            "/api/threads/thread-1",
            json={"title": "Novo título"},
        )

        assert resp.status_code == 200
        body = resp.json()
        assert body["title"] == "Novo título"
        mock_pool.execute.assert_called_once()

    async def test_truncates_long_title(self, client, mock_pool):
        mock_pool.execute = AsyncMock()
        long_title = "x" * 500

        resp = await client.patch(
            "/api/threads/thread-1",
            json={"title": long_title},
        )

        assert resp.status_code == 200
        assert len(resp.json()["title"]) == 256

    async def test_returns_500_on_db_error(self, client, mock_pool):
        mock_pool.execute = AsyncMock(side_effect=Exception("DB error"))

        resp = await client.patch(
            "/api/threads/thread-1",
            json={"title": "Fail"},
        )

        assert resp.status_code == 500


class TestCreateThread:
    async def test_returns_new_thread_id(self, client):
        resp = await client.post("/api/threads", json={})

        assert resp.status_code == 201
        body = resp.json()
        assert "thread_id" in body
        assert "created_at" in body
        # Should be a valid UUID
        uuid.UUID(body["thread_id"])

    async def test_uses_provided_thread_id(self, client):
        custom_id = str(uuid.uuid4())
        resp = await client.post(
            "/api/threads",
            json={"thread_id": custom_id},
        )

        assert resp.status_code == 201
        assert resp.json()["thread_id"] == custom_id
