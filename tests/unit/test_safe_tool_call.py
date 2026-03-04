"""Unit tests for safe_tool_call decorator."""
from __future__ import annotations

import pytest

from src.shared.tools import safe_tool_call


class TestSafeToolCall:
    async def test_passes_through_normal_return(self):
        async def my_func():
            return "ok"

        wrapped = safe_tool_call(my_func)
        result = await wrapped()
        assert result == "ok"

    async def test_catches_exception_returns_error_string(self):
        async def my_func():
            raise ValueError("boom")

        wrapped = safe_tool_call(my_func)
        result = await wrapped()
        assert "Erro ao executar my_func" in result
        assert "ValueError" in result
        assert "boom" in result

    async def test_preserves_function_name(self):
        async def my_func():
            return "ok"

        wrapped = safe_tool_call(my_func)
        assert wrapped.__name__ == "my_func"

    async def test_preserves_docstring(self):
        async def my_func():
            """My docstring."""
            return "ok"

        wrapped = safe_tool_call(my_func)
        assert wrapped.__doc__ == "My docstring."

    async def test_tool_decorator_integration(self):
        """@tool + @safe_tool_call works together with ainvoke."""
        from langchain_core.tools import tool

        @tool
        @safe_tool_call
        async def exploding_tool() -> str:
            """A tool that always explodes."""
            raise RuntimeError("kaboom")

        result = await exploding_tool.ainvoke({})
        assert "Erro ao executar exploding_tool" in result
        assert "RuntimeError" in result
        assert "kaboom" in result

    async def test_passes_args_and_kwargs(self):
        async def my_func(a: int, b: str = "default") -> str:
            return f"{a}-{b}"

        wrapped = safe_tool_call(my_func)
        result = await wrapped(1, b="custom")
        assert result == "1-custom"
