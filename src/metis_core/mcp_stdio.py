"""Native MCP discovery and calls over stdio only."""

import asyncio

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from .interface import Rejection, dumps, failure, schemas, success
from .store import run_call


def new_server():
    server = Server("metis-core", version="0.1.0")

    @server.list_tools()
    async def list_tools():
        return [types.Tool(**definition) for definition in schemas()]

    @server.call_tool(validate_input=False)
    async def call_tool(name, arguments):
        try:
            result = success(await asyncio.to_thread(
                run_call, name, {} if arguments is None else arguments))
        except Rejection as error:
            result = failure(error)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=dumps(result))],
            structuredContent=result,
            isError=not result["ok"],
        )

    return server


async def run_server():
    server = new_server()
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main():
    asyncio.run(run_server())
    return 0
