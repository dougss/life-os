"""FastAPI application — Life OS backend."""
from __future__ import annotations

import json
import logging
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncGenerator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel as _BaseModel

from src.agents.bootstrap import bootstrap_all_agents
from src.agents.registry import AgentRegistry
from src.shared.database import close_pool, get_pool, init_pool
from src.shared.dual_write import (
    ensure_conversation,
    save_assistant_message,
    save_tool_message,
    save_user_message,
    update_conversation_title,
)
from src.shared.memory import get_async_checkpointer, get_async_store, get_checkpointer
from src.shared.memory_tools import recall_memories
from src.shared.settings import get_settings
from src.supervisor.graph import build_supervisor

logger = logging.getLogger(__name__)


class ChatRequest(_BaseModel):
    message: str
    thread_id: str = "default"


class ResumeRequest(_BaseModel):
    thread_id: str
    decision: str  # "approve" | "reject" | "edit"
    edited_args: dict | None = None


class CreateThreadRequest(_BaseModel):
    thread_id: str | None = None


class RenameThreadRequest(_BaseModel):
    title: str


# Module-level singletons populated at startup
_registry: AgentRegistry | None = None
_supervisor: Any = None

CONFIGS_DIR = Path("configs/agents")
SUPERVISOR_CONFIG = Path("configs/supervisor.yaml")


async def _get_memory_context() -> str:
    """Retrieve stored memories to inject as context."""
    try:
        result = await recall_memories.ainvoke({"category": "general", "limit": 20})
        if result and result != "Nenhuma memória encontrada.":
            return result
    except Exception:
        logger.warning("Failed to retrieve memories for context injection", exc_info=True)
    return ""


def _build_registry() -> AgentRegistry:
    registry = AgentRegistry(configs_dir=CONFIGS_DIR)
    registry.discover()
    return registry


def _get_supervisor() -> Any:
    return _supervisor


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _registry, _supervisor
    import os
    settings = get_settings()

    # Propagate API keys from Settings (.env) into os.environ so that
    # langchain's init_chat_model can resolve them at model-call time.
    if settings.ANTHROPIC_API_KEY:
        os.environ.setdefault("ANTHROPIC_API_KEY", settings.ANTHROPIC_API_KEY)
    if settings.OPENAI_API_KEY:
        os.environ.setdefault("OPENAI_API_KEY", settings.OPENAI_API_KEY)

    if settings.LANGSMITH_API_KEY:
        os.environ.setdefault("LANGSMITH_API_KEY", settings.LANGSMITH_API_KEY)
        os.environ.setdefault("LANGSMITH_TRACING", settings.LANGSMITH_TRACING or "true")
        os.environ.setdefault("LANGSMITH_PROJECT", settings.LANGSMITH_PROJECT)
        logger.info("LangSmith tracing enabled — project: %s", settings.LANGSMITH_PROJECT)
    else:
        logger.info("LangSmith tracing disabled (no LANGSMITH_API_KEY)")

    await init_pool(settings.DATABASE_URI)

    # 1. Build registry (discover configs)
    _registry = _build_registry()

    use_postgres = settings.APP_ENV == "production"

    if use_postgres:
        async with (
            get_async_store(settings.DATABASE_URI) as store,
            get_async_checkpointer(settings.DATABASE_URI) as checkpointer,
        ):
            await store.setup()
            logger.info("AsyncPostgresStore initialized")
            await checkpointer.setup()
            logger.info("AsyncPostgresSaver initialized")

            # 2. Bootstrap agents with checkpointer (needed for HITL) + store
            registered = bootstrap_all_agents(_registry, checkpointer=checkpointer, store=store)
            logger.info("Bootstrapped agents: %s", registered)

            # 3. Build supervisor WITH checkpointer + store
            _supervisor = build_supervisor(
                _registry, SUPERVISOR_CONFIG,
                checkpointer=checkpointer, store=store,
            )

            yield
    else:
        # Dev/test: in-memory persistence
        checkpointer = get_checkpointer(None)
        registered = bootstrap_all_agents(_registry, checkpointer=checkpointer)
        logger.info("Bootstrapped agents (dev): %s", registered)

        _supervisor = build_supervisor(_registry, SUPERVISOR_CONFIG, checkpointer=checkpointer)

        yield

    _supervisor = None
    await close_pool()


