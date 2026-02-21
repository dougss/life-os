"""Smoke tests validating the project scaffold is importable."""
from __future__ import annotations


def test_src_package_importable():
    import src  # noqa: F401


def test_shared_package_importable():
    import src.shared  # noqa: F401


def test_agents_package_importable():
    import src.agents  # noqa: F401


def test_supervisor_package_importable():
    import src.supervisor  # noqa: F401


def test_api_package_importable():
    import src.api  # noqa: F401
