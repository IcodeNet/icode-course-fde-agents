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


def test_a_resource_template_hides_any_error_but_a_resource_error_step_7_2():
    # Step 7.2's telematics resource raises ResourceError with the refusal's words, because a ToolError (and so a
    # Refused) from a resource template reaches the client only as "Error creating resource from template ...".
    from mcp.server.mcpserver.exceptions import ResourceError, ToolError
    from mcp.shared.exceptions import MCPError

    server = MCPServer("acme-resource-facts", log_level="CRITICAL")

    @server.resource("facts://refused/{vehicle}")
    async def refused(vehicle: str) -> str:
        raise ToolError(f"Your sign-in may not see {vehicle}.")

    @server.resource("facts://reported/{vehicle}")
    async def reported(vehicle: str) -> str:
        raise ResourceError(f"Your sign-in may not see {vehicle}.")

    async def read(uri: str) -> str:
        async with Client(server) as client:
            try:
                await client.read_resource(uri)
            except MCPError as error:
                return str(error)
        return ""

    assert (
        asyncio.run(read("facts://refused/ACME-207"))
        == "Error creating resource from template facts://refused/ACME-207"
    )
    assert asyncio.run(read("facts://reported/ACME-207")) == "Your sign-in may not see ACME-207."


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


# Module 2's facts.

ACCEPT = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "acme-sdk", "version": "1"}},
}


def http_post(app, base_url: str, headers: dict[str, str] | None = None):
    import httpx2

    async def run():
        async with app.router.lifespan_context(app):
            transport = httpx2.ASGITransport(app=app)
            async with httpx2.AsyncClient(transport=transport, base_url=base_url) as http:
                return await http.post("/mcp", json=INIT, headers={**ACCEPT, **(headers or {})})

    return asyncio.run(run())


def plain_server() -> MCPServer:
    server = MCPServer("acme-sdk-http", log_level="WARNING")

    @server.tool()
    async def ping() -> str:
        """Ping."""
        return "pong"

    return server


def test_with_no_settings_only_localhost_names_are_allowed_step_2_1():
    assert http_post(plain_server().streamable_http_app(), "http://127.0.0.1:8000").status_code == 200
    assert http_post(plain_server().streamable_http_app(), "https://dock.acme-freight.example").status_code == 421


def test_an_origin_outside_the_list_is_refused_with_403_step_2_1():
    from mcp.server.transport_security import TransportSecuritySettings

    settings = TransportSecuritySettings(
        allowed_hosts=["dock.acme-freight.example"], allowed_origins=["https://ops.example"]
    )

    def app():
        return plain_server().streamable_http_app(transport_security=settings)

    assert http_post(app(), "https://dock.acme-freight.example", {"Origin": "https://evil.example"}).status_code == 403
    assert http_post(app(), "https://dock.acme-freight.example", {"Origin": "https://ops.example"}).status_code == 200


def secured_app(scopes: list[str]):
    from mcp.server.auth.provider import AccessToken
    from mcp.server.auth.settings import AuthSettings
    from mcp.server.transport_security import TransportSecuritySettings

    class Verifier:
        async def verify_token(self, token: str) -> AccessToken | None:
            if token != "good-test-token":
                return None
            return AccessToken(
                token=token, client_id="acme", scopes=scopes, resource="https://dock.acme-freight.example/mcp"
            )

    settings = AuthSettings.model_validate(
        {
            "issuer_url": "https://login.acme-freight.example",
            "resource_server_url": "https://dock.acme-freight.example/mcp",
            "required_scopes": ["dock:read"],
            "validate_token_resource": True,
        }
    )
    server = MCPServer("acme-sdk-auth", log_level="WARNING", token_verifier=Verifier(), auth=settings)
    security = TransportSecuritySettings(allowed_hosts=["dock.acme-freight.example"])
    return server.streamable_http_app(transport_security=security)


def test_no_token_is_a_401_that_points_to_the_protected_resource_metadata_step_2_2():
    answer = http_post(secured_app(["dock:read"]), "https://dock.acme-freight.example")
    assert answer.status_code == 401
    assert answer.headers["www-authenticate"] == (
        'Bearer resource_metadata="https://dock.acme-freight.example/.well-known/oauth-protected-resource/mcp"'
    )


