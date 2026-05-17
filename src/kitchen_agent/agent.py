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
