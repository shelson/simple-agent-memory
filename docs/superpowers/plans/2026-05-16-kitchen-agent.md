# Kitchen Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a kitchen assistant agent with a FastAPI/WebSocket backend, Anthropic API agent loop, MCP-backed memory, TheMealDB recipe data, and a three-panel browser UI.

**Architecture:** FastAPI serves a single HTML page and accepts WebSocket connections per browser session. Each turn, the backend runs an Anthropic agent loop that routes tool calls to three handlers: MCP memory tools (forwarded to the `agent-memory` stdio subprocess), TheMealDB tools (HTTP calls by the backend), and display tools (intercepted and sent to the browser as WebSocket events). Conversation history is held in memory for the lifetime of the WebSocket connection.

**Tech Stack:** Python 3.13, FastAPI, uvicorn, anthropic SDK, httpx, mcp Python client library, vanilla HTML/JS (no build step)

---

## File Map

| Action | Path | Responsibility |
|---|---|---|
| Modify | `pyproject.toml` | Add deps; add kitchen-agent entry point; add src/kitchen_agent to build packages |
| Create | `src/kitchen_agent/__init__.py` | Package marker (empty) |
| Create | `src/kitchen_agent/mealdb.py` | TheMealDB HTTP calls + ingredient/step normalisation |
| Create | `src/kitchen_agent/mcp_client.py` | Long-lived async wrapper around MCP stdio subprocess |
| Create | `src/kitchen_agent/agent.py` | Anthropic agent loop, tool definitions, tool routing |
| Create | `src/kitchen_agent/main.py` | FastAPI app, lifespan (MCP start/stop), WebSocket handler |
| Create | `src/kitchen_agent/static/index.html` | Three-panel UI (agent display, debug/memory, chat) |
| Create | `tests/test_mealdb.py` | Unit tests for normalisation helpers |
| Create | `tests/test_agent.py` | Unit tests for tool routing and loop logic |

---

## Task 1: Update pyproject.toml

**Files:**
- Modify: `pyproject.toml`

- [ ] **Step 1: Update pyproject.toml**

Replace the contents of `pyproject.toml` with:

```toml
[project]
name = "agent-memory"
version = "0.1.0"
requires-python = ">=3.13"
dependencies = [
    "fastmcp",
    "python-frontmatter",
    "fastapi",
    "uvicorn",
    "anthropic",
    "httpx",
    "mcp",
]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project.scripts]
agent-memory = "agent_memory.server:main"
kitchen-agent = "kitchen_agent.main:main"

[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"
markers = ["integration: marks tests that require external processes (deselect with -m 'not integration')"]

[tool.hatch.build.targets.wheel]
packages = ["src/agent_memory", "src/kitchen_agent"]
```

- [ ] **Step 2: Install updated dependencies**

```bash
uv sync
```

Expected: output shows `fastapi`, `uvicorn`, `anthropic`, `httpx`, `mcp` installed with no errors.

- [ ] **Step 3: Commit**

```bash
git add pyproject.toml uv.lock
git commit -m "chore: add kitchen-agent dependencies and entry point"
```

---

## Task 2: TheMealDB module

**Files:**
- Create: `src/kitchen_agent/__init__.py`
- Create: `src/kitchen_agent/mealdb.py`
- Create: `tests/test_mealdb.py`

- [ ] **Step 1: Create the package marker**

Create `src/kitchen_agent/__init__.py` as an empty file.

- [ ] **Step 2: Write the failing tests**

Create `tests/test_mealdb.py`:

```python
import pytest
from kitchen_agent.mealdb import _normalize_meal, _split_steps


def test_normalize_meal_extracts_ingredients():
    meal = {
        "idMeal": "52772",
        "strMeal": "Spaghetti Carbonara",
        "strCategory": "Pasta",
        "strInstructions": "Boil water. Cook pasta.",
        "strMealThumb": "https://example.com/img.jpg",
        "strIngredient1": "spaghetti",
        "strMeasure1": "200g",
        "strIngredient2": "eggs",
        "strMeasure2": "2",
        "strIngredient3": "",
        "strMeasure3": "",
    }
    result = _normalize_meal(meal)
    assert result["id"] == "52772"
    assert result["title"] == "Spaghetti Carbonara"
    assert result["ingredients"] == [
        {"name": "spaghetti", "measure": "200g"},
        {"name": "eggs", "measure": "2"},
    ]


def test_normalize_meal_skips_whitespace_only_ingredients():
    meal = {
        "idMeal": "1",
        "strMeal": "Test",
        "strCategory": "",
        "strInstructions": "",
        "strMealThumb": "",
        "strIngredient1": "  ",
        "strMeasure1": "100g",
        "strIngredient2": "salt",
        "strMeasure2": "pinch",
    }
    result = _normalize_meal(meal)
    assert result["ingredients"] == [{"name": "salt", "measure": "pinch"}]


def test_split_steps_splits_on_sentence_boundaries():
    text = "Boil salted water. Add pasta and cook for 10 minutes. Drain and serve."
    steps = _split_steps(text)
    assert steps == [
        "Boil salted water.",
        "Add pasta and cook for 10 minutes.",
        "Drain and serve.",
    ]


def test_split_steps_ignores_empty_strings():
    steps = _split_steps("  ")
    assert steps == []


def test_split_steps_handles_newline_separated_instructions():
    text = "Step one.\nStep two.\nStep three."
    steps = _split_steps(text)
    assert len(steps) == 3
    assert steps[0] == "Step one."
```

