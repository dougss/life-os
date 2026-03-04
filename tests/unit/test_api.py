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
        patch("src.api.main.bootstrap_all_agents", return_value=[]),
        patch("src.api.main.build_supervisor", return_value=MagicMock()),
        patch("src.api.main.get_checkpointer", return_value=MagicMock()),
    ):
        from src.api.main import create_app

        app = create_app()
        with TestClient(app, raise_server_exceptions=True) as c:
            yield c


# ---------------------------------------------------------------------------
# Existing tests
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# New integration tests for lifespan wiring
# ---------------------------------------------------------------------------

def test_lifespan_bootstraps_agents():
    """After lifespan, agents in registry must be bootstrapped (not stubs)."""
    mock_reg = MagicMock()
    mock_reg.list_agents.return_value = ["life_purpose"]
    mock_reg._configs = {
        "life_purpose": MagicMock(display_name="Life Purpose", description="Coach"),
    }
    mock_checkpointer = MagicMock()
    mock_supervisor = MagicMock()
    bootstrap_mock = MagicMock(return_value=["life_purpose"])

    with (
        patch("src.api.main.init_pool", new=AsyncMock()),
        patch("src.api.main.close_pool", new=AsyncMock()),
        patch("src.api.main._build_registry", return_value=mock_reg),
        patch("src.api.main.get_checkpointer", return_value=mock_checkpointer),
        patch("src.api.main.bootstrap_all_agents", bootstrap_mock),
        patch("src.api.main.build_supervisor", return_value=mock_supervisor),
    ):
        from src.api.main import create_app

        app = create_app()
        with TestClient(app, raise_server_exceptions=True):
            # bootstrap_all_agents must have been called with the registry
            bootstrap_mock.assert_called_once()
            call_args = bootstrap_mock.call_args
            assert call_args.args[0] is mock_reg or call_args.kwargs.get("registry") is mock_reg


def test_lifespan_creates_supervisor_with_checkpointer():
    """Supervisor must be built with the checkpointer from get_checkpointer."""
    mock_reg = MagicMock()
    mock_reg.list_agents.return_value = []
    mock_checkpointer = MagicMock()
    build_supervisor_mock = MagicMock(return_value=MagicMock())

    with (
        patch("src.api.main.init_pool", new=AsyncMock()),
        patch("src.api.main.close_pool", new=AsyncMock()),
        patch("src.api.main._build_registry", return_value=mock_reg),
        patch("src.api.main.get_checkpointer", return_value=mock_checkpointer),
        patch("src.api.main.bootstrap_all_agents", return_value=[]),
        patch("src.api.main.build_supervisor", build_supervisor_mock),
    ):
        from src.api.main import create_app

        app = create_app()
        with TestClient(app, raise_server_exceptions=True):
            build_supervisor_mock.assert_called_once()
            call_kwargs = build_supervisor_mock.call_args.kwargs
            call_args = build_supervisor_mock.call_args.args
            passed_checkpointer = call_kwargs.get("checkpointer") or (
                call_args[2] if len(call_args) > 2 else None
            )
            assert passed_checkpointer is mock_checkpointer


def test_chat_sends_only_user_message(client, mock_registry):
    """ainvoke must receive ONLY the user message — no injected system messages."""
    mock_graph = MagicMock()
    mock_graph.ainvoke = AsyncMock(return_value={
        "messages": [MagicMock(content="Olá!")]
    })

    with patch("src.api.main._supervisor", mock_graph):
        resp = client.post(
            "/api/chat",
            json={"message": "Quais são minhas metas?", "thread_id": "test-no-sys"},
        )

    assert resp.status_code == 200
    call_args = mock_graph.ainvoke.call_args
    input_messages = call_args.args[0]["messages"]
    assert len(input_messages) == 1
    assert input_messages[0]["role"] == "user"
    assert input_messages[0]["content"] == "Quais são minhas metas?"


def test_chat_endpoint_is_async():
    """The chat endpoint must call ainvoke (async), not block the event loop."""
    mock_graph = MagicMock()
    mock_graph.ainvoke = AsyncMock(return_value={
        "messages": [MagicMock(content="resposta")]
    })

    # build_supervisor must return mock_graph so lifespan sets _supervisor = mock_graph.
    # Patching _supervisor directly doesn't work because the lifespan overwrites it.
    with (
        patch("src.api.main.init_pool", new=AsyncMock()),
        patch("src.api.main.close_pool", new=AsyncMock()),
        patch("src.api.main._build_registry", return_value=MagicMock(list_agents=lambda: [])),
        patch("src.api.main.get_checkpointer", return_value=MagicMock()),
        patch("src.api.main.bootstrap_all_agents", return_value=[]),
        patch("src.api.main.build_supervisor", return_value=mock_graph),
    ):
        from src.api.main import create_app

        app = create_app()
        with TestClient(app, raise_server_exceptions=True) as c:
            resp = c.post("/api/chat", json={"message": "oi", "thread_id": "t1"})

    assert resp.status_code == 200
    mock_graph.ainvoke.assert_called_once()
    # Verify thread_id was passed in config
    call_config = mock_graph.ainvoke.call_args.kwargs.get("config") or \
                  mock_graph.ainvoke.call_args.args[1]
    assert call_config["configurable"]["thread_id"] == "t1"
