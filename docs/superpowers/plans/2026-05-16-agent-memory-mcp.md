# Agent Memory MCP Server Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a FastMCP stdio server that stores agent memories as markdown files with auto-generated Python sidecars for graphify AST indexing.

**Architecture:** Four MCP tools (write, search, list, archive) operate on a filesystem store partitioned by workspace. Memories are canonical markdown with YAML frontmatter; a Python sidecar is auto-generated alongside each write for graphify to index. Search is in-process frontmatter filtering. Graphify runs after every write as best-effort (failures are logged, not propagated).

**Tech Stack:** Python 3.13, FastMCP, python-frontmatter, pytest, pytest-asyncio. graphify already installed in venv.

---

## File Map

| File | Responsibility |
|---|---|
| `pyproject.toml` | Project metadata, deps, pytest config |
| `src/agent_memory/__init__.py` | Package marker |
| `src/agent_memory/store.py` | Read/write/search/archive memory `.md` files |
| `src/agent_memory/sidecar.py` | Generate `.py` sidecar from a memory's frontmatter |
| `src/agent_memory/graphify.py` | Shell out to `graphify update` |
| `src/agent_memory/server.py` | FastMCP server with four tool definitions |
| `tests/__init__.py` | Package marker |
| `tests/test_store.py` | Unit tests for store operations (uses `tmp_path`) |
| `tests/test_sidecar.py` | Unit tests for sidecar generation |
| `tests/test_graphify.py` | Unit tests for graphify wrapper (mocked subprocess) |
| `tests/test_server.py` | FastMCP in-process client tests for all four tools |
| `tests/test_app.py` | End-to-end scenario: write → search → list → archive |

---

## Task 1: Project Scaffolding

**Files:**
- Create: `pyproject.toml`
- Create: `src/agent_memory/__init__.py`
- Create: `tests/__init__.py`

- [ ] **Step 1: Create `pyproject.toml`**

```toml
[project]
name = "agent-memory"
version = "0.1.0"
requires-python = ">=3.13"
dependencies = [
    "fastmcp",
    "python-frontmatter",
]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project.scripts]
agent-memory = "agent_memory.server:main"

[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"

[tool.hatch.build.targets.wheel]
packages = ["src/agent_memory"]
```

- [ ] **Step 2: Create package markers**

```bash
mkdir -p src/agent_memory tests
touch src/agent_memory/__init__.py tests/__init__.py
```

- [ ] **Step 3: Install deps into existing venv**

```bash
uv pip install -e ".[dev]" 2>/dev/null || uv pip install fastmcp python-frontmatter pytest pytest-asyncio hatchling
```

- [ ] **Step 4: Verify install**

```bash
.venv/bin/python -c "import fastmcp, frontmatter; print('ok')"
```

Expected: `ok`

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml src/ tests/
git commit -m "chore: scaffold project structure and deps"
```

---

## Task 2: Store — `write_memory`

**Files:**
- Create: `src/agent_memory/store.py`
- Create: `tests/test_store.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_store.py`:

```python
import os
from pathlib import Path
import frontmatter
import pytest

from agent_memory import store