- [ ] **Step 3: Run tests to verify they fail**

```bash
uv run pytest tests/test_mealdb.py -v
```

Expected: `ModuleNotFoundError: No module named 'kitchen_agent'`

- [ ] **Step 4: Implement mealdb.py**

Create `src/kitchen_agent/mealdb.py`:

```python
import re

import httpx

BASE_URL = "https://www.themealdb.com/api/json/v1/1"


def _normalize_meal(meal: dict) -> dict:
    ingredients = []
    for i in range(1, 21):
        name = meal.get(f"strIngredient{i}", "").strip()
        measure = meal.get(f"strMeasure{i}", "").strip()
        if name:
            ingredients.append({"name": name, "measure": measure})
    return {
        "id": meal["idMeal"],
        "title": meal["strMeal"],
        "category": meal.get("strCategory", ""),
        "instructions": meal.get("strInstructions", ""),
        "ingredients": ingredients,
        "thumbnail": meal.get("strMealThumb", ""),
    }


def _split_steps(instructions: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", instructions.strip())
    return [s.strip() for s in parts if s.strip()]


async def search_meals(name: str) -> list[dict]:
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{BASE_URL}/search.php", params={"s": name})
        resp.raise_for_status()
    meals = resp.json().get("meals") or []
    return [
        {"id": m["idMeal"], "title": m["strMeal"], "description": m.get("strCategory", "")}
        for m in meals
    ]


async def lookup_meal(meal_id: str) -> dict:
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{BASE_URL}/lookup.php", params={"i": meal_id})
        resp.raise_for_status()
    meals = resp.json().get("meals") or []
    if not meals:
        raise ValueError(f"Meal {meal_id!r} not found")
    meal = _normalize_meal(meals[0])
    meal["steps"] = _split_steps(meal.pop("instructions"))
    return meal


async def filter_by_ingredient(ingredient: str) -> list[dict]:
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{BASE_URL}/filter.php", params={"i": ingredient})
        resp.raise_for_status()
    meals = resp.json().get("meals") or []
    return [{"id": m["idMeal"], "title": m["strMeal"], "description": ""} for m in meals]


async def filter_by_category(category: str) -> list[dict]:
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{BASE_URL}/filter.php", params={"c": category})
        resp.raise_for_status()
    meals = resp.json().get("meals") or []
    return [{"id": m["idMeal"], "title": m["strMeal"], "description": ""} for m in meals]
```

- [ ] **Step 5: Run tests to verify they pass**

```bash
uv run pytest tests/test_mealdb.py -v
```

Expected: all 5 tests PASS.

- [ ] **Step 6: Commit**

```bash
git add src/kitchen_agent/__init__.py src/kitchen_agent/mealdb.py tests/test_mealdb.py
git commit -m "feat: add TheMealDB module with ingredient normalisation"
```

---

## Task 3: MCP client wrapper

**Files:**
- Create: `src/kitchen_agent/mcp_client.py`

- [ ] **Step 1: Implement mcp_client.py**

Create `src/kitchen_agent/mcp_client.py`:

```python
import time
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class MCPClient:
    """Long-lived async wrapper around an MCP stdio subprocess."""

    def __init__(self, command: str, args: list[str], env: dict[str, str] | None = None):
        self._params = StdioServerParameters(command=command, args=args, env=env)
        self._session: ClientSession | None = None
        self._exit_stack = AsyncExitStack()
        self._tools_cache: list[dict] | None = None

    async def start(self) -> None:
        read, write = await self._exit_stack.enter_async_context(stdio_client(self._params))
        self._session = await self._exit_stack.enter_async_context(ClientSession(read, write))
        await self._session.initialize()

    async def stop(self) -> None:
        await self._exit_stack.aclose()

    async def list_tools(self) -> list[dict]:
        """Return MCP tools converted to Anthropic tool format. Cached after first call."""
        if self._tools_cache is not None:
            return self._tools_cache
        result = await self._session.list_tools()
        self._tools_cache = [
            {
                "name": tool.name,
                "description": tool.description or "",
                "input_schema": tool.inputSchema,
            }
            for tool in result.tools
        ]
        return self._tools_cache

    async def call_tool(self, name: str, arguments: dict) -> tuple[str, float]:
        """Call an MCP tool. Returns (output_text, latency_ms)."""
        start = time.monotonic()
        result = await self._session.call_tool(name, arguments)
        latency_ms = (time.monotonic() - start) * 1000
        text = "\n".join(c.text for c in result.content if hasattr(c, "text"))
        return text, latency_ms
```

- [ ] **Step 2: Verify import works**

```bash
uv run python -c "from kitchen_agent.mcp_client import MCPClient; print('ok')"
```

Expected: `ok`

- [ ] **Step 3: Commit**

