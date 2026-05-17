# Kitchen Agent — Design Spec

**Date:** 2026-05-16  
**Status:** Approved

## Overview

A kitchen assistant agent with a web UI, backed by the existing `agent-memory` MCP server for persistent memory and TheMealDB for base recipe data. The agent suggests recipes, walks the user through cooking steps, and remembers notes, modifications, and preferences across sessions. Built in Python 3.13 with FastAPI, Anthropic SDK, and the `mcp` Python client library.

---

## Architecture

```
Browser (single HTML page)
    │  WebSocket
    ▼
FastAPI backend  ──────────►  Anthropic API (claude-sonnet-4-6)
    │                              ▲
    │  stdio (subprocess)          │ tool_use / tool_result
    ▼                              │
agent-memory MCP server  ◄─────────┘
    │
    ▼
./store/kitchen/*.md       TheMealDB REST API
                           (no key required)
```

**Startup sequence:**
1. FastAPI lifespan starts the `agent-memory` subprocess
2. MCP client connects via stdio, calls `tools/list`
3. MCP tool schemas converted to Anthropic tool format, held in memory for server lifetime
4. FastAPI serves `index.html` and opens a WebSocket per browser session

---

## Project Structure

New code added alongside the existing MCP server:

```
src/
├── agent_memory/          # existing — unchanged
└── kitchen_agent/
    ├── __init__.py
    ├── main.py            # FastAPI app, WebSocket handler, lifespan (MCP subprocess)
    ├── agent.py           # Anthropic agent loop, tool routing, display tool interception
    ├── mcp_client.py      # mcp Python client wrapper, emits debug events
    ├── mealdb.py          # TheMealDB API calls
    └── static/
        └── index.html     # Single-file UI (HTML + CSS + JS)
```

---

## Configuration

All configuration via environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | required | Anthropic API key |
| `ANTHROPIC_BASE_URL` | `https://api.anthropic.com` | Endpoint — override for proxies |
| `ANTHROPIC_MODEL` | `claude-sonnet-4-6` | Model ID |
| `MEMORY_STORE_PATH` | `./store` | Passed through to MCP subprocess |
| `KITCHEN_PORT` | `8000` | FastAPI listen port |

---

## Memory Schema

**Workspace:** `kitchen`

| Type | ID pattern | When written |
|---|---|---|
| `note` | `recipe-{mealdb-id}-{date}` | After a cooking session — tweaks, timing, rating |
| `preference` | `pref-{slug}` | Dietary restrictions, dislikes, always-make substitutions |
| `fact` | `fact-{slug}` | Equipment facts ("no stand mixer", "gas hob only") |

**`relates_to`:** cooking session notes link to earlier sessions for the same meal ID, creating a traversable chain the agent uses to surface prior cooking history.

**When the agent reads memory:**
- Start of every conversation: `list_memories(workspace="kitchen")` for orientation
- On recipe selection: `search_memory(workspace="kitchen", keywords=[meal_name], tags=["recipe"])` to surface prior sessions
- On suggestion generation: `search_memory` filtered by preference tags

**When the agent writes memory:**
- User explicitly asks ("remember that", "note that down")
- User finishes stepping through a recipe — agent prompts: *"Want me to save any notes from tonight?"*
- User states a preference mid-conversation — agent writes immediately without prompting

---

## Agent Loop

Per WebSocket message:

1. User message appended to conversation history
2. Anthropic API called with full history + all tools (MCP tools + display tools) + system prompt
3. For each `tool_use` block in the response:
   - **Display tools** (`show_recipe`, `show_suggestions`): intercepted by backend, forwarded to browser via WebSocket — do not hit MCP
   - **MCP tools** (`write_memory`, `search_memory`, `list_memories`, `archive_memory`): routed to MCP client → subprocess; tool name, input, output, latency logged to debug channel
4. Tool results appended to history; Anthropic called again
5. Final text response streamed to chat panel

---

## Display Tools (client-side only)

Two extra tools injected into the Anthropic tool list that never reach MCP — the backend intercepts them and pushes a WebSocket event to the browser:

**`show_suggestions(recipes)`**
```json
{
  "recipes": [
    {"id": "52772", "title": "Spaghetti Carbonara", "description": "Classic Italian pasta..."}
  ]
}
```
Switches the agent panel to suggestion list mode. Clicking a suggestion sends the selection as a user message.