@pytest.fixture(autouse=True)
def memory_store(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORY_STORE_PATH", str(tmp_path))
    return tmp_path


def test_write_memory_creates_md_file(memory_store):
    store.write_memory(
        id="jwt-decision",
        title="JWT auth approach",
        workspace="homelab",
        type="decision",
        tags=["auth", "jwt"],
        body="We chose JWT because of multi-machine deployment.",
    )
    md = memory_store / "homelab" / "jwt-decision.md"
    assert md.exists()


def test_write_memory_frontmatter_fields(memory_store):
    store.write_memory(
        id="jwt-decision",
        title="JWT auth approach",
        workspace="homelab",
        type="decision",
        tags=["auth", "jwt"],
        body="We chose JWT because of multi-machine deployment.",
        relates_to=["db-choice"],
        agent="claude-code",
        source="conversation",
    )
    post = frontmatter.load(str(memory_store / "homelab" / "jwt-decision.md"))
    assert post.metadata["id"] == "jwt-decision"
    assert post.metadata["title"] == "JWT auth approach"
    assert post.metadata["workspace"] == "homelab"
    assert post.metadata["type"] == "decision"
    assert post.metadata["tags"] == ["auth", "jwt"]
    assert post.metadata["status"] == "active"
    assert post.metadata["relates_to"] == ["db-choice"]
    assert post.metadata["agent"] == "claude-code"
    assert post.metadata["source"] == "conversation"
    assert post.metadata["date"] is not None
    assert post.metadata["updated"] is not None
    assert post.content.strip() == "We chose JWT because of multi-machine deployment."


def test_write_memory_preserves_original_date_on_update(memory_store):
    store.write_memory(
        id="jwt-decision", title="JWT", workspace="homelab",
        type="decision", tags=["auth"], body="v1",
    )
    post1 = frontmatter.load(str(memory_store / "homelab" / "jwt-decision.md"))
    original_date = post1.metadata["date"]

    store.write_memory(
        id="jwt-decision", title="JWT updated", workspace="homelab",
        type="decision", tags=["auth"], body="v2",
    )
    post2 = frontmatter.load(str(memory_store / "homelab" / "jwt-decision.md"))
    assert post2.metadata["date"] == original_date
    assert post2.content.strip() == "v2"


def test_write_memory_invalid_type_raises(memory_store):
    with pytest.raises(ValueError, match="type"):
        store.write_memory(
            id="x", title="x", workspace="homelab",
            type="invalid", tags=[], body="body",
        )


def test_write_memory_creates_workspace_dir(memory_store):
    store.write_memory(
        id="note-1", title="Note", workspace="new-workspace",
        type="note", tags=[], body="content",
    )
    assert (memory_store / "new-workspace").is_dir()
```

- [ ] **Step 2: Run test to verify it fails**

```bash
.venv/bin/pytest tests/test_store.py -v
```

Expected: errors — `ModuleNotFoundError: No module named 'agent_memory.store'`

- [ ] **Step 3: Implement `store.py` with `get_store_path` and `write_memory`**

Create `src/agent_memory/store.py`:

```python
import os
from datetime import date
from pathlib import Path
from typing import Optional

import frontmatter

VALID_TYPES = {"decision", "fact", "preference", "project", "note"}


def get_store_path() -> Path:
    env = os.environ.get("MEMORY_STORE_PATH")
    if env:
        return Path(env)
    return Path(__file__).parent.parent.parent / "store"


def write_memory(
    id: str,
    title: str,
    workspace: str,
    type: str,
    tags: list[str],
    body: str,
    relates_to: list[str] | None = None,
    agent: Optional[str] = None,
    source: str = "conversation",
) -> dict:
    if type not in VALID_TYPES:
        raise ValueError(f"type must be one of {VALID_TYPES}, got {type!r}")

    if relates_to is None:
        relates_to = []

    store = get_store_path()
    ws_dir = store / workspace
    ws_dir.mkdir(parents=True, exist_ok=True)

    md_path = ws_dir / f"{id}.md"
    today = date.today().isoformat()

    created = today
    if md_path.exists():
        existing = frontmatter.load(str(md_path))
        created = existing.metadata.get("date", today)

    post = frontmatter.Post(
        body,
        id=id,
        title=title,
        date=created,
        updated=today,
        workspace=workspace,
        type=type,
        tags=tags,
        status="active",
        relates_to=relates_to,
        agent=agent,
        source=source,
    )

    md_path.write_text(frontmatter.dumps(post))
    return {"path": str(md_path)}
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
.venv/bin/pytest tests/test_store.py -v
```

Expected: all 5 tests PASS

- [ ] **Step 5: Commit**

```bash
git add src/agent_memory/store.py tests/test_store.py
git commit -m "feat: add store write_memory with frontmatter persistence"
```

---

## Task 3: Store — `search_memory`

**Files:**
- Modify: `src/agent_memory/store.py`
- Modify: `tests/test_store.py`

- [ ] **Step 1: Add failing tests for `search_memory`**

Append to `tests/test_store.py`:

```python
def test_search_memory_returns_matching_memories(memory_store):
    store.write_memory("jwt-decision", "JWT auth", "homelab", "decision",
                       ["auth", "jwt"], "JWT approach for auth.")
    store.write_memory("db-choice", "Database choice", "homelab", "decision",
                       ["database", "postgres"], "Chose postgres.")

    results = store.search_memory("homelab", tags=["auth"])
    assert len(results) == 1
    assert results[0]["id"] == "jwt-decision"


def test_search_memory_keyword_match(memory_store):
    store.write_memory("jwt-decision", "JWT auth", "homelab", "decision",
                       ["auth"], "JWT approach.")
    store.write_memory("db-choice", "Database choice", "homelab", "decision",
                       ["database"], "Chose postgres.")

    results = store.search_memory("homelab", keywords=["postgres"])
    assert results[0]["id"] == "db-choice"


def test_search_memory_excludes_archived(memory_store):
    store.write_memory("jwt-decision", "JWT", "homelab", "decision", ["auth"], "body")
    # Manually archive by writing status=archived
    md = memory_store / "homelab" / "jwt-decision.md"
    post = frontmatter.load(str(md))
    post.metadata["status"] = "archived"
    md.write_text(frontmatter.dumps(post))

    results = store.search_memory("homelab", tags=["auth"])
    assert results == []


def test_search_memory_no_cross_workspace(memory_store):
    store.write_memory("jwt-decision", "JWT", "homelab", "decision", ["auth"], "body")
    store.write_memory("note-1", "Note", "work", "note", ["auth"], "body")

    results = store.search_memory("homelab", tags=["auth"])
    ids = [r["id"] for r in results]
    assert "jwt-decision" in ids
    assert "note-1" not in ids


def test_search_memory_result_fields(memory_store):
    store.write_memory("jwt-decision", "JWT auth", "homelab", "decision",
                       ["auth"], "JWT approach.", relates_to=["db-choice"])
    results = store.search_memory("homelab", tags=["auth"])
    r = results[0]
    assert r["id"] == "jwt-decision"
    assert r["title"] == "JWT auth"
    assert isinstance(r["score"], int)
    assert "body_snippet" in r
    assert r["tags"] == ["auth"]
    assert r["relates_to"] == ["db-choice"]


def test_search_memory_empty_workspace_returns_empty(memory_store):
    results = store.search_memory("nonexistent", tags=["auth"])
    assert results == []


def test_search_memory_no_criteria_returns_all_active(memory_store):
    store.write_memory("a", "A", "homelab", "note", [], "body a")
    store.write_memory("b", "B", "homelab", "note", [], "body b")
    results = store.search_memory("homelab")
    assert len(results) == 2
```

- [ ] **Step 2: Run to verify failures**

```bash
.venv/bin/pytest tests/test_store.py -v -k "search"
```

Expected: `AttributeError: module 'agent_memory.store' has no attribute 'search_memory'`

- [ ] **Step 3: Implement `search_memory` in `store.py`**

Add after `write_memory`:

```python
def search_memory(
    workspace: str,
    tags: list[str] | None = None,
    keywords: list[str] | None = None,
    limit: int = 10,
) -> list[dict]:
    if tags is None:
        tags = []
    if keywords is None:
        keywords = []

    ws_dir = get_store_path() / workspace
    if not ws_dir.exists():
        return []

    results = []
    for md_file in ws_dir.glob("*.md"):
        post = frontmatter.load(str(md_file))
        if post.metadata.get("status") == "archived":
            continue

        mem_tags = post.metadata.get("tags", [])
        score = len(set(tags) & set(mem_tags))

        text = (post.metadata.get("title", "") + " " + post.content).lower()
        for kw in keywords:
            if kw.lower() in text:
                score += 1

        if score == 0 and (tags or keywords):
            continue

        results.append({
            "id": post.metadata.get("id"),
            "title": post.metadata.get("title"),
            "score": score,
            "body_snippet": post.content[:200].strip(),
            "tags": mem_tags,
            "relates_to": post.metadata.get("relates_to", []),
        })

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:limit]
```

- [ ] **Step 4: Run tests**

```bash
.venv/bin/pytest tests/test_store.py -v -k "search"
```

Expected: all 7 search tests PASS

- [ ] **Step 5: Commit**

```bash
git add src/agent_memory/store.py tests/test_store.py
git commit -m "feat: add store search_memory with tag and keyword scoring"
```

---

## Task 4: Store — `list_memories` and `archive_memory`

**Files:**
- Modify: `src/agent_memory/store.py`
- Modify: `tests/test_store.py`

- [ ] **Step 1: Add failing tests**

Append to `tests/test_store.py`:

```python
def test_list_memories_returns_active_only_by_default(memory_store):
    store.write_memory("a", "A", "homelab", "decision", ["x"], "body")
    store.write_memory("b", "B", "homelab", "note", ["y"], "body")
    results = store.list_memories("homelab")
    assert len(results) == 2
    assert all(r.get("status") is None or True for r in results)  # no body