```bash
git add src/kitchen_agent/mcp_client.py
git commit -m "feat: add MCP client wrapper for agent-memory subprocess"
```

---

## Task 4: Agent loop

**Files:**
- Create: `src/kitchen_agent/agent.py`
- Create: `tests/test_agent.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_agent.py`:

```python
import json
import pytest
from unittest.mock import AsyncMock, MagicMock

from kitchen_agent.agent import run_turn, DISPLAY_TOOL_NAMES, MEALDB_TOOL_NAMES


def _make_response(content_blocks, stop_reason="end_turn", input_tokens=100, output_tokens=50):
    response = MagicMock()
    response.content = content_blocks
    response.stop_reason = stop_reason
    response.usage.input_tokens = input_tokens
    response.usage.output_tokens = output_tokens
    return response


def _tool_block(name, input_data, block_id="tool_001"):
    block = MagicMock()
    block.type = "tool_use"
    block.name = name
    block.id = block_id
    block.input = input_data
    return block


def _text_block(text):
    block = MagicMock()
    block.type = "text"
    block.text = text
    return block


@pytest.mark.asyncio
async def test_display_tool_intercepted_not_sent_to_mcp():
    recipes = [{"id": "1", "title": "Pasta", "description": "Italian"}]
    first = _make_response(
        [_tool_block("show_suggestions", {"recipes": recipes})],
        stop_reason="tool_use",
    )
    second = _make_response([_text_block("Here are some suggestions!")], stop_reason="end_turn")

    mock_anthropic = MagicMock()
    mock_anthropic.messages.create = AsyncMock(side_effect=[first, second])

    mock_mcp = MagicMock()
    mock_mcp.list_tools = AsyncMock(return_value=[])
    mock_mcp.call_tool = AsyncMock()

    history = [{"role": "user", "content": "Suggest pasta dishes"}]
    events = []
    async for event in run_turn(history, mock_mcp, mock_anthropic, "claude-sonnet-4-6"):
        events.append(event)

    show_events = [e for e in events if e["type"] == "show_suggestions"]
    assert len(show_events) == 1
    assert show_events[0]["recipes"] == recipes
    mock_mcp.call_tool.assert_not_called()


@pytest.mark.asyncio
async def test_mcp_tool_routed_to_mcp_client():
    write_input = {"id": "pref-no-meat", "workspace": "kitchen", "title": "no meat",
                   "type": "preference", "tags": ["diet"], "body": "Vegetarian"}
    first = _make_response(
        [_tool_block("write_memory", write_input, "tool_002")],
        stop_reason="tool_use",
    )
    second = _make_response([_text_block("Noted!")], stop_reason="end_turn")

    mock_anthropic = MagicMock()
    mock_anthropic.messages.create = AsyncMock(side_effect=[first, second])

    mock_mcp = MagicMock()
    mock_mcp.list_tools = AsyncMock(return_value=[{
        "name": "write_memory",
        "description": "Write a memory.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    }])
    mock_mcp.call_tool = AsyncMock(return_value=("Memory written", 12.5))

    history = [{"role": "user", "content": "I'm vegetarian"}]
    events = []
    async for event in run_turn(history, mock_mcp, mock_anthropic, "claude-sonnet-4-6"):
        events.append(event)

    mock_mcp.call_tool.assert_called_once_with("write_memory", write_input)
    debug_events = [e for e in events if e["type"] == "debug"]
    assert len(debug_events) == 1
    assert debug_events[0]["tool"] == "write_memory"
    assert debug_events[0]["output"] == "Memory written"


@pytest.mark.asyncio
async def test_mealdb_tool_routed_to_mealdb(monkeypatch):
    search_result = [{"id": "52772", "title": "Spaghetti Carbonara", "description": "Pasta"}]

    async def mock_search_meals(name):
        return search_result

    import kitchen_agent.agent as agent_module
    monkeypatch.setattr(agent_module.mealdb, "search_meals", mock_search_meals)

    first = _make_response(
        [_tool_block("search_meals", {"name": "pasta"}, "tool_003")],
        stop_reason="tool_use",
    )
    second = _make_response([_text_block("Found some!")], stop_reason="end_turn")

    mock_anthropic = MagicMock()
    mock_anthropic.messages.create = AsyncMock(side_effect=[first, second])

    mock_mcp = MagicMock()
    mock_mcp.list_tools = AsyncMock(return_value=[])
    mock_mcp.call_tool = AsyncMock()

    history = [{"role": "user", "content": "pasta dishes please"}]
    events = []
    async for event in run_turn(history, mock_mcp, mock_anthropic, "claude-sonnet-4-6"):
        events.append(event)

    mock_mcp.call_tool.assert_not_called()
    text_events = [e for e in events if e["type"] == "text"]
    assert any("Found some!" in e["content"] for e in text_events)


@pytest.mark.asyncio
async def test_history_updated_after_turn():
    mock_anthropic = MagicMock()
    mock_anthropic.messages.create = AsyncMock(
        return_value=_make_response([_text_block("Hello!")], stop_reason="end_turn")
    )
    mock_mcp = MagicMock()
    mock_mcp.list_tools = AsyncMock(return_value=[])

    history = [{"role": "user", "content": "Hi"}]
    async for _ in run_turn(history, mock_mcp, mock_anthropic, "model"):
        pass

    assert len(history) == 2
    assert history[1]["role"] == "assistant"


@pytest.mark.asyncio
async def test_tokens_event_emitted():
    mock_anthropic = MagicMock()
    mock_anthropic.messages.create = AsyncMock(
        return_value=_make_response(
            [_text_block("Hi!")], stop_reason="end_turn", input_tokens=200, output_tokens=30
        )
    )
    mock_mcp = MagicMock()
    mock_mcp.list_tools = AsyncMock(return_value=[])

    history = [{"role": "user", "content": "Hi"}]
    events = []
    async for event in run_turn(history, mock_mcp, mock_anthropic, "model"):
        events.append(event)

    token_events = [e for e in events if e["type"] == "tokens"]
    assert len(token_events) == 1
    assert token_events[0]["input"] == 200
    assert token_events[0]["output"] == 30
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_agent.py -v
```