def create_app() -> FastAPI:
    app = FastAPI(title="Life OS", version="0.4.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",       # Next.js dev
            "http://mac-mini.local:3000",  # Mac Mini LAN (dev)
            "http://localhost",            # Nginx prod
            "http://mac-mini.local",       # Nginx prod LAN
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Thread-ID"],
    )

    # ---------------------------------------------------------------------------
    # Health
    # ---------------------------------------------------------------------------

    @app.get("/health")
    def health():
        return {"status": "ok"}

    # ---------------------------------------------------------------------------
    # Agents
    # ---------------------------------------------------------------------------

    @app.get("/api/agents")
    def list_agents():
        if _registry is None:
            return []
        return [
            {
                "name": name,
                "display_name": _registry.get_config(name).display_name,
                "description": _registry.get_config(name).description,
            }
            for name in _registry.list_agents()
        ]

    # ---------------------------------------------------------------------------
    # Chat — blocking JSON
    # ---------------------------------------------------------------------------

    @app.post("/api/chat")
    async def chat(request: ChatRequest):
        supervisor = _get_supervisor()
        if supervisor is None:
            raise HTTPException(status_code=503, detail="Supervisor not ready")

        # Dual-write: persist user message
        try:
            conv_id = await ensure_conversation(request.thread_id)
            await save_user_message(conv_id, request.message)
            # Auto-title on first message
            pool = get_pool()
            row = await pool.fetchrow(
                "SELECT message_count, title FROM conversations WHERE id = $1",
                conv_id,
            )
            if row and row["message_count"] <= 1 and not row["title"]:
                await update_conversation_title(conv_id, request.message[:80])
        except Exception:
            logger.warning("Dual-write (user) failed for thread %s", request.thread_id, exc_info=True)
            conv_id = None

        # Inject stored memories as system context
        messages: list[dict[str, str]] = []
        memory_ctx = await _get_memory_context()
        if memory_ctx:
            messages.append({
                "role": "system",
                "content": f"Memórias do usuário (recuperadas automaticamente):\n{memory_ctx}",
            })
        messages.append({"role": "user", "content": request.message})

        result = await supervisor.ainvoke(
            {"messages": messages},
            config={"configurable": {"thread_id": request.thread_id}},
        )
        messages = result.get("messages", [])
        reply = ""
        for msg in reversed(messages):
            content = msg.content
            if isinstance(content, str) and content.strip():
                reply = content
                break
            if isinstance(content, list):
                text_parts = [p["text"] for p in content if isinstance(p, dict) and p.get("type") == "text" and p.get("text", "").strip()]
                if text_parts:
                    reply = "\n".join(text_parts)
                    break

        # Dual-write: persist assistant reply
        if conv_id and reply:
            try:
                await save_assistant_message(conv_id, reply)
            except Exception:
                logger.warning("Dual-write (assistant) failed for thread %s", request.thread_id, exc_info=True)

        return {"reply": reply, "thread_id": request.thread_id}

    # ---------------------------------------------------------------------------
    # Chat — SSE streaming
    # ---------------------------------------------------------------------------

    def _extract_text(content: Any) -> str:
        """Extract text from LLM chunk content (str or list[dict])."""
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(
                p.get("text", "")
                for p in content
                if isinstance(p, dict) and p.get("type") == "text"
            )
        return ""

    async def _process_stream_events(
        supervisor: Any,
        stream_input: Any,
        thread_id: str,
        conversation_id: Any = None,
    ) -> AsyncGenerator[str, None]:
        """Yield SSE events from supervisor.astream_events().

        Shared between the initial stream and resume stream. After the
        event loop completes, checks for pending interrupts (HITL) and
        emits ``interrupt_request`` instead of ``done`` when found.
        """
        config = {"configurable": {"thread_id": thread_id}}
        full_content = ""

        try:
            async for event in supervisor.astream_events(
                stream_input,
                config=config,
                version="v2",
            ):
                kind = event["event"]

                if kind == "on_chat_model_stream":
                    chunk = event["data"]["chunk"]
                    content = _extract_text(
                        chunk.content if hasattr(chunk, "content") else ""
                    )
                    if content:
                        full_content += content
                        yield (
                            f"event: message_chunk\n"
                            f"data: {json.dumps({'type': 'message_chunk', 'content': content, 'thread_id': thread_id})}\n\n"
                        )

                elif kind == "on_tool_start":
                    payload = {
                        "type": "tool_call",
                        "call_id": event.get("run_id", ""),
                        "tool_name": event["name"],
                        "tool_input": event["data"].get("input", {}),
                    }
                    yield f"event: tool_call\ndata: {json.dumps(payload)}\n\n"

                elif kind == "on_tool_end":
                    tool_output = str(event["data"].get("output", ""))
                    payload = {
                        "type": "tool_result",
                        "call_id": event.get("run_id", ""),
                        "content": tool_output,
                    }
                    yield f"event: tool_result\ndata: {json.dumps(payload)}\n\n"
                    # Dual-write tool message
                    if conversation_id:
                        try:
                            await save_tool_message(
                                conversation_id, event.get("name", "unknown"), tool_output,
                            )
                        except Exception:
                            logger.warning("Dual-write (tool) failed", exc_info=True)

        except Exception as exc:
            logger.exception("Stream error for thread %s", thread_id)
            payload = {"type": "error", "error": "agent_error", "message": str(exc)}
            yield f"event: error\ndata: {json.dumps(payload)}\n\n"

        # Check for pending HITL interrupts
        has_interrupt = False
        try:
            state = await supervisor.aget_state(config)
            if state and state.next:
                for task in state.tasks:
                    if hasattr(task, "interrupts") and task.interrupts:
                        for intr in task.interrupts:
                            hitl_data = intr.value
                            actions = hitl_data.get("action_requests", [])
                            for action in actions:
                                payload = {
                                    "type": "interrupt_request",
                                    "thread_id": thread_id,
                                    "interrupt_id": intr.id,
                                    "tool_name": action.get("name", "unknown"),
                                    "tool_args": action.get("args", {}),
                                    "description": action.get("description", ""),
                                }
                                yield f"event: interrupt_request\ndata: {json.dumps(payload)}\n\n"
                                has_interrupt = True
        except Exception:
            logger.warning("Failed to check interrupt state for thread %s", thread_id, exc_info=True)

        if has_interrupt:
            return

        if full_content:
            payload = {"type": "message_complete", "content": full_content, "thread_id": thread_id}
            yield f"event: message_complete\ndata: {json.dumps(payload)}\n\n"
            # Dual-write assistant message
            if conversation_id:
                try:
                    await save_assistant_message(conversation_id, full_content)
                except Exception:
                    logger.warning("Dual-write (assistant stream) failed", exc_info=True)

        yield f"event: done\ndata: {json.dumps({'type': 'done'})}\n\n"

    async def _stream_supervisor_response(
        message: str, thread_id: str, conversation_id: Any = None,
    ) -> AsyncGenerator[str, None]:
        """Yield SSE events for a new user message."""
        supervisor = _get_supervisor()

        # Inject stored memories as system context
        input_messages: list[dict[str, str]] = []
        memory_ctx = await _get_memory_context()
        if memory_ctx:
            input_messages.append({
                "role": "system",
                "content": f"Memórias do usuário (recuperadas automaticamente):\n{memory_ctx}",
            })
        input_messages.append({"role": "user", "content": message})

        async for sse in _process_stream_events(
            supervisor, {"messages": input_messages}, thread_id, conversation_id,
        ):
            yield sse

    # ---------------------------------------------------------------------------
    # Threads
    # ---------------------------------------------------------------------------

    @app.get("/api/threads")
    async def list_threads(limit: int = 20, offset: int = 0):
        """List active conversations with first message preview."""
        threads: list[dict] = []
        try:
            pool = get_pool()
            rows = await pool.fetch(
                """
                SELECT c.id, c.langgraph_thread_id, c.title, c.status,
                       c.message_count, c.created_at, c.updated_at,
                       (SELECT content FROM messages
                        WHERE conversation_id = c.id AND role = 'user'
                        ORDER BY created_at LIMIT 1) AS first_message
                FROM conversations c
                WHERE c.status = 'active'
                ORDER BY c.updated_at DESC
                LIMIT $1 OFFSET $2
                """,
                limit,
                offset,
            )
            threads = [
                {
                    "id": str(r["langgraph_thread_id"]),
                    "conversation_id": str(r["id"]),
                    "title": r["title"],
                    "status": r["status"],
                    "message_count": r["message_count"],
                    "first_message": r["first_message"],
                    "last_message_at": r["updated_at"].isoformat() if r["updated_at"] else None,
                    "created_at": r["created_at"].isoformat() if r["created_at"] else None,
                }
                for r in rows
            ]
        except Exception:
            threads = []

        return {"data": threads, "total": len(threads), "limit": limit, "offset": offset}

    @app.get("/api/threads/{thread_id}/messages")
    async def list_thread_messages(thread_id: str, limit: int = 100, offset: int = 0):
        """Load message history for a thread."""
        messages: list[dict] = []
        try:
            pool = get_pool()
            rows = await pool.fetch(
                """
                SELECT m.id, m.role, m.content, m.metadata, m.created_at
                FROM messages m
                WHERE m.conversation_id = (
                    SELECT id FROM conversations WHERE langgraph_thread_id = $1
                )
                ORDER BY m.created_at ASC
                LIMIT $2 OFFSET $3
                """,
                thread_id,
                limit,
                offset,
            )
            messages = [
                {
                    "id": str(r["id"]),
                    "role": r["role"],
                    "content": r["content"],
                    "metadata": json.loads(r["metadata"]) if isinstance(r["metadata"], str) else r["metadata"],
                    "created_at": r["created_at"].isoformat() if r["created_at"] else None,
                }
                for r in rows
            ]
        except Exception:
            logger.warning("Failed to load messages for thread %s", thread_id, exc_info=True)

        return {"data": messages, "total": len(messages), "limit": limit, "offset": offset}

    @app.post("/api/threads", status_code=201)
    async def create_thread(request: CreateThreadRequest):
        """Return a thread_id (existing or newly generated)."""
        thread_id = request.thread_id or str(uuid.uuid4())
        return {
            "thread_id": thread_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

    @app.patch("/api/threads/{thread_id}")
    async def rename_thread(thread_id: str, request: RenameThreadRequest):
        """Rename a thread by its langgraph_thread_id."""
        try:
            pool = get_pool()
            await pool.execute(
                "UPDATE conversations SET title = $2 WHERE langgraph_thread_id = $1",
                thread_id,
                request.title[:256],
            )
        except Exception:
            logger.warning("Failed to rename thread %s", thread_id, exc_info=True)
            raise HTTPException(status_code=500, detail="Failed to rename thread")
        return {"id": thread_id, "title": request.title[:256]}

    @app.delete("/api/threads/{thread_id}", status_code=204)
    async def delete_thread(thread_id: str):
        """Soft-delete (archive) a conversation by its langgraph_thread_id."""
        try:
            pool = get_pool()
            await pool.execute(
                "UPDATE conversations SET status = 'archived' WHERE langgraph_thread_id = $1",
                thread_id,
            )
        except Exception:
            logger.warning("Failed to archive thread %s", thread_id, exc_info=True)
        return None

    @app.post("/api/chat/stream")
    async def chat_stream(request: ChatRequest):
        supervisor = _get_supervisor()
        if supervisor is None:
            raise HTTPException(status_code=503, detail="Supervisor not ready")

        # Dual-write: persist user message before streaming
        conv_id = None
        try:
            conv_id = await ensure_conversation(request.thread_id)
            await save_user_message(conv_id, request.message)
            pool = get_pool()
            row = await pool.fetchrow(
                "SELECT message_count, title FROM conversations WHERE id = $1",
                conv_id,
            )
            if row and row["message_count"] <= 1 and not row["title"]:
                await update_conversation_title(conv_id, request.message[:80])
        except Exception:
            logger.warning("Dual-write (stream user) failed for thread %s", request.thread_id, exc_info=True)

        return StreamingResponse(
            _stream_supervisor_response(request.message, request.thread_id, conversation_id=conv_id),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Thread-ID": request.thread_id,
            },
        )

    # ---------------------------------------------------------------------------
    # Chat — resume after HITL interrupt
    # ---------------------------------------------------------------------------

    @app.post("/api/chat/resume")
    async def resume_chat(request: ResumeRequest):
        """Resume a paused graph after a HITL interrupt decision."""
        from langgraph.types import Command

        supervisor = _get_supervisor()
        if supervisor is None:
            raise HTTPException(status_code=503, detail="Supervisor not ready")

        if request.decision == "approve":
            decision = {"type": "approve"}
        elif request.decision == "edit":
            decision = {"type": "edit", "args": request.edited_args or {}}
        else:
            decision = {"type": "reject"}

        resume_value = {"decisions": [decision]}

        conv_id = None
        try:
            conv_id = await ensure_conversation(request.thread_id)
        except Exception:
            logger.warning("Dual-write (resume) failed for thread %s", request.thread_id, exc_info=True)

        return StreamingResponse(
            _process_stream_events(
                supervisor,
                Command(resume=resume_value),
                request.thread_id,
                conversation_id=conv_id,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Thread-ID": request.thread_id,
            },
        )

    return app


app = create_app()