def test_a_token_without_the_required_scope_is_a_403_step_2_2():
    answer = http_post(
        secured_app(["tms:read"]), "https://dock.acme-freight.example", {"Authorization": "Bearer good-test-token"}
    )
    assert answer.status_code == 403 and 'error="insufficient_scope"' in answer.headers["www-authenticate"]


def test_a_tool_called_in_memory_has_no_access_token_step_2_3():
    from mcp.server.auth.middleware.auth_context import get_access_token

    server = MCPServer("acme-sdk-memory", log_level="WARNING")

    @server.tool()
    async def who() -> str:
        """Who."""
        return "nobody" if get_access_token() is None else "somebody"

    async def run():
        async with Client(server) as client:
            return (await client.call_tool("who", {})).content[0].text

    assert asyncio.run(run()) == "nobody"


def test_auth_settings_keep_a_url_with_no_path_as_written_step_2_2():
    from mcp.server.auth.settings import AuthSettings

    settings = AuthSettings.model_validate(
        {
            "issuer_url": "https://login.acme-freight.example",
            "resource_server_url": "https://dock.acme-freight.example/mcp",
            "validate_token_resource": True,
        }
    )
    assert str(settings.issuer_url) == "https://login.acme-freight.example"


# Module 3's facts: the SDK's client credentials sign-in, against a fake identity provider served in-process.

SDK_ISSUER = "https://login.acme-freight.example"
SDK_SERVER = "https://dock.acme-freight.example/mcp"


def sign_in_world(server_issuer: str = SDK_ISSUER):
    import secrets

    import httpx2
    from mcp.server.auth.provider import AccessToken
    from mcp.server.auth.settings import AuthSettings
    from mcp.server.transport_security import TransportSecuritySettings
    from starlette.applications import Starlette
    from starlette.requests import Request
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    secret = secrets.token_urlsafe(16)
    token_requests: list[dict[str, str]] = []
    issued: dict[str, str] = {}  # token -> resource

    async def metadata(request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "issuer": SDK_ISSUER,
                "token_endpoint": f"{SDK_ISSUER}/token",
                "grant_types_supported": ["client_credentials"],
                "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post"],
                "response_types_supported": ["token"],
            }
        )

    async def token(request: Request) -> JSONResponse:
        import base64
        from urllib.parse import unquote

        form = {key: str(value) for key, value in (await request.form()).items()}
        sent = form.pop("client_secret", None)
        header = request.headers.get("authorization", "")
        if header.startswith("Basic "):
            sent = unquote(base64.b64decode(header[6:]).decode().partition(":")[2])
        if sent != secret:
            return JSONResponse({"error": "invalid_client"}, status_code=401)
        token_requests.append(form)
        value = f"opaque-{len(issued) + 1}"
        issued[value] = form.get("resource", "")
        return JSONResponse({"access_token": value, "token_type": "Bearer", "expires_in": 300, "scope": "dock:read"})

    idp = Starlette(
        routes=[Route("/.well-known/oauth-authorization-server", metadata), Route("/token", token, methods=["POST"])]
    )

    class Verifier:
        async def verify_token(self, value: str) -> AccessToken | None:
            if value not in issued:
                return None
            return AccessToken(token=value, client_id="acme-coordinator", scopes=["dock:read"], resource=issued[value])

    settings = AuthSettings.model_validate(
        {
            "issuer_url": server_issuer,
            "resource_server_url": SDK_SERVER,
            "required_scopes": ["dock:read"],
            "validate_token_resource": True,
        }
    )
    server = MCPServer("acme-sdk-sign-in", log_level="WARNING", token_verifier=Verifier(), auth=settings)

    @server.tool()
    async def ping() -> str:
        """Ping."""
        return "pong"

    app = server.streamable_http_app(
        transport_security=TransportSecuritySettings(allowed_hosts=["dock.acme-freight.example"])
    )
    other_issuer_calls: list[str] = []

    def other(request: httpx2.Request) -> httpx2.Response:
        other_issuer_calls.append(str(request.url))
        return httpx2.Response(404)

    mounts = {
        SDK_ISSUER: httpx2.ASGITransport(app=idp),
        "https://dock.acme-freight.example": httpx2.ASGITransport(app=app),
        "https://login.other.example": httpx2.MockTransport(other),
    }
    return secret, app, mounts, token_requests, other_issuer_calls


