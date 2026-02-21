"""Provider-agnostic model factory via LangChain's init_chat_model."""
from __future__ import annotations

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel


def get_model(model_config: dict) -> BaseChatModel:
    """Instantiate an LLM from a YAML agent config dict.

    Args:
        model_config: dict with 'name', 'provider', and optional parameters.

    Returns:
        BaseChatModel compatible with LangChain and LangGraph.
    """
    return init_chat_model(
        model=model_config["name"],
        model_provider=model_config["provider"],
        temperature=model_config.get("temperature", 0.3),
        max_tokens=model_config.get("max_tokens"),
        base_url=model_config.get("base_url"),
    )