**`show_recipe(meal_id, title, ingredients, steps)`**
```json
{
  "meal_id": "52772",
  "title": "Spaghetti Carbonara",
  "ingredients": [{"name": "spaghetti", "measure": "200g"}, ...],
  "steps": ["Boil salted water...", "Fry pancetta...", ...]
}
```
Switches agent panel to recipe step mode with prev/next navigation. Steps are split from TheMealDB's instruction string at sentence boundaries.

---

## TheMealDB Integration

Base URL: `https://www.themealdb.com/api/json/v1/1/`

Endpoints used:

| Endpoint | Usage |
|---|---|
| `search.php?s={name}` | Agent calls when user asks for recipe suggestions |
| `lookup.php?i={id}` | Fetch full recipe when user selects a suggestion |
| `filter.php?i={ingredient}` | Filter by main ingredient if user specifies one |
| `filter.php?c={category}` | Filter by category (pasta, seafood, etc.) |

TheMealDB returns ingredients and measures as flat numbered keys (`strIngredient1`..`strIngredient20`); `mealdb.py` normalises these into `[{"name": ..., "measure": ...}]` lists.

---

## UI Layout

```
┌─────────────────────────────┬──────────────────────┐
│                             │                      │
│   AGENT DISPLAY             │   MEMORY / DEBUG     │
│                             │                      │
│  [suggestion list mode]     │  ▶ search_memory     │
│  • Spaghetti Carbonara      │    workspace: kitchen │
│  • Chicken Tikka Masala     │    keywords: [pasta]  │
│  • Beef Stroganoff          │    → 2 results (12ms) │
│                             │                      │
│  [recipe step mode]         │  ▶ write_memory      │
│  Spaghetti Carbonara        │    id: recipe-52772.. │
│  ────────────────────       │    → written (8ms)   │
│  Step 2 of 6                │                      │
│  Boil salted water...       │  Tokens this turn:   │
│                             │  in: 1,842           │
│  Ingredients:               │  out: 156            │
│  • 200g spaghetti  ✓        │  tools: 2 calls      │
│  • 2 eggs                   │                      │
│  • 100g pancetta            │                      │
│                             │                      │
│       [◀ Prev] [Next ▶]     │                      │
├─────────────────────────────┴──────────────────────┤
│  CHAT                                              │
│  ┌──────────────────────────────────────────────┐  │
│  │ User messages and agent responses            │  │
│  └──────────────────────────────────────────────┘  │
│  [________________________________] [Send]          │
└────────────────────────────────────────────────────┘
```

- **Agent display panel:** switches between suggestion list and recipe step mode based on `show_suggestions`/`show_recipe` tool calls
- **Debug panel:** collapsible JSON blocks per tool call (tool name, input, output, latency); token summary per turn at bottom
- **Ingredient checkboxes:** local-only state, not sent to agent — visual aid during cooking
- **Suggestion items:** clicking sends `"I'd like to make {title}"` as a user message

---

## System Prompt (persona)

The system prompt instructs the agent to:
- Always call `list_memories` at conversation start for orientation
- Search memory before suggesting recipes to surface prior sessions and preferences
- Call `show_suggestions` when presenting recipe options (never just list them in text)
- Call `show_recipe` when the user selects a recipe
- Prompt the user to save notes after completing a recipe
- Write preference/fact memories immediately when stated mid-conversation
- Refer to itself as "Chef" in responses

---

## Error Handling

| Condition | Behaviour |
|---|---|
| MCP subprocess fails to start | FastAPI startup fails with clear error message |
| TheMealDB returns no results | Agent responds with fallback suggestions, notes the API returned empty |
| Anthropic API error | WebSocket sends error event; browser shows inline error in chat |
| Tool call to MCP fails | Error returned as tool result; agent acknowledges and continues |
| Browser disconnects | WebSocket closed; conversation history discarded (no persistence between sessions) |

---

## Dependencies Added

To `pyproject.toml`:
- `fastapi`
- `uvicorn`
- `anthropic`
- `httpx`
- `mcp`

---

## Out of Scope (MVP)

- User authentication / multi-user support
- Conversation history persistence across page reloads
- Semantic / embedding-based memory search
- Meal planning across multiple days
- Nutritional information
- Shopping list generation
