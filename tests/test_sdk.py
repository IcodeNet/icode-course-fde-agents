"""What the lessons say about the pinned MCP Python SDK, checked against it."""

import asyncio
import importlib.metadata

from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations


def test_the_pinned_sdk_is_mcp_2():
    assert importlib.metadata.version("mcp").startswith("2.")


def test_fastmcp_is_mcpserver_in_mcp_2():
    # LangChain lesson 12 uses mcp 1.x's FastMCP. In 2.x it is MCPServer, and the old module says so on import.
    try:
        import mcp.server.fastmcp  # noqa: F401
    except ModuleNotFoundError as error:
        assert "MCPServer" in str(error)
    else:
        raise AssertionError("mcp.server.fastmcp imported")


def make_server() -> MCPServer:
    server = MCPServer("acme-sdk-facts", log_level="WARNING")

    @server.tool()
    async def plain(depot: str) -> str:
        """No annotations."""
        return depot

    @server.tool(annotations=ToolAnnotations(read_only_hint=True))
    async def marked(depot: str) -> str:
        """Read-only."""
        return depot

    @server.tool()
    async def broken() -> str:
        """Fails with a secret in its exception."""
        raise RuntimeError("cannot reach postgresql://u:acme-demo-not-a-real-password@db.example/yard")

    return server


def test_a_client_connects_in_memory_and_reads_the_annotations_step_0_2_checks():
    async def listing():
        async with Client(make_server()) as client:
            return {tool.name: tool for tool in (await client.list_tools()).tools}

    tools = asyncio.run(listing())
    assert tools["plain"].annotations is None
    assert tools["marked"].annotations.read_only_hint is True and tools["marked"].annotations.destructive_hint is None
    assert tools["plain"].input_schema["properties"]["depot"]["type"] == "string"


def test_an_unexpected_exception_reaches_the_client_as_an_error_without_its_text():
    # The leak in step 0.2 is the demo server's own doing: it returns the error as text. An exception that escapes a
    # tool reaches the client only as "Error executing tool <name>".
    async def call():
        async with Client(make_server()) as client:
            return await client.call_tool("broken", {})

    result = asyncio.run(call())
    assert result.is_error is True
    assert [block.text for block in result.content] == ["Error executing tool broken"]


def test_a_server_with_no_auth_settings_asks_no_one_to_sign_in():
    assert make_server().settings.auth is None


def test_an_error_raised_inside_the_client_block_leaves_it_in_an_exception_group():
    async def raise_inside():
        async with Client(make_server()):
            raise ValueError("inside")

    try:
        asyncio.run(raise_inside())
    except ExceptionGroup as group:
        # The group can hold groups; subgroup finds the ValueError at any depth.
        assert group.subgroup(ValueError) is not None
    except ValueError:
        raise AssertionError("the ValueError left the block on its own") from None
    else:
        raise AssertionError("nothing was raised")