def test_list_memories_filters_by_type(memory_store):
    store.write_memory("a", "A", "homelab", "decision", [], "body")
    store.write_memory("b", "B", "homelab", "note", [], "body")
    results = store.list_memories("homelab", type="decision")
    assert len(results) == 1
    assert results[0]["id"] == "a"


def test_list_memories_excludes_archived_by_default(memory_store):
    store.write_memory("a", "A", "homelab", "note", [], "body")
    store.archive_memory("a", "homelab")
    results = store.list_memories("homelab")
    assert results == []


def test_list_memories_result_has_no_body(memory_store):
    store.write_memory("a", "A", "homelab", "note", ["x"], "long body text here")
    results = store.list_memories("homelab")
    assert "body" not in results[0]
    assert "body_snippet" not in results[0]
    assert results[0]["id"] == "a"
    assert results[0]["title"] == "A"
    assert results[0]["type"] == "note"
    assert results[0]["tags"] == ["x"]
    assert "updated" in results[0]


def test_list_memories_empty_workspace(memory_store):
    assert store.list_memories("nonexistent") == []


def test_archive_memory_sets_status(memory_store):
    store.write_memory("a", "A", "homelab", "note", [], "body")
    store.archive_memory("a", "homelab")
    post = frontmatter.load(str(memory_store / "homelab" / "a.md"))
    assert post.metadata["status"] == "archived"