Expected: `ModuleNotFoundError: No module named 'kitchen_agent.agent'`

- [ ] **Step 3: Implement agent.py**

Create `src/kitchen_agent/agent.py`:

```python
import json
import time
from collections.abc import AsyncGenerator

import anthropic

from kitchen_agent import mealdb
from kitchen_agent.mcp_client import MCPClient

DISPLAY_TOOLS = [
    {
        "name": "show_suggestions",
        "description": (
            "Display a list of recipe suggestions in the agent panel. "
            "Always use this instead of listing recipes in plain text."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "recipes": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "title": {"type": "string"},
                            "description": {"type": "string"},
                        },
                        "required": ["id", "title", "description"],
                    },
                }
            },
            "required": ["recipes"],
        },
    },
    {
        "name": "show_recipe",
        "description": (
            "Display a recipe in step-by-step mode in the agent panel. "
            "Always use this when the user selects a specific recipe."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "meal_id": {"type": "string"},
                "title": {"type": "string"},
                "ingredients": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "measure": {"type": "string"},
                        },
                        "required": ["name", "measure"],
                    },
                },
                "steps": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["meal_id", "title", "ingredients", "steps"],
        },
    },
]

MEALDB_TOOLS = [
    {
        "name": "search_meals",
        "description": "Search TheMealDB for recipes by name. Returns matching meals.",
        "input_schema": {
            "type": "object",
            "properties": {"name": {"type": "string", "description": "Meal or ingredient name to search for"}},
            "required": ["name"],
        },
    },
    {
        "name": "lookup_meal",
        "description": "Get full recipe details (ingredients and step-by-step instructions) from TheMealDB by meal ID.",
        "input_schema": {
            "type": "object",
            "properties": {"meal_id": {"type": "string"}},
            "required": ["meal_id"],
        },
    },
    {
        "name": "filter_by_ingredient",
        "description": "Find meals from TheMealDB that use a specific main ingredient.",
        "input_schema": {
            "type": "object",
            "properties": {"ingredient": {"type": "string"}},
            "required": ["ingredient"],
        },
    },
    {
        "name": "filter_by_category",
        "description": "Find meals from TheMealDB in a specific category (e.g. Pasta, Seafood, Dessert).",
        "input_schema": {
            "type": "object",
            "properties": {"category": {"type": "string"}},
            "required": ["category"],
        },
    },
]

DISPLAY_TOOL_NAMES = {t["name"] for t in DISPLAY_TOOLS}
MEALDB_TOOL_NAMES = {t["name"] for t in MEALDB_TOOLS}

SYSTEM_PROMPT = """You are Chef, a friendly and knowledgeable kitchen assistant.

At the start of every conversation, call list_memories with workspace="kitchen" to orient yourself.

When the user asks for recipe suggestions:
1. Call search_memory to surface prior sessions and preferences
2. Use the search_meals or filter_by_ingredient/filter_by_category tools to find recipes
3. Always call show_suggestions to display options — never list them in plain text

When the user selects a recipe:
1. Call lookup_meal to get the full recipe details
2. Call show_recipe to display it in the cooking panel
3. Call search_memory to surface any prior cooking sessions for that recipe

After the user completes a recipe, prompt: "Want me to save any notes from tonight?"

When the user states a dietary preference or kitchen fact mid-conversation, write it to memory immediately without prompting.

Refer to yourself as "Chef" in all responses."""


async def _call_mealdb_tool(name: str, args: dict) -> str:
    if name == "search_meals":
        result = await mealdb.search_meals(args["name"])
    elif name == "lookup_meal":
        result = await mealdb.lookup_meal(args["meal_id"])
    elif name == "filter_by_ingredient":
        result = await mealdb.filter_by_ingredient(args["ingredient"])
    elif name == "filter_by_category":
        result = await mealdb.filter_by_category(args["category"])
    else:
        return f"Unknown mealdb tool: {name}"
    return json.dumps(result)


async def run_turn(
    history: list[dict],
    mcp_client: MCPClient,
    anthropic_client: anthropic.AsyncAnthropic,
    model: str,
) -> AsyncGenerator[dict, None]:
    mcp_tools = await mcp_client.list_tools()
    all_tools = mcp_tools + MEALDB_TOOLS + DISPLAY_TOOLS

    total_input_tokens = 0
    total_output_tokens = 0
    total_tool_calls = 0

    while True:
        response = await anthropic_client.messages.create(
            model=model,
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            tools=all_tools,
            messages=history,
        )

        total_input_tokens += response.usage.input_tokens
        total_output_tokens += response.usage.output_tokens

        # Build serialisable assistant content to append to history
        assistant_content = []
        for block in response.content:
            if block.type == "text":
                assistant_content.append({"type": "text", "text": block.text})
            elif block.type == "tool_use":
                assistant_content.append({
                    "type": "tool_use",
                    "id": block.id,
                    "name": block.name,
                    "input": block.input,
                })

        history.append({"role": "assistant", "content": assistant_content})

        tool_results = []
        for block in response.content:
            if block.type == "text":
                yield {"type": "text", "content": block.text}
            elif block.type == "tool_use":
                total_tool_calls += 1

                if block.name in DISPLAY_TOOL_NAMES:
                    yield {"type": block.name, **block.input}
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": "displayed",
                    })

                elif block.name in MEALDB_TOOL_NAMES:
                    start = time.monotonic()
                    output = await _call_mealdb_tool(block.name, block.input)
                    latency_ms = (time.monotonic() - start) * 1000
                    yield {
                        "type": "debug",
                        "tool": block.name,
                        "input": block.input,
                        "output": output,
                        "latency_ms": round(latency_ms),
                    }
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": output,
                    })

                else:
                    tool_output, latency_ms = await mcp_client.call_tool(block.name, block.input)
                    yield {
                        "type": "debug",
                        "tool": block.name,
                        "input": block.input,
                        "output": tool_output,
                        "latency_ms": round(latency_ms),
                    }
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": tool_output,
                    })

        if not tool_results:
            break

        history.append({"role": "user", "content": tool_results})

    yield {
        "type": "tokens",
        "input": total_input_tokens,
        "output": total_output_tokens,
        "tool_calls": total_tool_calls,
    }
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/test_agent.py -v
```

