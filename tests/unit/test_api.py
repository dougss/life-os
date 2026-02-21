"""Unit tests for FastAPI endpoints."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def mock_registry():
    registry = MagicMock()
    registry.list_agents.return_value = ["life_purpose", "health_fitness"]
    registry._configs = {
        "life_purpose": MagicMock(display_name="Life Purpose", description="Coach de vida"),
        "health_fitness": MagicMock(display_name="Health & Fitness", description="Saúde e treino"),
    }
    return registry


@pytest.fixture
def client(mock_registry):
    with (
        patch("src.api.main.init_pool", new=AsyncMock()),
        patch("src.api.main.close_pool", new=AsyncMock()),
        patch("src.api.main._build_registry", return_value=mock_registry),
    ):
        from src.api.main import create_app

        app = create_app()
        with TestClient(app, raise_server_exceptions=True) as c:
            yield c


def test_health_returns_ok(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"


def test_list_agents(client, mock_registry):
    resp = client.get("/api/agents")
    assert resp.status_code == 200
    agents = resp.json()
    assert len(agents) == 2
    names = [a["name"] for a in agents]
    assert "life_purpose" in names
    assert "health_fitness" in names


def test_chat_missing_body(client):
    resp = client.post("/api/chat", json={})
    assert resp.status_code == 422


def test_chat_returns_response(client, mock_registry):
    mock_graph = MagicMock()
    mock_graph.ainvoke = AsyncMock(return_value={
        "messages": [MagicMock(content="Olá! Como posso ajudar?")]
    })

    with patch("src.api.main._supervisor", mock_graph):
        resp = client.post(
            "/api/chat",
            json={"message": "Quais são minhas metas?", "thread_id": "test-thread"},
        )

    assert resp.status_code == 200
    assert "reply" in resp.json()