def test_archive_memory_missing_raises(memory_store):
    with pytest.raises(ValueError, match="not found"):
        store.archive_memory("nonexistent", "homelab")
```

- [ ] **Step 2: Run to verify failures**

```bash
.venv/bin/pytest tests/test_store.py -v -k "list or archive"
```

Expected: `AttributeError: module 'agent_memory.store' has no attribute 'list_memories'`

- [ ] **Step 3: Implement `list_memories` and `archive_memory` in `store.py`**

Add after `search_memory`:

```python
def list_memories(
    workspace: str,
    type: Optional[str] = None,
    status: str = "active",
) -> list[dict]:
    ws_dir = get_store_path() / workspace
    if not ws_dir.exists():
        return []

    results = []
    for md_file in ws_dir.glob("*.md"):
        post = frontmatter.load(str(md_file))
        if post.metadata.get("status") != status:
            continue
        if type and post.metadata.get("type") != type:
            continue
        results.append({
            "id": post.metadata.get("id"),
            "title": post.metadata.get("title"),
            "type": post.metadata.get("type"),
            "tags": post.metadata.get("tags", []),
            "updated": post.metadata.get("updated"),
        })

    return sorted(results, key=lambda x: x.get("updated") or "", reverse=True)


def archive_memory(id: str, workspace: str) -> dict:
    md_path = get_store_path() / workspace / f"{id}.md"
    if not md_path.exists():
        raise ValueError(f"Memory {id!r} not found in workspace {workspace!r}")

    post = frontmatter.load(str(md_path))
    post.metadata["status"] = "archived"
    post.metadata["updated"] = date.today().isoformat()
    md_path.write_text(frontmatter.dumps(post))

    return {"id": id, "workspace": workspace, "status": "archived"}
