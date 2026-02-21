"""Unit tests for the model factory."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


def test_get_model_calls_init_chat_model():
    mock_model = MagicMock()
    with patch("src.shared.models.init_chat_model", return_value=mock_model) as mock_init:
        from src.shared.models import get_model

        result = get_model({"name": "claude-sonnet-4-5-20250929", "provider": "anthropic"})

    mock_init.assert_called_once_with(
        model="claude-sonnet-4-5-20250929",
        model_provider="anthropic",
        temperature=0.3,
        max_tokens=None,
        base_url=None,
    )
    assert result is mock_model


def test_get_model_passes_temperature():
    mock_model = MagicMock()
    with patch("src.shared.models.init_chat_model", return_value=mock_model) as mock_init:
        from src.shared.models import get_model

        get_model({"name": "gpt-4o", "provider": "openai", "temperature": 0.7})

    _, kwargs = mock_init.call_args
    assert kwargs["temperature"] == 0.7


def test_get_model_passes_base_url():
    mock_model = MagicMock()
    with patch("src.shared.models.init_chat_model", return_value=mock_model) as mock_init:
        from src.shared.models import get_model

        get_model({
            "name": "llama3.2",
            "provider": "ollama",
            "base_url": "http://host.docker.internal:11434",
        })

    _, kwargs = mock_init.call_args
    assert kwargs["base_url"] == "http://host.docker.internal:11434"


def test_get_model_passes_max_tokens():
    mock_model = MagicMock()
    with patch("src.shared.models.init_chat_model", return_value=mock_model) as mock_init:
        from src.shared.models import get_model

        get_model({"name": "claude-opus-4-5-20251101", "provider": "anthropic", "max_tokens": 4096})

    _, kwargs = mock_init.call_args
    assert kwargs["max_tokens"] == 4096
