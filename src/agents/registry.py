"""AgentRegistry — discovers agent configs and wraps graphs as LangChain tools."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from src.shared.config_loader import AgentConfig, load_agent_config

logger = logging.getLogger(__name__)


class _AgentQuery(BaseModel):
    query: str = Field(description="The user's request to forward to this agent.")


class AgentRegistry:
    """Discovers YAML agent configs and exposes them as LangChain StructuredTools."""

    def __init__(self, configs_dir: Path | str) -> None:
        self._configs_dir = Path(configs_dir)
        self._configs: dict[str, AgentConfig] = {}
        self._graphs: dict[str, Any] = {}

    def discover(self) -> None:
        """Load all *.yaml files from the configs directory."""
        for path in sorted(self._configs_dir.glob("*.yaml")):
            config = load_agent_config(path)
            self._configs[config.name] = config

    def list_agents(self) -> list[str]:
        return list(self._configs.keys())

    def get_config(self, name: str) -> AgentConfig:
        """Return the config for a registered agent."""
        if name not in self._configs:
            raise KeyError(f"Agent '{name}' not found. Available: {list(self._configs)}")
        return self._configs[name]

    def register_graph(self, name: str, graph: Any) -> None:
        """Register a compiled LangGraph graph for an agent."""
        self._graphs[name] = graph

    def make_tool(self, name: str) -> StructuredTool:
        """Return a StructuredTool that delegates to the agent graph."""
        if name not in self._configs:
            raise KeyError(f"Agent '{name}' not found. Available: {list(self._configs)}")

        agent_config = self._configs[name]
        graph = self._graphs.get(name)

        def _extract_reply(messages: list) -> str:
            if not messages:
                return ""
            for msg in reversed(messages):
                content = getattr(msg, "content", "")
                if isinstance(content, str) and content.strip():
                    return content
                if isinstance(content, list):
                    texts = [p["text"] for p in content if isinstance(p, dict) and p.get("type") == "text" and p.get("text", "").strip()]
                    if texts:
                        return "\n".join(texts)
            return f"Agent '{name}' executed tools but returned no text response."

        def _invoke(query: str, config: RunnableConfig) -> str:
            """Delegate a user query to this specialized agent (sync)."""
            if graph is None:
                return f"Agent '{name}' is not implemented yet."

            parent_thread = config.get("configurable", {}).get("thread_id", "default")
            sub_thread = f"{parent_thread}:{name}"

            try:
                result = graph.invoke(
                    {"messages": [{"role": "user", "content": query}]},
                    config={"configurable": {"thread_id": sub_thread}},
                )
                return _extract_reply(result.get("messages", []))
            except Exception as exc:
                logger.error("Agent '%s' failed: %s", name, exc)
                return f"Error in agent '{name}': {str(exc)}"

        async def _ainvoke(query: str, config: RunnableConfig) -> str:
            """Delegate a user query to this specialized agent (async)."""
            if graph is None:
                return f"Agent '{name}' is not implemented yet."

            parent_thread = config.get("configurable", {}).get("thread_id", "default")
            sub_thread = f"{parent_thread}:{name}"

            try:
                result = await graph.ainvoke(
                    {"messages": [{"role": "user", "content": query}]},
                    config={"configurable": {"thread_id": sub_thread}},
                )
                return _extract_reply(result.get("messages", []))
            except Exception as exc:
                logger.error("Agent '%s' failed: %s", name, exc)
                return f"Error in agent '{name}': {str(exc)}"

        return StructuredTool.from_function(
            func=_invoke,
            coroutine=_ainvoke,
            name=name,
            description=agent_config.description or f"Delegate to the {agent_config.display_name or name} agent.",
        )