def call_with_client_credentials(secret, app, mounts, times: int = 2) -> list[str]:
    import httpx2
    from mcp.client.oauth import ClientCredentialsAuth
    from mcp.client.streamable_http import streamable_http_client

    async def run():
        auth = ClientCredentialsAuth(
            SDK_SERVER,
            issuer=SDK_ISSUER,
            client_id="acme-coordinator",
            client_secret=secret,
            scopes=["dock:read"],
            http_client_factory=lambda: httpx2.AsyncClient(mounts=mounts),
        )
        async with app.router.lifespan_context(app), httpx2.AsyncClient(mounts=mounts, auth=auth) as http:
            async with Client(streamable_http_client(SDK_SERVER, http_client=http)) as client:
                return [(await client.call_tool("ping", {})).content[0].text for _ in range(times)]

    return asyncio.run(run())


def test_client_credentials_auth_gets_one_token_for_the_server_and_reuses_it_step_3_4():
    secret, app, mounts, token_requests, _ = sign_in_world()
    assert call_with_client_credentials(secret, app, mounts) == ["pong", "pong"]
    assert len(token_requests) == 1
    assert token_requests[0]["grant_type"] == "client_credentials" and token_requests[0]["resource"] == SDK_SERVER


def test_client_credentials_auth_asks_only_its_issuer_whatever_the_server_names_step_3_4():
    secret, app, mounts, token_requests, other_issuer_calls = sign_in_world("https://login.other.example")
    assert call_with_client_credentials(secret, app, mounts, times=1) == ["pong"]
    assert other_issuer_calls == [] and len(token_requests) == 1


def test_a_wrong_client_secret_fails_with_oauth_error_step_3_4():
    import secrets

    from mcp.client.oauth import OAuthError

    _, app, mounts, token_requests, _ = sign_in_world()
    try:
        call_with_client_credentials(secrets.token_urlsafe(16), app, mounts, times=1)
    except BaseException as error:  # it leaves the client's block inside an ExceptionGroup
        group = error if isinstance(error, BaseExceptionGroup) else BaseExceptionGroup("one", [error])
        assert group.subgroup(OAuthError) is not None
    else:
        raise AssertionError("a wrong secret signed in")
    assert token_requests == []


def test_client_credentials_auth_sends_nothing_to_another_server_step_3_4():
    import httpx2
    from mcp.client.oauth import ClientCredentialsAuth, OAuthError

    secret, app, mounts, token_requests, _ = sign_in_world()
    seen: list[str] = []

    def other_server(request: httpx2.Request) -> httpx2.Response:
        seen.append(str(request.url))
        return httpx2.Response(200, json={})

    mounts["https://tracker.acme-freight.example"] = httpx2.MockTransport(other_server)

    async def run() -> None:
        auth = ClientCredentialsAuth(
            SDK_SERVER,
            issuer=SDK_ISSUER,
            client_id="acme-coordinator",
            client_secret=secret,
            scopes=["dock:read"],
            http_client_factory=lambda: httpx2.AsyncClient(mounts=mounts),
        )
        async with app.router.lifespan_context(app), httpx2.AsyncClient(mounts=mounts, auth=auth) as http:
            await http.get("https://tracker.acme-freight.example/mcp")

    try:
        asyncio.run(run())
    except BaseException as error:  # it leaves the server's block inside an ExceptionGroup
        group = error if isinstance(error, BaseExceptionGroup) else BaseExceptionGroup("one", [error])
        refused = group.subgroup(OAuthError)
        assert refused is not None and "different server URL" in str(refused.exceptions[0])
    else:
        raise AssertionError("an auth made for the dock server sent a request to another server")
    assert seen == [] and token_requests == []


