"""Shared test fixtures for Life OS test suite."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

# Inject test env vars BEFORE any module that might load Settings
os.environ.setdefault("DATABASE_URI", "postgresql://life_os_test:test@localhost:5432/life_os_test")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
os.environ.setdefault("OPENAI_API_KEY", "test-key")
os.environ.setdefault("LOG_LEVEL", "INFO")

PROJECT_ROOT = Path(__file__).parent.parent


@pytest.fixture(autouse=True)
def reset_settings_singleton():
    """Reset the cached Settings instance between tests."""
    import src.shared.settings as mod
    saved = mod._settings
    mod._settings = None
    yield
    mod._settings = saved


@pytest.fixture(autouse=True)
def reset_db_pool():
    """Reset the asyncpg pool singleton between tests."""
    import src.shared.database as mod
    saved = mod._pool
    mod._pool = None
    yield
    mod._pool = saved
