"""
End-to-end scenario: inject memories across two workspaces,
search, list, and archive — using the FastMCP in-process client.
"""
import json
from unittest.mock import MagicMock, patch

import frontmatter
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


async def test_full_memory_lifecycle(memory_store):
    async with Client(mcp) as client:

        # --- Write phase: 4 memories across 2 workspaces ---

        await client.call_tool("write_memory", {
            "id": "jwt-decision",
            "title": "JWT auth approach",
            "workspace": "homelab",
            "type": "decision",
            "tags": ["auth", "jwt", "architecture"],
            "body": "Chose JWT over sessions. No shared session store needed for multi-machine.",
            "relates_to": ["postgres-choice"],
        })

        await client.call_tool("write_memory", {
            "id": "postgres-choice",
            "title": "PostgreSQL as primary DB",
            "workspace": "homelab",
            "type": "decision",
            "tags": ["database", "postgres", "architecture"],
            "body": "Chose postgres for familiarity and JSONB support.",
        })

        await client.call_tool("write_memory", {
            "id": "standup-format",
            "title": "Standup format preference",
            "workspace": "work",
            "type": "preference",
            "tags": ["meetings", "process"],
            "body": "Prefer async standups via Slack over live calls.",
        })

        await client.call_tool("write_memory", {
            "id": "old-decision",
            "title": "Old abandoned approach",
            "workspace": "homelab",
            "type": "decision",
            "tags": ["auth", "sessions"],
            "body": "Originally considered session-based auth.",
        })

        # --- Verify .md and .py files created for all memories ---

        assert (memory_store / "homelab" / "jwt-decision.md").exists()
        assert (memory_store / "homelab" / "jwt-decision.py").exists()
        assert (memory_store / "homelab" / "postgres-choice.md").exists()
        assert (memory_store / "work" / "standup-format.md").exists()

        # --- Verify sidecar has correct structure ---

        jwt_py = (memory_store / "homelab" / "jwt-decision.py").read_text()
        assert "auto-generated" in jwt_py
        assert "JWT" in jwt_py
        assert "postgres_choice" in jwt_py  # relates_to import
        assert 'workspace = "homelab"' in jwt_py
        compile(jwt_py, "jwt-decision.py", "exec")  # valid Python

        # --- Search: tag match stays within workspace ---

        search_result = await client.call_tool("search_memory", {
            "workspace": "homelab",
            "tags": ["auth"],
        })
        search_ids = [r["id"] for r in json.loads(search_result.content[0].text)]
        assert "jwt-decision" in search_ids
        assert "standup-format" not in search_ids  # different workspace

        # --- Search: keyword match ---

        keyword_result = await client.call_tool("search_memory", {
            "workspace": "homelab",
            "keywords": ["postgres"],
        })
        keyword_ids = [r["id"] for r in json.loads(keyword_result.content[0].text)]
        assert "postgres-choice" in keyword_ids

        # --- List: active only, no body ---

        list_result = await client.call_tool("list_memories", {
            "workspace": "homelab",
        })
        list_data = json.loads(list_result.content[0].text)
        list_ids = [r["id"] for r in list_data]
        assert "jwt-decision" in list_ids
        assert "postgres-choice" in list_ids
        assert "old-decision" in list_ids
        assert "standup-format" not in list_ids  # different workspace
        # No body field in list results
        assert all("body" not in r and "body_snippet" not in r for r in list_data)

        # --- List: filter by type ---

        decision_list = await client.call_tool("list_memories", {
            "workspace": "homelab",
            "type": "decision",
        })
        assert all(r["type"] == "decision" for r in json.loads(decision_list.content[0].text))

        # --- Archive: removes from default list ---

        await client.call_tool("archive_memory", {
            "id": "old-decision",
            "workspace": "homelab",
        })

        after_archive = await client.call_tool("list_memories", {
            "workspace": "homelab",
        })
        after_ids = [r["id"] for r in json.loads(after_archive.content[0].text)]
        assert "old-decision" not in after_ids

        # Archived memory still exists on disk
        post = frontmatter.load(str(memory_store / "homelab" / "old-decision.md"))
        assert post.metadata["status"] == "archived"

        # Archived memory excluded from search
        search_after = await client.call_tool("search_memory", {
            "workspace": "homelab",
            "tags": ["auth", "sessions"],
        })
        assert not any(r["id"] == "old-decision" for r in json.loads(search_after.content[0].text))