def test_the_older_client_credentials_provider_is_deprecated_for_client_credentials_auth_step_3_4():
    from mcp.client.auth.extensions.client_credentials import ClientCredentialsOAuthProvider

    assert "use `ClientCredentialsAuth` from `mcp.client.oauth` instead" in (
        ClientCredentialsOAuthProvider.__doc__ or ""
    )


# Module 4's facts.


def elicit_server() -> MCPServer:
    from mcp.server.mcpserver import Context
    from pydantic import BaseModel

    class Confirm(BaseModel):
        approve: bool

    server = MCPServer("acme-sdk-elicit", log_level="WARNING")

    @server.tool()
    async def ask(ctx: Context) -> str:
        """Ask the person."""
        capabilities = ctx.client_capabilities
        if capabilities is None or capabilities.elicitation is None:
            return "no form"
        result = await ctx.elicit("Move it?", Confirm)
        return result.action

    return server


def test_ctx_elicit_works_in_memory_under_the_handshake_era_protocol_2025_11_25_step_4_3():
    """mode="legacy" makes the initialize handshake and agrees on 2025-11-25, where the server sends a request to the
    client while the call is open."""
    import mcp.types as types

    async def person(context, params):
        return types.ElicitResult(action="decline")

    async def run():
        async with Client(elicit_server(), mode="legacy", elicitation_callback=person) as client:
            return (await client.call_tool("ask", {})).content[0].text

    assert asyncio.run(run()) == "decline"


def test_ctx_elicit_under_2026_07_28_has_no_open_call_to_send_a_request_on_step_4_3():
    """2026-07-28 asks for input with an InputRequiredResult and a retried call, so ctx.elicit, the older way, fails."""
    import mcp.types as types
    from mcp.shared.exceptions import NoBackChannelError

    async def person(context, params):
        return types.ElicitResult(action="accept", content={"approve": True})

    async def run():
        async with Client(elicit_server(), elicitation_callback=person) as client:
            await client.call_tool("ask", {})

    try:
        asyncio.run(run())
    except BaseException as error:  # it leaves the client's block inside an ExceptionGroup
        group = error if isinstance(error, BaseExceptionGroup) else BaseExceptionGroup("one", [error])
        assert group.subgroup(NoBackChannelError) is not None
    else:
        raise AssertionError("the newest protocol in memory sent a request back to the client")


def test_a_client_with_no_elicitation_callback_declares_no_elicitation_step_4_3():
    async def run():
        async with Client(elicit_server(), mode="legacy") as client:
            return (await client.call_tool("ask", {})).content[0].text

    assert asyncio.run(run()) == "no form"


def resolver_server(rounds: list[str]) -> MCPServer:
    from typing import Annotated

    from mcp.server.elicitation import AcceptedElicitation, ElicitationResult
    from mcp.server.mcpserver import Context
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.server.mcpserver.resolve import Elicit, Resolve
    from pydantic import BaseModel

    class Confirm(BaseModel):
        approve: bool

    def ask(proposal_id: str, ctx: Context) -> Elicit[Confirm]:
        rounds.append(proposal_id)
        capabilities = ctx.client_capabilities
        if capabilities is None or capabilities.elicitation is None:
            raise ToolError("no form")
        return Elicit(f"Move {proposal_id}?", Confirm)

    server = MCPServer("acme-sdk-resolve", log_level="WARNING")

    @server.tool()
    async def confirm(proposal_id: str, answer: Annotated[ElicitationResult[Confirm], Resolve(ask)]) -> str:
        """Ask the person, then report the answer."""
        return f"{answer.action} {answer.data.approve}" if isinstance(answer, AcceptedElicitation) else answer.action

    return server


def test_a_resolver_asks_under_2026_07_28_by_a_round_trip_and_runs_once_per_round_step_4_3():
    import mcp.types as types

    asked: list[str] = []
    rounds: list[str] = []

    async def person(context, params):
        asked.append(params.message)
        return types.ElicitResult(action="accept", content={"approve": True})

    async def run():
        async with Client(resolver_server(rounds), elicitation_callback=person) as client:
            assert client.protocol_version == "2026-07-28"
            tools = (await client.list_tools()).tools
            return tools[0].input_schema, (await client.call_tool("confirm", {"proposal_id": "PR-0001"})).content[
                0
            ].text

    schema, text = asyncio.run(run())
    assert list(schema["properties"]) == ["proposal_id"]  # the answer is not an argument the model can fill
    assert (text, asked) == ("accept True", ["Move PR-0001?"])
    assert rounds == ["PR-0001", "PR-0001"]  # once to ask, once more on the retried call with the answer


