"""FastAPI application — Life OS backend."""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException

from pydantic import BaseModel as _BaseModel

from src.agents.registry import AgentRegistry
from src.shared.database import close_pool, init_pool
from src.shared.settings import get_settings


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
    settings = get_settings()
    await init_pool(settings.DATABASE_URI)

    _registry = _build_registry()

    # Supervisor is optional at startup — agents registered lazily in Phase 4+
    try:
        from src.supervisor.graph import build_supervisor

        _supervisor = build_supervisor(_registry, SUPERVISOR_CONFIG)
    except Exception:
        _supervisor = None

    yield

    await close_pool()


def create_app() -> FastAPI:
    app = FastAPI(title="Life OS", version="0.3.0", lifespan=lifespan)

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
                "display_name": _registry._configs[name].display_name,
                "description": _registry._configs[name].description,
            }
            for name in _registry.list_agents()
        ]

    # ---------------------------------------------------------------------------
    # Chat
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
        reply = messages[-1].content if messages else ""
        return {"reply": reply, "thread_id": request.thread_id}

    return app


app = create_app()
