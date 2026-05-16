from pathlib import Path
from typing import Optional

import fastmcp

from agent_memory import graphify, sidecar, store

mcp = fastmcp.FastMCP("agent-memory")


@mcp.tool()
def write_memory(
    id: str,
    title: str,
    workspace: str,
    type: str,
    tags: list[str],
    body: str,
    relates_to: list[str] | None = None,
    agent: str | None = None,
    source: str = "conversation",
) -> str:
    """Write a memory to the store. Creates or overwrites the memory with the given id."""
    result = store.write_memory(id, title, workspace, type, tags, body, relates_to, agent, source)
    md_path = Path(result["path"])
    sidecar.generate_sidecar(md_path)
    graphify.update_graph(store.get_store_path())
    return f"Memory written: {result['path']}"


@mcp.tool()
def search_memory(
    workspace: str,
    tags: list[str] | None = None,
    keywords: list[str] | None = None,
    limit: int = 10,
) -> list[dict]:
    """Search memories in a workspace by tags and/or keywords. Returns ranked results."""
    return store.search_memory(workspace, tags, keywords, limit)


@mcp.tool()
def list_memories(
    workspace: str,
    type: str | None = None,
    status: str = "active",
) -> list[dict]:
    """List memories in a workspace. Returns lightweight entries without body content."""
    return store.list_memories(workspace, type, status)


@mcp.tool()
def archive_memory(id: str, workspace: str) -> str:
    """Archive a memory by id. Sets status=archived; memory is retained but excluded from default listing."""
    store.archive_memory(id, workspace)
    md_path = store.get_store_path() / workspace / f"{id}.md"
    sidecar.generate_sidecar(md_path)
    graphify.update_graph(store.get_store_path())
    return f"Memory {id!r} archived in workspace {workspace!r}"


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
