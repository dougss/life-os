"""FastAPI application — Life OS backend."""
from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncGenerator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel as _BaseModel

from src.agents.bootstrap import bootstrap_all_agents
from src.agents.registry import AgentRegistry
from src.shared.database import close_pool, init_pool
from src.shared.memory import get_checkpointer
from src.shared.settings import get_settings
from src.supervisor.graph import build_supervisor

logger = logging.getLogger(__name__)


class ChatRequest(_BaseModel):
    message: str
    thread_id: str = "default"


# Module-level singletons populated at startup
_registry: AgentRegistry | None = None
_supervisor: Any = None

CONFIGS_DIR = Path("configs/agents")
SUPERVISOR_CONFIG = Path("configs/supervisor.yaml")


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

    await init_pool(settings.DATABASE_URI)

    # 1. Build registry (discover configs)
    _registry = _build_registry()

    # 2. Get checkpointer (InMemorySaver in test/dev, PostgresSaver in production)
    checkpointer = get_checkpointer(
        settings.DATABASE_URI if settings.APP_ENV == "production" else None
    )
    if hasattr(checkpointer, "setup"):
        checkpointer.setup()

    # 3. Bootstrap all agents (resolve tools, build graphs, register)
    registered = bootstrap_all_agents(_registry, checkpointer=None)
    logger.info("Bootstrapped agents: %s", registered)

    # 4. Build supervisor WITH checkpointer for session persistence
    _supervisor = build_supervisor(_registry, SUPERVISOR_CONFIG, checkpointer=checkpointer)

    yield

    await close_pool()


def create_app() -> FastAPI:
    app = FastAPI(title="Life OS", version="0.4.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",       # Next.js dev
            "http://mac-mini.local:3000",  # Mac Mini LAN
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

        result = await supervisor.ainvoke(
            {"messages": [{"role": "user", "content": request.message}]},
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
        return {"reply": reply, "thread_id": request.thread_id}

    # ---------------------------------------------------------------------------
    # Chat — SSE streaming
    # ---------------------------------------------------------------------------

    async def _stream_supervisor_response(
        message: str, thread_id: str
    ) -> AsyncGenerator[str, None]:
        """Yield SSE events from supervisor.astream_events()."""
        supervisor = _get_supervisor()
        full_content = ""

        try:
            async for event in supervisor.astream_events(
                {"messages": [{"role": "user", "content": message}]},
                config={"configurable": {"thread_id": thread_id}},
                version="v2",
            ):
                kind = event["event"]

                if kind == "on_chat_model_stream":
                    chunk = event["data"]["chunk"]
                    content = chunk.content if hasattr(chunk, "content") else ""
                    if isinstance(content, str) and content:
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
                    payload = {
                        "type": "tool_result",
                        "call_id": event.get("run_id", ""),
                        "content": str(event["data"].get("output", "")),
                    }
                    yield f"event: tool_result\ndata: {json.dumps(payload)}\n\n"

        except Exception as exc:
            payload = {"type": "error", "error": "agent_error", "message": str(exc)}
            yield f"event: error\ndata: {json.dumps(payload)}\n\n"

        if full_content:
            payload = {"type": "message_complete", "content": full_content, "thread_id": thread_id}
            yield f"event: message_complete\ndata: {json.dumps(payload)}\n\n"

        yield f"event: done\ndata: {json.dumps({'type': 'done'})}\n\n"

    @app.post("/api/chat/stream")
    async def chat_stream(request: ChatRequest):
        supervisor = _get_supervisor()
        if supervisor is None:
            raise HTTPException(status_code=503, detail="Supervisor not ready")

        return StreamingResponse(
            _stream_supervisor_response(request.message, request.thread_id),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Thread-ID": request.thread_id,
            },
        )

    return app


app = create_app()
