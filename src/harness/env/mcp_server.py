"""The 12 tools as an MCP server over stdio (D-039).

The harness calls the tools directly (`harness.env.tools`). This server exposes the same
functions, with the same JSON schemas, to any MCP client, so the environment can be used
outside this harness. Each server process holds one world:

    uv run python -m harness.env.mcp_server --seed 0

A tool call's result is the same JSON the harness gives the agent. A refused call comes back
with `isError` set and its error message as the text.
"""

from __future__ import annotations

import argparse
import json
from typing import Any

import anyio
import mcp.types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from harness.env.tool_schemas import TOOL_SCHEMAS
from harness.env.tools import Tools, copy_world
from harness.env.world import make_world

SERVER_NAME = "closed-loop-evals-backoffice"


def build_server(tools: Tools) -> Server:
    """An MCP server whose tools are exactly TOOL_SCHEMAS, answered by `tools`."""
    listed = [
        types.Tool(
            name=spec["function"]["name"],
            description=spec["function"]["description"],
            input_schema=spec["function"]["parameters"],
        )
        for spec in TOOL_SCHEMAS
    ]

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(tools=listed)

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        result = tools.call(params.name, params.arguments or {})
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=json.dumps(result, ensure_ascii=False))],
            is_error="error" in result,
        )

    return Server(SERVER_NAME, on_list_tools=on_list_tools, on_call_tool=on_call_tool)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Serve the back-office tools over MCP (stdio).")
    parser.add_argument("--seed", type=int, default=0, help="which seeded world to serve")
    args = parser.parse_args(argv)

    server = build_server(Tools(copy_world(make_world(args.seed))))

    async def serve() -> None:
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())

    anyio.run(serve)


if __name__ == "__main__":
    main()
