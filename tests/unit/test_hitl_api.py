"""Unit tests for HITL interrupt detection in SSE stream + resume endpoint."""
from __future__ import annotations

import json
from dataclasses import dataclass
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# SSE parsing (reused from test_streaming.py)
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
# Fake LangGraph state objects
# ---------------------------------------------------------------------------


@dataclass
class FakeInterrupt:
    value: dict
    id: str = "intr-001"


class FakeTask:
    def __init__(self, interrupts: tuple = ()):
        self.interrupts = interrupts


class FakeStateWithInterrupt:
    """Simulates StateSnapshot with a pending HITL interrupt."""

    def __init__(self):
        self.next = ("agent",)
        self.tasks = (
            FakeTask(
                interrupts=(
                    FakeInterrupt(
                        value={
                            "action_requests": [
                                {
                                    "name": "create_goal",
                                    "args": {"title": "Aprender Rust", "goal_type": "long_term"},
                                    "description": "Tool execution requires approval: create_goal",
                                },
                            ],
                            "review_configs": [
                                {"allowed_decisions": ["approve", "edit", "reject"]},
                            ],
                        },
                        id="intr-abc-123",
                    ),
                ),
            ),
        )


class FakeStateNoInterrupt:
    """Simulates StateSnapshot with no pending interrupts."""

    def __init__(self):
        self.next = ()
        self.tasks = ()


# ---------------------------------------------------------------------------
# Async generator factories
# ---------------------------------------------------------------------------


async def _astream_before_interrupt(*args, **kwargs):
    """Supervisor that emits a tool_call then stops (interrupt pending)."""
    yield {
        "event": "on_tool_start",
        "name": "create_goal",
        "run_id": "tool-hitl-1",
        "data": {"input": {"title": "Aprender Rust", "goal_type": "long_term"}},
    }
    # The tool doesn't complete — graph is paused by HITL middleware


async def _astream_after_resume(*args, **kwargs):
    """Supervisor resuming after interrupt — emits tool_end + final response."""
    yield {
        "event": "on_tool_end",
        "name": "create_goal",
        "run_id": "tool-hitl-1",
        "data": {"output": "Meta criada: 'Aprender Rust' (ID: abc-123)"},
    }
    chunk = MagicMock()
    chunk.content = "Meta criada com sucesso!"
    yield {"event": "on_chat_model_stream", "data": {"chunk": chunk}, "name": "ChatModel", "run_id": "r1"}


async def _astream_after_reject(*args, **kwargs):
    """Supervisor resuming after reject — emits rejection message."""
    chunk = MagicMock()
    chunk.content = "Operação cancelada pelo usuário."
    yield {"event": "on_chat_model_stream", "data": {"chunk": chunk}, "name": "ChatModel", "run_id": "r1"}


async def _astream_empty(*args, **kwargs):
    return
    yield  # noqa: unreachable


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
# Tests — interrupt detection
# ---------------------------------------------------------------------------


class TestInterruptDetection:
    def test_stream_emits_interrupt_request_when_hitl_paused(self, client):
        """When graph state has pending interrupt, stream must emit interrupt_request."""
        mock_supervisor = MagicMock()
        mock_supervisor.astream_events = _astream_before_interrupt
        mock_supervisor.aget_state = AsyncMock(return_value=FakeStateWithInterrupt())

        with patch("src.api.main._supervisor", mock_supervisor):
            resp = client.post(
                "/api/chat/stream",
                json={"message": "Quero criar uma meta", "thread_id": "t-hitl"},
            )

        events = parse_sse(resp.text)
        event_types = [e["event"] for e in events]

        assert "interrupt_request" in event_types
        assert "done" not in event_types, "Stream must NOT emit done when interrupted"

        ir = next(e for e in events if e["event"] == "interrupt_request")
        assert ir["data"]["type"] == "interrupt_request"
        assert ir["data"]["tool_name"] == "create_goal"
        assert ir["data"]["tool_args"]["title"] == "Aprender Rust"
        assert ir["data"]["thread_id"] == "t-hitl"
        assert ir["data"]["interrupt_id"] == "intr-abc-123"

    def test_stream_emits_done_when_no_interrupt(self, client):
        """Normal completion (no interrupt) should emit done as usual."""
        mock_supervisor = MagicMock()
        mock_supervisor.astream_events = _astream_empty
        mock_supervisor.aget_state = AsyncMock(return_value=FakeStateNoInterrupt())

        with patch("src.api.main._supervisor", mock_supervisor):
            resp = client.post(
                "/api/chat/stream",
                json={"message": "Olá", "thread_id": "t-normal"},
            )

        events = parse_sse(resp.text)
        event_types = [e["event"] for e in events]

        assert "done" in event_types
        assert "interrupt_request" not in event_types

    def test_interrupt_includes_description(self, client):
        """interrupt_request event should include the description field."""
        mock_supervisor = MagicMock()
        mock_supervisor.astream_events = _astream_before_interrupt
        mock_supervisor.aget_state = AsyncMock(return_value=FakeStateWithInterrupt())

        with patch("src.api.main._supervisor", mock_supervisor):
            resp = client.post(
                "/api/chat/stream",
                json={"message": "Criar meta", "thread_id": "t-desc"},
            )

        events = parse_sse(resp.text)
        ir = next(e for e in events if e["event"] == "interrupt_request")
        assert "description" in ir["data"]
        assert "create_goal" in ir["data"]["description"]

    def test_no_message_complete_when_interrupted(self, client):
        """When interrupted, message_complete must NOT be emitted."""
        mock_supervisor = MagicMock()
        mock_supervisor.astream_events = _astream_before_interrupt
        mock_supervisor.aget_state = AsyncMock(return_value=FakeStateWithInterrupt())

        with patch("src.api.main._supervisor", mock_supervisor):
            resp = client.post(
                "/api/chat/stream",
                json={"message": "Meta", "thread_id": "t-no-complete"},
            )

        events = parse_sse(resp.text)
        event_types = [e["event"] for e in events]
        assert "message_complete" not in event_types


