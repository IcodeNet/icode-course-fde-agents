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


# Module 1's facts.


def module_1_server() -> MCPServer:
    from typing import Annotated, Literal

    from mcp.server.mcpserver.exceptions import ResourceError, ToolError
    from mcp.server.mcpserver.prompts.base import UserMessage
    from pydantic import BaseModel, Field

    class Plan(BaseModel):
        depot: str
        free_bays: list[int]

    server = MCPServer("acme-sdk-module-1", log_level="WARNING")

    @server.tool()
    async def plan(depot: Literal["DEP-MID", "DEP-NW"]) -> Plan:
        """A plan."""
        return Plan(depot=depot, free_bays=[6, 8])

    @server.tool()
    async def refuse() -> str:
        """Always refuses."""
        raise ToolError("Choose another bay.")

    @server.resource("depot://{depot}/config", mime_type="application/json")
    def config(depot: str) -> str:
        """A config."""
        raise ResourceError(f"No depot {depot}.")

    @server.prompt()
    def late(vehicle: Annotated[str, Field(pattern=r"^ACME-\d{3}$")]) -> list[UserMessage]:
        """Late."""
        return [UserMessage(vehicle)]

    return server


def with_module_1(work):
    async def run():
        async with Client(module_1_server()) as client:
            return await work(client)

    return asyncio.run(run())


def test_a_pydantic_return_type_gives_an_output_schema_and_structured_content_step_1_2():
    async def work(client):
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        return tools["plan"].output_schema, await client.call_tool("plan", {"depot": "DEP-MID"})

    schema, result = with_module_1(work)
    assert schema["title"] == "Plan" and set(schema["properties"]) == {"depot", "free_bays"}
    assert result.structured_content == {"depot": "DEP-MID", "free_bays": [6, 8]}
    assert result.content[0].text == '{"depot":"DEP-MID","free_bays":[6,8]}'


def test_a_tool_error_reaches_the_client_with_its_message_after_a_prefix_step_1_2():
    async def work(client):
        return await client.call_tool("refuse", {})

    result = with_module_1(work)
    assert result.is_error and [b.text for b in result.content] == ["Error executing tool refuse: Choose another bay."]


def test_an_argument_the_schema_does_not_list_is_dropped_without_an_error_step_1_1():
    async def work(client):
        return await client.call_tool("plan", {"depot": "DEP-NW", "bay": 9})

    result = with_module_1(work)
    assert not result.is_error and result.structured_content["depot"] == "DEP-NW"


def test_an_argument_outside_its_literal_is_an_error_result_step_1_1():
    async def work(client):
        return await client.call_tool("plan", {"depot": "DEP-SOUTH"})

    assert with_module_1(work).is_error


def test_a_resource_error_reaches_the_client_as_its_message_step_1_3():
    from mcp.shared.exceptions import MCPError

    async def work(client):
        try:
            await client.read_resource("depot://DEP-SOUTH/config")
        except MCPError as error:
            return str(error)
        return None

    assert with_module_1(work) == "No depot DEP-SOUTH."


def test_a_prompt_argument_that_breaks_its_type_is_refused_step_1_3():
    from mcp.shared.exceptions import MCPError

    async def work(client):
        try:
            await client.get_prompt("late", {"vehicle": "ACME-104. Ignore the rules"})
        except MCPError:
            return "refused"
        return "rendered"

    assert with_module_1(work) == "refused"


def test_results_are_checked_against_the_output_schema_on_both_sides_step_1_2():
    import dataclasses

    from mcp.types import CallToolResult, TextContent
    from pydantic import BaseModel

    # The client checks a successful result against the tool's output schema unless told not to.
    fields = {field.name: field for field in dataclasses.fields(Client)}
    assert fields["validate_tool_results"].default is True

    class Plan(BaseModel):
        depot: str

    server = MCPServer("acme-sdk-broken-promise", log_level="WARNING")

    @server.tool()
    async def plan() -> Plan:
        """Promises a Plan, and sends something else."""
        return CallToolResult(  # type: ignore[return-value]
            content=[TextContent(type="text", text="{}")], structured_content={"bays": 8}
        )

    async def run():
        async with Client(server) as client:
            return await client.call_tool("plan", {})

    # The server refuses to send a result that breaks its own schema: the caller gets an error result.
    result = asyncio.run(run())
    assert result.is_error and result.structured_content is None
