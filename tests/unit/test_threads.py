"""Unit tests for thread management endpoints."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    with (
        patch("src.api.main.init_pool", new=AsyncMock()),
        patch("src.api.main.close_pool", new=AsyncMock()),
        patch("src.api.main._build_registry", return_value=MagicMock(list_agents=lambda: [])),
        patch("src.api.main.get_checkpointer", return_value=MagicMock()),
        patch("src.api.main.bootstrap_all_agents", return_value=[]),
        patch("src.api.main.build_supervisor", return_value=MagicMock()),
    ):
        from src.api.main import create_app

        app = create_app()
        with TestClient(app, raise_server_exceptions=True) as c:
            yield c


def test_list_threads_returns_array(client):
    """GET /api/threads deve retornar objeto com campo 'data' sendo lista."""
    resp = client.get("/api/threads")
    assert resp.status_code == 200
    body = resp.json()
    assert "data" in body
    assert isinstance(body["data"], list)


def test_list_threads_accepts_pagination_params(client):
    """GET /api/threads aceita limit e offset sem erro."""
    resp = client.get("/api/threads?limit=5&offset=10")
    assert resp.status_code == 200


def test_create_thread_returns_id(client):
    """POST /api/threads deve retornar thread_id e created_at."""
    resp = client.post("/api/threads", json={})
    assert resp.status_code == 201
    body = resp.json()
    assert "thread_id" in body
    assert "created_at" in body
    assert len(body["thread_id"]) > 0


def test_create_thread_accepts_explicit_id(client):
    """POST /api/threads com thread_id explícito deve retorná-lo."""
    resp = client.post("/api/threads", json={"thread_id": "my-custom-thread"})
    assert resp.status_code == 201
    assert resp.json()["thread_id"] == "my-custom-thread"


def test_delete_thread_returns_204(client):
    """DELETE /api/threads/{thread_id} deve retornar 204 No Content."""
    resp = client.delete("/api/threads/some-thread-id")
    assert resp.status_code == 204
    assert resp.content == b""