def test_a_resolver_asks_under_2025_11_25_too_and_runs_once_step_4_3():
    import mcp.types as types

    rounds: list[str] = []

    async def person(context, params):
        return types.ElicitResult(action="decline")

    async def run():
        async with Client(resolver_server(rounds), mode="legacy", elicitation_callback=person) as client:
            assert client.protocol_version == "2025-11-25"
            return (await client.call_tool("confirm", {"proposal_id": "PR-0002"})).content[0].text

    assert asyncio.run(run()) == "decline" and rounds == ["PR-0002"]


def test_a_client_with_no_callback_declares_no_elicitation_under_2026_07_28_step_4_3():
    async def run():
        async with Client(resolver_server([])) as client:
            return await client.call_tool("confirm", {"proposal_id": "PR-0003"})

    result = asyncio.run(run())
    assert result.is_error and result.content[0].text.endswith("no form")


def test_a_langgraph_pause_carries_on_in_a_new_compiled_graph_with_the_same_checkpointer_step_4_4():
    from typing import TypedDict

    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import Command, interrupt

    class State(TypedDict, total=False):
        answer: str

    def wait(state: State) -> State:
        return {"answer": interrupt("decide")}

    def graph():
        builder = StateGraph(State)
        builder.add_node("wait", wait)
        builder.add_edge(START, "wait")
        builder.add_edge("wait", END)
        return builder

    saver = InMemorySaver()
    config = {"configurable": {"thread_id": "PR-0001"}}
    graph().compile(checkpointer=saver).invoke({}, config)
    restarted = graph().compile(checkpointer=saver)
    assert restarted.get_state(config).next == ("wait",)
    assert restarted.invoke(Command(resume="approve"), config)["answer"] == "approve"


def test_a_langgraph_node_runs_again_from_its_start_on_resume_step_4_4():
    from typing import TypedDict

    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import Command, interrupt

    class State(TypedDict, total=False):
        answer: str

    ran: list[str] = []

    def wait(state: State) -> State:
        ran.append("before the interrupt")
        return {"answer": interrupt("decide")}

    builder = StateGraph(State)
    builder.add_node("wait", wait)
    builder.add_edge(START, "wait")
    builder.add_edge("wait", END)
    app = builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "PR-0001"}}
    app.invoke({}, config, durability="sync")
    assert app.invoke(Command(resume="approve"), config, durability="sync")["answer"] == "approve"
    assert ran == ["before the interrupt", "before the interrupt"]


def test_langgraph_durability_modes_and_the_default_step_4_4():
    from typing import get_args

    from langgraph.pregel import Pregel
    from langgraph.types import Durability

    assert set(get_args(Durability)) == {"sync", "async", "exit"}
    assert 'The durability mode for the graph execution, defaults to `"async"`.' in (Pregel.stream.__doc__ or "")


# Module 5: what the lessons say about the pinned Claude Agent SDK, checked against it, with no program started.


def test_the_agent_sdk_is_pinned_and_carries_claude_code_2_1_358_step_5_1():
    from claude_agent_sdk._cli_version import __cli_version__

    assert importlib.metadata.version("claude-agent-sdk") == "0.2.205"
    assert __cli_version__ == "2.1.358"


def test_the_agent_sdk_accepts_mcp_2_step_5_1():
    requires = importlib.metadata.requires("claude-agent-sdk") or []
    assert "mcp<3.0.0,>=1.23.0" in requires


def test_query_takes_a_transport_with_six_methods_step_5_1():
    import inspect

    from claude_agent_sdk import Transport, query

    assert "transport" in inspect.signature(query).parameters
    assert Transport.__abstractmethods__ == {"connect", "write", "read_messages", "close", "is_ready", "end_input"}


