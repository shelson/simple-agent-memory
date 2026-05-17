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
