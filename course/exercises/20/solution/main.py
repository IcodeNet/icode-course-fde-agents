"""Step 2.1: the dock server over HTTP, answering only to its own name and to the depot's own web screen.

Everything runs offline: the HTTP app is called in-process through httpx2.ASGITransport, with no port and no network.
Run it with `python main.py`.
"""

import asyncio
from collections.abc import AsyncIterator, Iterable, Mapping
from contextlib import asynccontextmanager

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette

from dock import add_dock_tools, sample_yard

# The name the customer's network gives the dock server, and the one web page that may call it from a browser: the
# supervisors' screen. Both are invented, under example, which never reaches a real computer.
PUBLIC_HOST = "dock.acme-freight.example"
BASE_URL = f"https://{PUBLIC_HOST}"
MCP_PATH = "/mcp"
OPS_ORIGIN = "https://ops.acme-freight.example"
MAX_BODY_BYTES = 64 * 1024  # no tool call needs more than 64 KiB, so a bigger request is refused unread


def security_settings(host: str, origins: Iterable[str]) -> TransportSecuritySettings:
    """The checks on every HTTP request: DNS rebinding protection on, `host` the only Host header allowed, with or
    without a port (the entries `host` and `host:*`), and `origins` the only Origin headers allowed (a request with no
    Origin, from a program, passes this check)."""
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True, allowed_hosts=[host, f"{host}:*"], allowed_origins=list(origins)
    )


def make_http_app(server: MCPServer, host: str = PUBLIC_HOST, origins: Iterable[str] = (OPS_ORIGIN,)) -> Starlette:
    """The server's Streamable HTTP app at MCP_PATH, with security_settings(host, origins) and requests limited to
    MAX_BODY_BYTES."""
    return server.streamable_http_app(
        streamable_http_path=MCP_PATH,
        transport_security=security_settings(host, origins),
        max_request_body_size=MAX_BODY_BYTES,
    )


def make_dock_server() -> MCPServer:
    """Module 1's dock server, version 1.3.0. Given."""
    server = MCPServer("acme-dock", version="1.3.0", log_level="WARNING")
    add_dock_tools(server, sample_yard())
    return server


@asynccontextmanager
async def serving(app: Starlette) -> AsyncIterator[httpx2.ASGITransport]:
    """Run the app's start-up and shut-down around a block, and give a transport that calls it in-process. Given."""
    async with app.router.lifespan_context(app):
        yield httpx2.ASGITransport(app=app)


@asynccontextmanager
async def mcp_client(
    transport: httpx2.ASGITransport, base_url: str = BASE_URL, headers: Mapping[str, str] | None = None
) -> AsyncIterator[Client]:
    """An MCP client that talks to the app over Streamable HTTP, through `transport`. Given."""
    async with httpx2.AsyncClient(transport=transport, base_url=base_url, headers=dict(headers or {})) as http:
        async with Client(streamable_http_client(base_url + MCP_PATH, http_client=http)) as client:
            yield client


async def show() -> None:
    app = make_http_app(make_dock_server())
    async with serving(app) as transport:
        async with mcp_client(transport) as client:
            result = await client.call_tool("free_bays", {"depot": "DEP-MID"})
            print("Over HTTP:", result.structured_content)
        async with httpx2.AsyncClient(transport=transport, base_url="https://dock.evil.example") as other:
            answer = await other.post(MCP_PATH, json={})
            print("Another name:", answer.status_code, answer.text)


if __name__ == "__main__":
    asyncio.run(show())
