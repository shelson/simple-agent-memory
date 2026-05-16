# agent-memory

Lightweight agent memory store backed by markdown files, served via MCP over stdio.

## Setup

```bash
uv pip install -e .
```

## Run

```bash
MEMORY_STORE_PATH=/path/to/store agent-memory
```

Or add to your MCP client config:

```json
{
  "mcpServers": {
    "agent-memory": {
      "command": "agent-memory",
      "env": {
        "MEMORY_STORE_PATH": "/path/to/your/store"
      }
    }
  }
}
```

## MCP Tools

- `write_memory(id, title, workspace, type, tags, body, relates_to=[], agent=None, source="conversation")` — create or update a memory
- `search_memory(workspace, tags=[], keywords=[], limit=10)` — filter by workspace, tags, keywords; returns ranked results
- `list_memories(workspace, type=None, status="active")` — lightweight listing for agent orientation at task start
- `archive_memory(id, workspace)` — retire a memory without deleting it

## Memory types

`decision` | `fact` | `preference` | `project` | `note`

## Store format

`{workspace}/{id}.md` — canonical markdown with YAML frontmatter  
`{workspace}/{id}.py` — auto-generated graphify sidecar (never edit directly)

## Workspaces

Memories are partitioned by workspace (a directory). Pass `workspace` to every tool call. Search is scoped to a single workspace.