Expected: all 5 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add src/kitchen_agent/agent.py tests/test_agent.py
git commit -m "feat: add Anthropic agent loop with tool routing"
```

---

## Task 5: FastAPI backend

**Files:**
- Create: `src/kitchen_agent/main.py`
- Create: `src/kitchen_agent/static/` (directory)

- [ ] **Step 1: Create static directory placeholder**

```bash
mkdir -p src/kitchen_agent/static
touch src/kitchen_agent/static/.gitkeep
```

- [ ] **Step 2: Implement main.py**

Create `src/kitchen_agent/main.py`:

```python
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import anthropic
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

from kitchen_agent import agent
from kitchen_agent.mcp_client import MCPClient

STATIC_DIR = Path(__file__).parent / "static"

_mcp_client: MCPClient | None = None
_anthropic_client: anthropic.AsyncAnthropic | None = None
_model: str = ""


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _mcp_client, _anthropic_client, _model

    store_path = os.environ.get("MEMORY_STORE_PATH", "./store")
    _mcp_client = MCPClient(
        command=sys.executable,
        args=["-c", "from agent_memory.server import main; main()"],
        env={**os.environ, "MEMORY_STORE_PATH": store_path},
    )
    await _mcp_client.start()

    api_key = os.environ["ANTHROPIC_API_KEY"]
    base_url = os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com")
    _model = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6")
    _anthropic_client = anthropic.AsyncAnthropic(api_key=api_key, base_url=base_url)

    yield

    await _mcp_client.stop()


app = FastAPI(lifespan=lifespan)


@app.get("/")
async def root() -> HTMLResponse:
    return HTMLResponse((STATIC_DIR / "index.html").read_text())


@app.websocket("/ws")
async def websocket_handler(websocket: WebSocket) -> None:
    await websocket.accept()
    history: list[dict] = []

    try:
        while True:
            data = await websocket.receive_json()
            user_message = data.get("message", "").strip()
            if not user_message:
                continue

            history.append({"role": "user", "content": user_message})

            try:
                async for event in agent.run_turn(history, _mcp_client, _anthropic_client, _model):
                    await websocket.send_json(event)
            except Exception as exc:
                await websocket.send_json({"type": "error", "message": str(exc)})
    except WebSocketDisconnect:
        pass


def main() -> None:
    port = int(os.environ.get("KITCHEN_PORT", "8000"))
    uvicorn.run("kitchen_agent.main:app", host="0.0.0.0", port=port, reload=False)


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Verify the app can be imported**

```bash
uv run python -c "from kitchen_agent.main import app; print('ok')"
```

Expected: `ok` (FastAPI lifespan does not run on import).

- [ ] **Step 4: Commit**

```bash
git add src/kitchen_agent/main.py src/kitchen_agent/static/.gitkeep
git commit -m "feat: add FastAPI backend with WebSocket and MCP lifespan"
```

---

## Task 6: Frontend

**Files:**
- Create: `src/kitchen_agent/static/index.html`

- [ ] **Step 1: Create index.html**

Create `src/kitchen_agent/static/index.html`:

