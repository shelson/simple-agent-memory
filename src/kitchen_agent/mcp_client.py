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
