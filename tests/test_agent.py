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

    call_log = []

    async def mock_search_meals(name):
        call_log.append(name)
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
    assert call_log == ["pasta"]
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