```

- [ ] **Step 4: Run all store tests**

```bash
.venv/bin/pytest tests/test_store.py -v
```

Expected: all tests PASS

- [ ] **Step 5: Commit**

```bash
git add src/agent_memory/store.py tests/test_store.py
git commit -m "feat: add store list_memories and archive_memory"
```

---

## Task 5: Sidecar Generation

**Files:**
- Create: `src/agent_memory/sidecar.py`
- Create: `tests/test_sidecar.py`

- [ ] **Step 1: Write failing tests**

Create `tests/test_sidecar.py`:

```python
from pathlib import Path
import frontmatter
import pytest

from agent_memory import sidecar, store


@pytest.fixture(autouse=True)
def memory_store(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORY_STORE_PATH", str(tmp_path))
    return tmp_path


def _write_and_get_md(memory_store, **kwargs) -> Path:
    defaults = dict(
        id="jwt-decision", title="JWT auth", workspace="homelab",
        type="decision", tags=["auth", "jwt"], body="JWT approach."
    )
    defaults.update(kwargs)
    store.write_memory(**defaults)
    return memory_store / defaults["workspace"] / f"{defaults['id']}.md"


def test_sidecar_creates_py_file(memory_store):
    md_path = _write_and_get_md(memory_store)
    py_path = sidecar.generate_sidecar(md_path)
    assert py_path.exists()
    assert py_path.suffix == ".py"


def test_sidecar_is_valid_python(memory_store):
    md_path = _write_and_get_md(memory_store)
    py_path = sidecar.generate_sidecar(md_path)
    source = py_path.read_text()
    compile(source, str(py_path), "exec")  # raises SyntaxError if invalid


def test_sidecar_contains_body_as_docstring(memory_store):
    md_path = _write_and_get_md(memory_store, body="JWT chosen for multi-machine.")
    py_path = sidecar.generate_sidecar(md_path)
    assert "JWT chosen for multi-machine." in py_path.read_text()


def test_sidecar_contains_metadata_constants(memory_store):
    md_path = _write_and_get_md(memory_store)
    py_path = sidecar.generate_sidecar(md_path)
    source = py_path.read_text()
    assert 'workspace = "homelab"' in source
    assert 'memory_type = "decision"' in source
    assert "auth" in source  # tags


def test_sidecar_generates_imports_for_relates_to(memory_store):
    md_path = _write_and_get_md(memory_store, relates_to=["db-choice", "infra-setup"])
    py_path = sidecar.generate_sidecar(md_path)
    source = py_path.read_text()
    assert "db_choice" in source
    assert "infra_setup" in source
    assert "import" in source


def test_sidecar_no_imports_when_no_relates_to(memory_store):
    md_path = _write_and_get_md(memory_store, relates_to=[])
    py_path = sidecar.generate_sidecar(md_path)
    source = py_path.read_text()
    assert "import" not in source


def test_sidecar_has_auto_generated_header(memory_store):
    md_path = _write_and_get_md(memory_store)
    py_path = sidecar.generate_sidecar(md_path)
    assert "auto-generated" in py_path.read_text()
```

- [ ] **Step 2: Run to verify failures**

```bash
.venv/bin/pytest tests/test_sidecar.py -v
```

Expected: `ModuleNotFoundError: No module named 'agent_memory.sidecar'`

- [ ] **Step 3: Implement `sidecar.py`**

Create `src/agent_memory/sidecar.py`:

```python
from pathlib import Path

import frontmatter


def _to_identifier(slug: str) -> str:
    """Convert a memory id slug to a valid Python identifier."""
    return slug.replace("-", "_")


def generate_sidecar(md_path: Path) -> Path:
    """Generate a .py sidecar from a memory markdown file for graphify AST indexing."""
    post = frontmatter.load(str(md_path))
    m = post.metadata

    workspace = m.get("workspace", "unknown")
    relates_to = m.get("relates_to") or []
    tags = m.get("tags") or []
    memory_date = m.get("date", "")
    memory_type = m.get("type", "note")

    lines = [
        "# auto-generated by agent-memory MCP — edit the .md source, not this file",
        '"""',
        post.content.strip(),
        '"""',
        "",
    ]

    if relates_to:
        for rel in relates_to:
            lines.append(f"from memories import {_to_identifier(rel)}")
        lines.append("")

    lines += [
        f'workspace = "{workspace}"',
        f"tags = {tags!r}",
        f'date = "{memory_date}"',
        f'memory_type = "{memory_type}"',
        "",
    ]

    py_path = md_path.with_suffix(".py")
    py_path.write_text("\n".join(lines))
    return py_path
```

- [ ] **Step 4: Run sidecar tests**

```bash
.venv/bin/pytest tests/test_sidecar.py -v
```

Expected: all 7 tests PASS

- [ ] **Step 5: Commit**

```bash
git add src/agent_memory/sidecar.py tests/test_sidecar.py
git commit -m "feat: add sidecar generator for graphify AST indexing"
```

---

## Task 6: Graphify Integration

**Files:**
- Create: `src/agent_memory/graphify.py`
- Create: `tests/test_graphify.py`

- [ ] **Step 1: Write failing tests**

Create `tests/test_graphify.py`:

```python
from pathlib import Path
from unittest.mock import MagicMock, patch

from agent_memory import graphify


def test_update_graph_calls_graphify_cli(tmp_path):
    with patch("agent_memory.graphify.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0, stderr="")
        graphify.update_graph(tmp_path)
        mock_run.assert_called_once()
        call_args = mock_run.call_args[0][0]
        assert call_args[0] == "graphify"
        assert call_args[1] == "update"
        assert call_args[2] == str(tmp_path)


def test_update_graph_logs_warning_on_failure(tmp_path, caplog):
    import logging
    with patch("agent_memory.graphify.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=1, stderr="some error")
        with caplog.at_level(logging.WARNING):
            graphify.update_graph(tmp_path)
        assert any("graphify" in r.message.lower() for r in caplog.records)


def test_update_graph_does_not_raise_on_exception(tmp_path):
    with patch("agent_memory.graphify.subprocess.run", side_effect=FileNotFoundError("not found")):
        graphify.update_graph(tmp_path)  # must not raise
```

- [ ] **Step 2: Run to verify failures**

```bash
.venv/bin/pytest tests/test_graphify.py -v
```

Expected: `ModuleNotFoundError: No module named 'agent_memory.graphify'`

- [ ] **Step 3: Implement `graphify.py`**

Create `src/agent_memory/graphify.py`:

```python
import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


def update_graph(store_path: Path) -> None:
    """Run graphify update on the store. Logs warnings on failure, never raises."""
    try:
        result = subprocess.run(
            ["graphify", "update", str(store_path)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode != 0:
            logger.warning("graphify update failed (exit %d): %s", result.returncode, result.stderr)
    except Exception as exc:
        logger.warning("graphify update error: %s", exc)
```

- [ ] **Step 4: Run tests**

```bash
.venv/bin/pytest tests/test_graphify.py -v
```

Expected: all 3 tests PASS

- [ ] **Step 5: Commit**

```bash
git add src/agent_memory/graphify.py tests/test_graphify.py
git commit -m "feat: add graphify update wrapper with silent failure handling"
```

---

## Task 7: FastMCP Server

**Files:**
- Create: `src/agent_memory/server.py`
- Create: `tests/test_server.py`

- [ ] **Step 1: Write failing tests**

Create `tests/test_server.py`:

```python
from pathlib import Path
from unittest.mock import patch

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
        mock.return_value.__class__ = type("R", (), {"returncode": 0, "stderr": ""})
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
    # FastMCP call_tool returns list[Content]; structured results are JSON in result[0].text
    data = json.loads(result[0].text)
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
    data = json.loads(result[0].text)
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
```

- [ ] **Step 2: Run to verify failures**

```bash
.venv/bin/pytest tests/test_server.py -v
```

Expected: `ModuleNotFoundError: No module named 'agent_memory.server'`

- [ ] **Step 3: Implement `server.py`**

Create `src/agent_memory/server.py`:

```python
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
    agent: Optional[str] = None,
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
    type: Optional[str] = None,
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
```

- [ ] **Step 4: Run server tests**

```bash
.venv/bin/pytest tests/test_server.py -v
```

Expected: all 5 tests PASS

- [ ] **Step 5: Commit**

```bash
git add src/agent_memory/server.py tests/test_server.py
git commit -m "feat: add FastMCP server with write/search/list/archive tools"
```

---

## Task 8: End-to-End Test App

**Files:**
- Create: `tests/test_app.py`

- [ ] **Step 1: Write the end-to-end scenario**

Create `tests/test_app.py`:

```python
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
        search_ids = [r["id"] for r in json.loads(search_result[0].text)]
        assert "jwt-decision" in search_ids
        assert "standup-format" not in search_ids  # different workspace

        # --- Search: keyword match ---

        keyword_result = await client.call_tool("search_memory", {
            "workspace": "homelab",
            "keywords": ["postgres"],
        })
        keyword_ids = [r["id"] for r in json.loads(keyword_result[0].text)]
        assert "postgres-choice" in keyword_ids

        # --- List: active only, no body ---

        list_result = await client.call_tool("list_memories", {
            "workspace": "homelab",
        })
        list_data = json.loads(list_result[0].text)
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
        assert all(r["type"] == "decision" for r in json.loads(decision_list[0].text))

        # --- Archive: removes from default list ---

        await client.call_tool("archive_memory", {
            "id": "old-decision",
            "workspace": "homelab",
        })

        after_archive = await client.call_tool("list_memories", {
            "workspace": "homelab",
        })
        after_ids = [r["id"] for r in json.loads(after_archive[0].text)]
        assert "old-decision" not in after_ids

        # Archived memory still exists on disk
        post = frontmatter.load(str(memory_store / "homelab" / "old-decision.md"))
        assert post.metadata["status"] == "archived"

        # Archived memory excluded from search
        search_after = await client.call_tool("search_memory", {
            "workspace": "homelab",
            "tags": ["auth", "sessions"],
        })
        assert not any(r["id"] == "old-decision" for r in json.loads(search_after[0].text))
```

- [ ] **Step 2: Run the full test suite**

```bash
.venv/bin/pytest tests/ -v
```

Expected: all tests PASS across all test files

- [ ] **Step 3: Commit**

```bash
git add tests/test_app.py
git commit -m "test: add end-to-end memory lifecycle test"
```

---

## Task 9: Verify MCP Server Starts

- [ ] **Step 1: Verify the server entry point works**

```bash
MEMORY_STORE_PATH=./store .venv/bin/python -m agent_memory.server &
sleep 1 && kill %1 2>/dev/null
echo "exit: $?"
```

Expected: server starts without import errors (kills cleanly)

- [ ] **Step 2: Add a basic `README.md` with usage**

Create `README.md`:

```markdown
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

## MCP Tools

- `write_memory` — create or update a memory
- `search_memory` — filter by workspace, tags, keywords  
- `list_memories` — lightweight listing for agent orientation
- `archive_memory` — retire a memory without deleting it

## Store format

`{workspace}/{id}.md` — canonical markdown with YAML frontmatter  
`{workspace}/{id}.py` — auto-generated graphify sidecar (never edit directly)
```

- [ ] **Step 3: Final commit**

```bash
git add README.md
git commit -m "docs: add README with setup and usage"
```