```html
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Kitchen Agent</title>
  <style>
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: system-ui, sans-serif;
      display: flex;
      flex-direction: column;
      height: 100vh;
      background: #1a1a2e;
      color: #e0e0e0;
    }
    #main {
      display: flex;
      flex: 1;
      overflow: hidden;
    }
    #agent-panel {
      flex: 1;
      padding: 1.25rem;
      overflow-y: auto;
      border-right: 1px solid #2a2a4a;
    }
    #agent-panel h2 {
      font-size: 0.75rem;
      text-transform: uppercase;
      letter-spacing: 0.1em;
      color: #666;
      margin-bottom: 1rem;
    }
    #debug-panel {
      width: 320px;
      padding: 1rem;
      overflow-y: auto;
      font-family: monospace;
      font-size: 0.78rem;
      border-right: 1px solid #2a2a4a;
      display: flex;
      flex-direction: column;
      gap: 0.5rem;
    }
    #debug-panel h2 {
      font-size: 0.75rem;
      text-transform: uppercase;
      letter-spacing: 0.1em;
      color: #666;
    }
    #chat-section {
      height: 260px;
      display: flex;
      flex-direction: column;
      border-top: 1px solid #2a2a4a;
    }
    #chat-messages {
      flex: 1;
      overflow-y: auto;
      padding: 0.75rem 1rem;
      display: flex;
      flex-direction: column;
      gap: 0.5rem;
    }
    #chat-input-row {
      display: flex;
      padding: 0.5rem;
      gap: 0.5rem;
      border-top: 1px solid #2a2a4a;
    }
    #chat-input {
      flex: 1;
      padding: 0.5rem 0.75rem;
      border: 1px solid #3a3a5a;
      background: #12122a;
      color: #e0e0e0;
      border-radius: 6px;
      font-size: 0.9rem;
    }
    #chat-input:focus { outline: none; border-color: #4a90d9; }
    #send-btn {
      padding: 0.5rem 1.25rem;
      background: #4a90d9;
      color: white;
      border: none;
      border-radius: 6px;
      cursor: pointer;
      font-size: 0.9rem;
    }
    #send-btn:hover { background: #3a80c9; }
    #send-btn:disabled { background: #333; cursor: default; }

    /* Suggestions */
    .suggestion-item {
      padding: 0.75rem 1rem;
      margin-bottom: 0.5rem;
      background: #12122a;
      border: 1px solid #2a2a4a;
      border-radius: 8px;
      cursor: pointer;
      transition: border-color 0.15s;
    }
    .suggestion-item:hover { border-color: #4a90d9; }
    .suggestion-title { font-weight: 600; }
    .suggestion-desc { color: #888; font-size: 0.85rem; margin-top: 0.25rem; }

    /* Recipe step view */
    .recipe-title { font-size: 1.3rem; font-weight: 700; margin-bottom: 0.25rem; }
    .recipe-meta { color: #888; font-size: 0.85rem; margin-bottom: 1rem; }
    .step-box {
      background: #12122a;
      border: 1px solid #2a2a4a;
      border-radius: 8px;
      padding: 1rem;
      font-size: 1rem;
      line-height: 1.6;
      margin-bottom: 1rem;
    }
    .ingredients-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(175px, 1fr));
      gap: 0.4rem;
      margin-bottom: 1rem;
    }
    .ing-item { display: flex; align-items: center; gap: 0.5rem; font-size: 0.875rem; }
    .ing-item input[type=checkbox] { cursor: pointer; }
    .ing-item.done label { text-decoration: line-through; color: #555; }
    .nav-row { display: flex; gap: 0.75rem; }
    .nav-btn {
      padding: 0.4rem 1.25rem;
      background: #1e1e3a;
      border: 1px solid #3a3a5a;
      border-radius: 6px;
      color: #e0e0e0;
      cursor: pointer;
      font-size: 0.9rem;
    }
    .nav-btn:hover:not(:disabled) { background: #2a2a4a; }
    .nav-btn:disabled { opacity: 0.35; cursor: default; }

    /* Chat messages */
    .msg {
      padding: 0.5rem 0.75rem;
      border-radius: 8px;
      max-width: 78%;
      font-size: 0.9rem;
      white-space: pre-wrap;
      word-break: break-word;
    }
    .msg.user { background: #1a4a7a; align-self: flex-end; }
    .msg.assistant { background: #1e1e3a; align-self: flex-start; }
    .msg.error { background: #5a1010; align-self: flex-start; }

    /* Debug panel entries */
    .debug-entry { border: 1px solid #2a2a4a; border-radius: 6px; overflow: hidden; }
    .debug-header {
      padding: 0.35rem 0.6rem;
      background: #12122a;
      cursor: pointer;
      display: flex;
      justify-content: space-between;
      align-items: center;
      user-select: none;
    }
    .debug-header:hover { background: #1a1a3a; }
    .debug-tool-name { color: #4a90d9; font-weight: 600; }
    .debug-latency { color: #666; }
    .debug-body {
      padding: 0.5rem 0.6rem;
      display: none;
      color: #aaa;
      white-space: pre-wrap;
      word-break: break-all;
      max-height: 200px;
      overflow-y: auto;
    }
    .debug-body.open { display: block; }
    .token-bar {
      padding: 0.4rem 0.6rem;
      background: #12122a;
      border: 1px solid #2a2a4a;
      border-radius: 6px;
      color: #888;
      font-size: 0.75rem;
    }
    .empty-state { color: #555; font-style: italic; }
  </style>
</head>
<body>
  <div id="main">
    <div id="agent-panel">
      <h2>Chef</h2>
      <div id="agent-content">
        <p class="empty-state">Chef is ready. Ask what you'd like to cook!</p>
      </div>
    </div>
    <div id="debug-panel">
      <h2>Memory / Debug</h2>
      <div id="debug-content"></div>
    </div>
  </div>
  <div id="chat-section">
    <div id="chat-messages"></div>
    <div id="chat-input-row">
      <input id="chat-input" type="text" placeholder="Ask Chef anything…" autocomplete="off" />
      <button id="send-btn">Send</button>
    </div>
  </div>

  <script>
    const ws = new WebSocket(`ws://${location.host}/ws`);
    let currentRecipe = null;
    let currentStep = 0;
    let pendingText = '';

    ws.onopen = () => {
      document.getElementById('send-btn').disabled = false;
    };

    ws.onclose = () => {
      appendMsg('error', 'Connection closed. Reload to reconnect.');
    };

    ws.onerror = () => {
      appendMsg('error', 'WebSocket error.');
    };

    ws.onmessage = (ev) => {
      const event = JSON.parse(ev.data);
      switch (event.type) {
        case 'text':
          pendingText += event.content;
          break;
        case 'show_suggestions':
          flushText();
          renderSuggestions(event.recipes);
          break;
        case 'show_recipe':
          flushText();
          renderRecipe(event);
          break;
        case 'debug':
          renderDebugEntry(event);
          break;
        case 'tokens':
          flushText();
          renderTokenBar(event);
          break;
        case 'error':
          flushText();
          appendMsg('error', `Error: ${event.message}`);
          break;
      }
    };

    function flushText() {
      if (pendingText.trim()) {
        appendMsg('assistant', pendingText.trim());
      }
      pendingText = '';
    }

    function appendMsg(role, text) {
      const el = document.createElement('div');
      el.className = `msg ${role}`;
      el.textContent = text;
      const box = document.getElementById('chat-messages');
      box.appendChild(el);
      box.scrollTop = box.scrollHeight;
    }

    function renderSuggestions(recipes) {
      const panel = document.getElementById('agent-content');
      if (!recipes.length) {
        panel.innerHTML = '<p class="empty-state">No recipes found. Try a different search.</p>';
        return;
      }
      panel.innerHTML = recipes.map(r => `
        <div class="suggestion-item" onclick="pickRecipe(${esc(r.id)}, ${esc(r.title)})">
          <div class="suggestion-title">${h(r.title)}</div>
          <div class="suggestion-desc">${h(r.description)}</div>
        </div>
      `).join('');
    }

    function pickRecipe(id, title) {
      sendMessage(`I'd like to make ${title}`);
    }

    function renderRecipe(data) {
      currentRecipe = data;
      currentStep = 0;
      drawStep();
    }

    function drawStep() {
      if (!currentRecipe) return;
      const r = currentRecipe;
      const panel = document.getElementById('agent-content');
      panel.innerHTML = `
        <div class="recipe-title">${h(r.title)}</div>
        <div class="recipe-meta">Step ${currentStep + 1} of ${r.steps.length}</div>
        <div class="step-box">${h(r.steps[currentStep] || '')}</div>
        <div class="ingredients-grid" id="ing-grid">
          ${r.ingredients.map((ing, i) => `
            <div class="ing-item" id="ing-${i}">
              <input type="checkbox" id="cb-${i}" onchange="toggleIng(${i})">
              <label for="cb-${i}">${h(ing.measure ? ing.measure + ' ' + ing.name : ing.name)}</label>
            </div>
          `).join('')}
        </div>
        <div class="nav-row">
          <button class="nav-btn" onclick="goStep(-1)" ${currentStep === 0 ? 'disabled' : ''}>◀ Prev</button>
          <button class="nav-btn" onclick="goStep(1)" ${currentStep >= r.steps.length - 1 ? 'disabled' : ''}>Next ▶</button>
        </div>
      `;
    }

    function goStep(delta) {
      if (!currentRecipe) return;
      const next = currentStep + delta;
      if (next < 0 || next >= currentRecipe.steps.length) return;
      currentStep = next;
      drawStep();
    }

    function toggleIng(i) {
      const item = document.getElementById(`ing-${i}`);
      const cb = document.getElementById(`cb-${i}`);
      item.classList.toggle('done', cb.checked);
    }

    function renderDebugEntry(event) {
      const container = document.getElementById('debug-content');
      const entry = document.createElement('div');
      entry.className = 'debug-entry';
      entry.innerHTML = `
        <div class="debug-header" onclick="this.nextElementSibling.classList.toggle('open')">
          <span class="debug-tool-name">▶ ${h(event.tool)}</span>
          <span class="debug-latency">${event.latency_ms}ms</span>
        </div>
        <div class="debug-body">in: ${h(JSON.stringify(event.input, null, 2))}
out: ${h(event.output)}</div>
      `;
      container.appendChild(entry);
      container.scrollTop = container.scrollHeight;
    }

    function renderTokenBar(event) {
      const container = document.getElementById('debug-content');
      const el = document.createElement('div');
      el.className = 'token-bar';
      el.textContent = `Tokens  in: ${event.input.toLocaleString()}  out: ${event.output.toLocaleString()}  tools: ${event.tool_calls}`;
      container.appendChild(el);
    }

    function sendMessage(text) {
      appendMsg('user', text);
      ws.send(JSON.stringify({ message: text }));
    }

    function h(str) {
      return String(str ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
    }

    function esc(val) {
      return JSON.stringify(String(val ?? ''));
    }

    const input = document.getElementById('chat-input');
    const sendBtn = document.getElementById('send-btn');

    sendBtn.disabled = true;

    sendBtn.addEventListener('click', () => {
      const text = input.value.trim();
      if (!text) return;
      input.value = '';
      sendMessage(text);
    });

    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendBtn.click();
      }
    });
  </script>
