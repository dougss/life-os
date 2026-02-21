"""Fake tools for testing bootstrap."""
from langchain_core.tools import tool


@tool
def my_tool(query: str) -> str:
    """A fake tool for testing."""
    return f"fake result: {query}"
