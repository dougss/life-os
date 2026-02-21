"""Unit tests for SSE streaming endpoint /api/chat/stream."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# SSE parsing helper
# ---------------------------------------------------------------------------


def parse_sse(text: str) -> list[dict]:
    """Parse SSE text into list of {event: str, data: dict} dicts."""
    events = []
    for block in text.strip().split("\n\n"):
        block = block.strip()
        if not block:
            continue
        event_type = None
        data = None
        for line in block.split("\n"):
            if line.startswith("event: "):
                event_type = line[7:].strip()
            elif line.startswith("data: "):
                data = json.loads(line[6:].strip())
        if event_type is not None and data is not None:
            events.append({"event": event_type, "data": data})
    return events


# ---------------------------------------------------------------------------
# Async generator factories
# ---------------------------------------------------------------------------


async def _astream_empty(*args, **kwargs):
    """Supervisor que não emite nenhum evento."""
    return
    yield  # noqa: unreachable — torna a função async generator


async def _astream_tokens(*args, **kwargs):
    """Supervisor que emite fragmentos de texto."""
    chunk1 = MagicMock()
    chunk1.content = "Olá! "
    yield {"event": "on_chat_model_stream", "data": {"chunk": chunk1}, "name": "ChatModel", "run_id": "r1"}

    chunk2 = MagicMock()
    chunk2.content = "Como posso ajudar?"
    yield {"event": "on_chat_model_stream", "data": {"chunk": chunk2}, "name": "ChatModel", "run_id": "r1"}


async def _astream_tool(*args, **kwargs):
    """Supervisor que executa uma tool call."""
    yield {
        "event": "on_tool_start",
        "name": "list_goals",
        "run_id": "tool-1",
        "data": {"input": {"status": "active"}},
    }
    yield {
        "event": "on_tool_end",
        "name": "list_goals",
        "run_id": "tool-1",
        "data": {"output": "3 metas ativas"},
    }
    chunk = MagicMock()
    chunk.content = "Você tem 3 metas."
    yield {"event": "on_chat_model_stream", "data": {"chunk": chunk}, "name": "ChatModel", "run_id": "r2"}


async def _astream_complete(*args, **kwargs):
    """Supervisor que emite uma resposta completa."""
    chunk = MagicMock()
    chunk.content = "Resposta completa!"
    yield {"event": "on_chat_model_stream", "data": {"chunk": chunk}, "name": "ChatModel", "run_id": "r1"}


async def _astream_list_content(*args, **kwargs):
    """Supervisor que retorna content como list[dict] (formato Anthropic)."""
    chunk1 = MagicMock()
    chunk1.content = [{"type": "text", "text": "Olá! ", "index": 0}]
    yield {"event": "on_chat_model_stream", "data": {"chunk": chunk1}, "name": "ChatAnthropic", "run_id": "r1"}

    chunk2 = MagicMock()
    chunk2.content = []
    yield {"event": "on_chat_model_stream", "data": {"chunk": chunk2}, "name": "ChatAnthropic", "run_id": "r1"}

    chunk3 = MagicMock()
    chunk3.content = [{"type": "text", "text": "Tudo bem?", "index": 0}]
    yield {"event": "on_chat_model_stream", "data": {"chunk": chunk3}, "name": "ChatAnthropic", "run_id": "r1"}


async def _astream_error(*args, **kwargs):
    """Supervisor que levanta exceção."""
    raise RuntimeError("Timeout ao conectar com o banco")
    yield  # noqa: unreachable — torna a função async generator


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Tests — RED phase
# ---------------------------------------------------------------------------


def test_stream_endpoint_returns_sse_content_type(client):
    """POST /api/chat/stream deve retornar Content-Type text/event-stream."""
    mock_supervisor = MagicMock()
    mock_supervisor.astream_events = _astream_empty

    with patch("src.api.main._supervisor", mock_supervisor):
        resp = client.post(
            "/api/chat/stream",
            json={"message": "Quais são minhas metas?", "thread_id": "t1"},
        )

    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers["content-type"]


def test_stream_endpoint_emits_done_event(client):
    """Stream com supervisor vazio deve terminar com evento 'done'."""
    mock_supervisor = MagicMock()
    mock_supervisor.astream_events = _astream_empty

    with patch("src.api.main._supervisor", mock_supervisor):
        resp = client.post(
            "/api/chat/stream",
            json={"message": "oi", "thread_id": "t1"},
        )

    events = parse_sse(resp.text)
    assert events, "Nenhum evento SSE recebido"
    last = events[-1]
    assert last["event"] == "done"
    assert last["data"]["type"] == "done"


def test_stream_emits_message_chunks(client):
    """Tokens do LLM devem gerar eventos message_chunk."""
    mock_supervisor = MagicMock()
    mock_supervisor.astream_events = _astream_tokens

    with patch("src.api.main._supervisor", mock_supervisor):
        resp = client.post(
            "/api/chat/stream",
            json={"message": "oi", "thread_id": "t1"},
        )

    events = parse_sse(resp.text)
    chunks = [e for e in events if e["event"] == "message_chunk"]
    assert len(chunks) == 2
    assert chunks[0]["data"]["type"] == "message_chunk"
    assert chunks[0]["data"]["content"] == "Olá! "
    assert chunks[1]["data"]["content"] == "Como posso ajudar?"


def test_stream_emits_tool_call_and_result(client):
    """Tool calls devem gerar eventos tool_call seguido de tool_result."""
    mock_supervisor = MagicMock()
    mock_supervisor.astream_events = _astream_tool

    with patch("src.api.main._supervisor", mock_supervisor):
        resp = client.post(
            "/api/chat/stream",
            json={"message": "Liste metas", "thread_id": "t1"},
        )

    events = parse_sse(resp.text)
    event_types = [e["event"] for e in events]
    assert "tool_call" in event_types
    assert "tool_result" in event_types

    tc_idx = event_types.index("tool_call")
    tr_idx = event_types.index("tool_result")
    assert tc_idx < tr_idx, "tool_call deve preceder tool_result"

    tc = events[tc_idx]["data"]
    assert tc["type"] == "tool_call"
    assert tc["tool_name"] == "list_goals"

    tr = events[tr_idx]["data"]
    assert tr["type"] == "tool_result"
    assert tr["call_id"] == tc["call_id"]


def test_stream_emits_message_complete(client):
    """Deve emitir message_complete antes de done quando há conteúdo."""
    mock_supervisor = MagicMock()
    mock_supervisor.astream_events = _astream_complete

    with patch("src.api.main._supervisor", mock_supervisor):
        resp = client.post(
            "/api/chat/stream",
            json={"message": "oi", "thread_id": "t1"},
        )

    events = parse_sse(resp.text)
    event_types = [e["event"] for e in events]
    assert "message_complete" in event_types
    assert "done" in event_types

    mc_idx = event_types.index("message_complete")
    done_idx = event_types.index("done")
    assert mc_idx < done_idx, "message_complete deve preceder done"

    mc = events[mc_idx]["data"]
    assert mc["type"] == "message_complete"
    assert mc["content"] == "Resposta completa!"


def test_stream_emits_error_on_exception(client):
    """Exceção no supervisor deve gerar evento SSE 'error' (não HTTP 500)."""
    mock_supervisor = MagicMock()
    mock_supervisor.astream_events = _astream_error

    with patch("src.api.main._supervisor", mock_supervisor):
        resp = client.post(
            "/api/chat/stream",
            json={"message": "oi", "thread_id": "t1"},
        )

    assert resp.status_code == 200  # SSE nunca retorna 5xx após iniciar o stream
    events = parse_sse(resp.text)
    error_events = [e for e in events if e["event"] == "error"]
    assert error_events, "Esperava evento SSE 'error'"
    assert "Timeout" in error_events[0]["data"]["message"]


def test_stream_handles_anthropic_list_content(client):
    """Anthropic retorna content como list[dict] — deve extrair texto corretamente."""
    mock_supervisor = MagicMock()
    mock_supervisor.astream_events = _astream_list_content

    with patch("src.api.main._supervisor", mock_supervisor):
        resp = client.post(
            "/api/chat/stream",
            json={"message": "oi", "thread_id": "t1"},
        )

    events = parse_sse(resp.text)
    chunks = [e for e in events if e["event"] == "message_chunk"]
    assert len(chunks) == 2, f"Esperava 2 chunks (lista vazia ignorada), recebeu {len(chunks)}"
    assert chunks[0]["data"]["content"] == "Olá! "
    assert chunks[1]["data"]["content"] == "Tudo bem?"

    complete = [e for e in events if e["event"] == "message_complete"]
    assert complete, "Deve emitir message_complete"
    assert complete[0]["data"]["content"] == "Olá! Tudo bem?"


def test_stream_returns_503_without_supervisor(client):
    """Sem supervisor inicializado, deve retornar 503 Service Unavailable."""
    with patch("src.api.main._supervisor", None):
        resp = client.post(
            "/api/chat/stream",
            json={"message": "oi", "thread_id": "t1"},
        )

    assert resp.status_code == 503
