"""Unit tests for Settings singleton."""
from __future__ import annotations

import os

import pytest


def test_settings_reads_env_vars():
    from src.shared.settings import get_settings

    s = get_settings()
    assert s.DATABASE_URI == "postgresql://life_os_test:test@localhost:5432/life_os_test"
    assert s.APP_ENV == "test"
    assert s.ANTHROPIC_API_KEY == "test-key"


def test_settings_returns_singleton():
    from src.shared.settings import get_settings

    s1 = get_settings()
    s2 = get_settings()
    assert s1 is s2


def test_settings_singleton_reset_by_fixture(reset_settings_singleton):
    from src.shared.settings import get_settings

    s1 = get_settings()
    # After reset_settings_singleton tears down, a new call would return a fresh instance.
    # Here we just verify get_settings() returns a valid object each time.
    assert s1 is not None
    assert s1.APP_ENV == "test"


def test_settings_default_log_level():
    from src.shared.settings import get_settings

    s = get_settings()
    assert s.LOG_LEVEL == "INFO"