# ---------------------------------------------------------------------------
# Tests — resume endpoint
# ---------------------------------------------------------------------------


class TestResumeEndpoint:
    def test_resume_approve_streams_completion(self, client):
        """POST /api/chat/resume with approve should stream remaining events."""
        mock_supervisor = MagicMock()
        mock_supervisor.astream_events = _astream_after_resume
        mock_supervisor.aget_state = AsyncMock(return_value=FakeStateNoInterrupt())

        with patch("src.api.main._supervisor", mock_supervisor):
            resp = client.post(
                "/api/chat/resume",
                json={"thread_id": "t-hitl", "decision": "approve"},
            )

        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers["content-type"]

        events = parse_sse(resp.text)
        event_types = [e["event"] for e in events]

        assert "tool_result" in event_types
        assert "message_chunk" in event_types
        assert "done" in event_types

        # Verify the tool result content
        tr = next(e for e in events if e["event"] == "tool_result")
        assert "Meta criada" in tr["data"]["content"]

    def test_resume_reject_streams_cancellation(self, client):
        """POST /api/chat/resume with reject should stream rejection message."""
        mock_supervisor = MagicMock()
        mock_supervisor.astream_events = _astream_after_reject
        mock_supervisor.aget_state = AsyncMock(return_value=FakeStateNoInterrupt())

        with patch("src.api.main._supervisor", mock_supervisor):
            resp = client.post(
                "/api/chat/resume",
                json={"thread_id": "t-hitl", "decision": "reject"},
            )

        events = parse_sse(resp.text)
        chunks = [e for e in events if e["event"] == "message_chunk"]
        assert chunks
        assert "cancelada" in chunks[0]["data"]["content"]

    def test_resume_returns_503_without_supervisor(self, client):
        """Without supervisor, resume should return 503."""
        with patch("src.api.main._supervisor", None):
            resp = client.post(
                "/api/chat/resume",
                json={"thread_id": "t1", "decision": "approve"},
            )

        assert resp.status_code == 503

    def test_resume_edit_passes_edited_args(self, client):
        """POST /api/chat/resume with edit should forward edited args."""
        mock_supervisor = MagicMock()
        mock_supervisor.astream_events = _astream_after_resume
        mock_supervisor.aget_state = AsyncMock(return_value=FakeStateNoInterrupt())

        captured_input = {}

        original_astream = mock_supervisor.astream_events

        async def capture_astream(input_val, *args, **kwargs):
            captured_input["value"] = input_val
            async for event in original_astream(input_val, *args, **kwargs):
                yield event

        mock_supervisor.astream_events = capture_astream

        with patch("src.api.main._supervisor", mock_supervisor):
            resp = client.post(
                "/api/chat/resume",
                json={
                    "thread_id": "t-edit",
                    "decision": "edit",
                    "edited_args": {"title": "Aprender Go"},
                },
            )

        assert resp.status_code == 200
        # Verify Command(resume=...) was passed with edit decision
        from langgraph.types import Command

        cmd = captured_input.get("value")
        assert isinstance(cmd, Command)
        assert cmd.resume["decisions"][0]["type"] == "edit"
        assert cmd.resume["decisions"][0]["args"] == {"title": "Aprender Go"}


# ---------------------------------------------------------------------------
# Tests — backward compatibility with existing stream
# ---------------------------------------------------------------------------


class TestStreamBackwardCompatibility:
    def test_existing_stream_still_emits_tool_call_events(self, client):
        """Tool calls that are NOT interrupted should still emit normally."""

        async def _astream_normal_tool(*args, **kwargs):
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

        mock_supervisor = MagicMock()
        mock_supervisor.astream_events = _astream_normal_tool
        mock_supervisor.aget_state = AsyncMock(return_value=FakeStateNoInterrupt())

        with patch("src.api.main._supervisor", mock_supervisor):
            resp = client.post(
                "/api/chat/stream",
                json={"message": "Liste metas", "thread_id": "t-compat"},
            )

        events = parse_sse(resp.text)
        event_types = [e["event"] for e in events]

        assert "tool_call" in event_types
        assert "tool_result" in event_types
        assert "message_complete" in event_types
        assert "done" in event_types

    def test_aget_state_failure_falls_back_to_done(self, client):
        """If aget_state raises, stream should still emit done gracefully."""
        mock_supervisor = MagicMock()
        mock_supervisor.astream_events = _astream_empty
        mock_supervisor.aget_state = AsyncMock(side_effect=RuntimeError("DB down"))

        with patch("src.api.main._supervisor", mock_supervisor):
            resp = client.post(
                "/api/chat/stream",
                json={"message": "oi", "thread_id": "t-fallback"},
            )

        events = parse_sse(resp.text)
        event_types = [e["event"] for e in events]
        assert "done" in event_types
        assert "interrupt_request" not in event_types