def test_the_testing_package_holds_only_a_session_store_check_step_5_1():
    import pkgutil

    import claude_agent_sdk.testing

    assert [module.name for module in pkgutil.iter_modules(claude_agent_sdk.testing.__path__)] == [
        "session_store_conformance"
    ]


def test_the_permission_modes_step_5_1():
    from typing import get_args

    from claude_agent_sdk import PermissionMode

    assert set(get_args(PermissionMode)) == {"default", "acceptEdits", "plan", "bypassPermissions", "dontAsk", "auto"}


def command_for(options):
    from claude_agent_sdk._internal.transport.subprocess_cli import SubprocessCLITransport

    return SubprocessCLITransport(prompt="p", options=options)._build_command()


def test_the_options_reach_claude_code_as_command_line_flags_step_5_1():
    # So a custom transport never sees them: the recorded player of Module 5 reads them from the options instead.
    from claude_agent_sdk import ClaudeAgentOptions

    options = ClaudeAgentOptions(
        cli_path="claude", system_prompt="B", tools=[], setting_sources=[], permission_mode="dontAsk", max_turns=6,
        max_budget_usd=0.5, allowed_tools=["mcp__dock__free_bays"], disallowed_tools=["mcp__dock__decide"],
    )  # fmt: skip
    command = command_for(options)
    flags = ["--system-prompt=B", "--tools=", "--setting-sources=", "--permission-mode=dontAsk", "--max-turns=6"]
    flags += ["--max-budget-usd=0.5", "--allowedTools=mcp__dock__free_bays", "--disallowedTools=mcp__dock__decide"]
    for flag in flags:
        assert flag in command, flag
    assert not any(part.startswith("--tools") for part in command_for(ClaudeAgentOptions(cli_path="claude")))


def test_a_dict_of_servers_puts_their_headers_on_the_command_line_and_a_path_does_not_step_5_2():
    from claude_agent_sdk import ClaudeAgentOptions

    header = {"Authorization": "Bearer invented-test-token-0000"}
    remote = {"dock": {"type": "http", "url": "https://dock.acme.example/mcp", "headers": header}}
    command = command_for(ClaudeAgentOptions(cli_path="claude", mcp_servers=remote))
    assert any("invented-test-token-0000" in part for part in command)
    command = command_for(ClaudeAgentOptions(cli_path="claude", mcp_servers="/srv/acme/mcp.json"))
    assert "/srv/acme/mcp.json" in command and not any("invented-test-token" in part for part in command)


def test_an_in_process_server_is_a_low_level_mcp_server_and_mcpserver_keeps_one_step_5_2():
    from claude_agent_sdk import create_sdk_mcp_server
    from mcp.server.lowlevel.server import Server

    config = create_sdk_mcp_server("telematics", "1.0.0", tools=[])
    assert config["type"] == "sdk" and isinstance(config["instance"], Server)
    # dock_server.in_process passes this private attribute of mcp 2.4.1's MCPServer.
    assert isinstance(MCPServer("acme-dock")._lowlevel_server, Server)


def test_can_use_tool_is_shadowed_by_an_allowed_tool_and_by_bypass_permissions_step_5_3():
    import warnings

    from claude_agent_sdk import CanUseToolShadowedWarning, ClaudeAgentOptions
    from claude_agent_sdk._internal.permissions import configure_can_use_tool

    async def check(*_):
        raise AssertionError("never called")

    for options in (
        ClaudeAgentOptions(can_use_tool=check, allowed_tools=["mcp__dock__free_bays"]),
        ClaudeAgentOptions(can_use_tool=check, permission_mode="bypassPermissions"),
    ):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            assert configure_can_use_tool(options).permission_prompt_tool_name == "stdio"
        assert [warning.category for warning in caught] == [CanUseToolShadowedWarning]


def test_a_hook_matcher_can_block_when_its_hook_fails_step_5_3():
    from claude_agent_sdk import HookMatcher

    assert HookMatcher().on_failure is None  # unset counts a failure as no decision
    assert HookMatcher(on_failure="block").on_failure == "block"