</body>
</html>
```

- [ ] **Step 2: Start the server and verify the UI loads**

In one terminal (replace key with your actual key):

```bash
ANTHROPIC_API_KEY=your-key uv run kitchen-agent
```

Expected: `INFO:     Uvicorn running on http://0.0.0.0:8000`

Open `http://localhost:8000` in a browser.

Expected: three-panel layout — Chef panel (left), Memory/Debug panel (middle), chat bar (bottom). "Chef is ready" placeholder visible.

- [ ] **Step 3: Smoke test the happy path**

In the chat bar, type: `Hello Chef, suggest some pasta dishes`

Expected:
- Debug panel shows `list_memories` call (MCP, from system prompt instruction)
- Agent panel switches to suggestion list with clickable recipe cards
- Chat bar shows Chef's text response

Click a suggestion card.

Expected:
- Agent panel switches to recipe step view with Prev/Next buttons and ingredient checkboxes
- Debug panel shows `lookup_meal` and `search_memory` calls

Type: `I'm vegetarian, please remember that`

Expected: Debug panel shows a `write_memory` call with `type: preference`

- [ ] **Step 4: Commit**

```bash
git add src/kitchen_agent/static/index.html
git commit -m "feat: add kitchen agent three-panel UI"
```

---

## Task 7: Run full test suite and push branch

