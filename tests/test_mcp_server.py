"""The MCP server, driven by a real MCP client over stdio (D-039; roadmap step 1.2)."""

import json
import sys

import anyio
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from harness.env.tool_schemas import TOOL_SCHEMAS


def run_client(work):
    async def main():
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "harness.env.mcp_server", "--seed", "0"]
        )
        with anyio.fail_after(60):
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    return await work(session)

    return anyio.run(main)


def test_a_client_lists_exactly_the_published_tools():
    async def work(session):
        return (await session.list_tools()).tools

    listed = {tool.name: tool for tool in run_client(work)}
    published = {spec["function"]["name"]: spec["function"] for spec in TOOL_SCHEMAS}
    assert set(listed) == set(published)
    for name, tool in listed.items():
        assert tool.input_schema == published[name]["parameters"], name
        assert tool.description == published[name]["description"], name


def test_a_client_calls_a_tool_and_sees_refusals():
    async def work(session):
        ok = await session.call_tool("get_inventory", {"sku": "SKU-0005"})
        bad = await session.call_tool(
            "refund_order", {"order_id": "O-9999", "amount_cents": 1, "reason": "x"}
        )
        return ok, bad

    ok, bad = run_client(work)
    assert not ok.is_error
    assert json.loads(ok.content[0].text)["sku"] == "SKU-0005"
    assert bad.is_error
    assert "no order" in json.loads(bad.content[0].text)["error"]
