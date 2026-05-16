from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest
from fastmcp import Client

from agent_memory.server import mcp


@pytest.fixture(autouse=True)
def memory_store(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORY_STORE_PATH", str(tmp_path))
    return tmp_path


@pytest.fixture(autouse=True)
def no_graphify():
    with patch("agent_memory.graphify.subprocess.run") as mock:
        mock.return_value = MagicMock(returncode=0, stderr="")
        yield mock


async def test_write_memory_tool_creates_file(memory_store):
    async with Client(mcp) as client:
        result = await client.call_tool("write_memory", {
            "id": "jwt-decision",
            "title": "JWT auth",
            "workspace": "homelab",
            "type": "decision",
            "tags": ["auth", "jwt"],
            "body": "JWT for multi-machine.",
        })
    assert (memory_store / "homelab" / "jwt-decision.md").exists()
    assert (memory_store / "homelab" / "jwt-decision.py").exists()


async def test_search_memory_tool_returns_results(memory_store):
    import json
    async with Client(mcp) as client:
        await client.call_tool("write_memory", {
            "id": "jwt-decision", "title": "JWT auth", "workspace": "homelab",
            "type": "decision", "tags": ["auth"], "body": "JWT approach.",
        })
        result = await client.call_tool("search_memory", {
            "workspace": "homelab",
            "tags": ["auth"],
        })
    # FastMCP call_tool returns CallToolResult; structured results are JSON in result.content[0].text
    data = json.loads(result.content[0].text)
    assert len(data) >= 1
    assert data[0]["id"] == "jwt-decision"


async def test_list_memories_tool(memory_store):
    import json
    async with Client(mcp) as client:
        await client.call_tool("write_memory", {
            "id": "jwt-decision", "title": "JWT auth", "workspace": "homelab",
            "type": "decision", "tags": ["auth"], "body": "body",
        })
        result = await client.call_tool("list_memories", {"workspace": "homelab"})
    data = json.loads(result.content[0].text)
    assert len(data) == 1
    assert data[0]["id"] == "jwt-decision"


async def test_archive_memory_tool(memory_store):
    async with Client(mcp) as client:
        await client.call_tool("write_memory", {
            "id": "jwt-decision", "title": "JWT auth", "workspace": "homelab",
            "type": "decision", "tags": ["auth"], "body": "body",
        })
        await client.call_tool("archive_memory", {
            "id": "jwt-decision",
            "workspace": "homelab",
        })
    import frontmatter
    post = frontmatter.load(str(memory_store / "homelab" / "jwt-decision.md"))
    assert post.metadata["status"] == "archived"


async def test_write_memory_tool_invalid_type_returns_error(memory_store):
    async with Client(mcp) as client:
        with pytest.raises(Exception):
            await client.call_tool("write_memory", {
                "id": "x", "title": "x", "workspace": "homelab",
                "type": "invalid", "tags": [], "body": "body",
            })