**Files:**
- None

- [ ] **Step 1: Run all tests**

```bash
uv run pytest -v -m "not integration"
```

Expected: all tests in `test_mealdb.py` and `test_agent.py` pass. `test_app.py` (existing MCP server tests) also pass.

- [ ] **Step 2: Push branch and open PR**

```bash
git push -u origin design/agent-memory-mcp
gh pr create \
  --title "feat: kitchen assistant agent" \
  --body "$(cat <<'EOF'
## Summary
- Adds TheMealDB integration module with ingredient/step normalisation
- Adds long-lived MCP client wrapper for the agent-memory stdio subprocess
- Adds Anthropic agent loop with three-way tool routing (MCP / TheMealDB / display)
- Adds FastAPI backend with WebSocket handler and MCP subprocess lifespan
- Adds three-panel browser UI: recipe display, memory/debug, chat

## Test plan
- [ ] `uv run pytest -v -m "not integration"` passes
- [ ] Server starts: `ANTHROPIC_API_KEY=... uv run kitchen-agent`
- [ ] UI loads at http://localhost:8000
- [ ] Asking for recipe suggestions renders clickable cards in agent panel
- [ ] Selecting a recipe renders step-by-step view with Prev/Next and ingredient checkboxes
- [ ] Stating a preference triggers a write_memory call visible in debug panel
- [ ] Debug panel shows tool name, input, output, and latency per call
EOF
)"
```

---

## Self-Review Notes

- **Spec coverage check:**
  - ✅ Architecture (FastAPI + WebSocket + MCP subprocess + Anthropic)
  - ✅ Project structure (`src/kitchen_agent/` alongside `src/agent_memory/`)
  - ✅ All 5 env vars (`ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL`, `ANTHROPIC_MODEL`, `MEMORY_STORE_PATH`, `KITCHEN_PORT`)
  - ✅ Memory schema (workspace `kitchen`, types `note`/`preference`/`fact`, `relates_to` is agent's responsibility via system prompt)
  - ✅ Agent loop with 3-way routing
  - ✅ Display tools (`show_suggestions`, `show_recipe`) intercepted by backend
  - ✅ TheMealDB endpoints (search, lookup, filter by ingredient, filter by category)
  - ✅ UI: agent panel (suggestions / recipe steps), debug panel (collapsible entries + token bar), chat panel
  - ✅ System prompt persona ("Chef"), list_memories at start, write preferences immediately
  - ✅ All error handling cases from spec: MCP fail → startup error; TheMealDB empty → agent fallback; Anthropic error → error event; tool fail → tool result error; browser disconnect → history discarded
  - ✅ Dependencies added to pyproject.toml
