"""Tests for step 2.1. The HTTP app runs in-process through httpx2.ASGITransport: no port, no network, no key."""

import asyncio
from typing import Any

import httpx2
from mcp.server.transport_security import TransportSecuritySettings

from main import (
    BASE_URL,
    MAX_BODY_BYTES,
    MCP_PATH,
    OPS_ORIGIN,
    PUBLIC_HOST,
    make_dock_server,
    make_http_app,
    mcp_client,
    security_settings,
    serving,
)

ACCEPT = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "acme-test", "version": "1"},
    },
}


def post(base_url: str = BASE_URL, headers: dict[str, str] | None = None, body: Any = INITIALIZE) -> httpx2.Response:
    async def run():
        async with serving(make_http_app(make_dock_server())) as transport:
            async with httpx2.AsyncClient(transport=transport, base_url=base_url) as http:
                return await http.post(MCP_PATH, json=body, headers={**ACCEPT, **(headers or {})})

    return asyncio.run(run())


# security_settings


def test_the_settings_allow_one_host_and_the_given_origins():
    settings = security_settings("dock.acme-freight.example", ["https://ops.acme-freight.example"])
    assert isinstance(settings, TransportSecuritySettings)
    assert settings.enable_dns_rebinding_protection is True
    assert settings.allowed_hosts == ["dock.acme-freight.example"]
    assert settings.allowed_origins == ["https://ops.acme-freight.example"]
    assert settings.validate_host is True and settings.validate_origin is True


def test_the_settings_take_any_iterable_of_origins():
    settings = security_settings("dock.acme-freight.example", (o for o in ["https://a.example", "https://b.example"]))
    assert settings.allowed_origins == ["https://a.example", "https://b.example"]


# The app: what reaches the server, and what does not.


def test_a_request_to_the_servers_own_name_is_answered():
    answer = post()
    assert answer.status_code == 200 and "mcp-session-id" in answer.headers


def test_each_new_connection_gets_its_own_session():
    assert post().headers["mcp-session-id"] != post().headers["mcp-session-id"]


def test_a_request_under_another_name_is_refused():
    answer = post("https://dock.evil.example")
    assert answer.status_code == 421 and "Host" in answer.text


def test_a_request_to_localhost_is_refused_once_the_server_has_its_name():
    assert post("http://127.0.0.1:8000").status_code == 421


def test_a_web_page_from_another_origin_is_refused():
    answer = post(headers={"Origin": "https://evil.example"})
    assert answer.status_code == 403 and "Origin" in answer.text


def test_the_supervisors_screen_is_allowed():
    assert post(headers={"Origin": OPS_ORIGIN}).status_code == 200


def test_a_program_that_sends_no_origin_is_allowed():
    assert post(headers={}).status_code == 200


def test_a_body_over_the_limit_is_refused():
    big = {**INITIALIZE, "params": {**INITIALIZE["params"], "padding": "x" * MAX_BODY_BYTES}}
    assert post(body=big).status_code == 413


def test_the_limit_is_64_kib():
    assert MAX_BODY_BYTES == 65536


def test_the_app_serves_mcp_at_its_path_and_nowhere_else():
    async def run():
        async with serving(make_http_app(make_dock_server())) as transport:
            async with httpx2.AsyncClient(transport=transport, base_url=BASE_URL) as http:
                return await http.post("/", json=INITIALIZE, headers=ACCEPT)

    assert asyncio.run(run()).status_code == 404


def test_the_app_uses_the_host_and_origins_it_is_given():
    async def run():
        app = make_http_app(make_dock_server(), "dock-test.acme-freight.example", ["https://qa.acme-freight.example"])
        async with serving(app) as transport:
            async with httpx2.AsyncClient(
                transport=transport, base_url="https://dock-test.acme-freight.example"
            ) as http:
                good = await http.post(
                    MCP_PATH, json=INITIALIZE, headers={**ACCEPT, "Origin": "https://qa.acme-freight.example"}
                )
                bad = await http.post(MCP_PATH, json=INITIALIZE, headers={**ACCEPT, "Origin": OPS_ORIGIN})
                return good.status_code, bad.status_code

    assert asyncio.run(run()) == (200, 403)


# An MCP client over HTTP.


def test_an_mcp_client_over_http_calls_the_tools():
    async def run():
        async with serving(make_http_app(make_dock_server())) as transport:
            async with mcp_client(transport) as client:
                tools = sorted(tool.name for tool in (await client.list_tools()).tools)
                plan = await client.call_tool("free_bays", {"depot": "DEP-NW"})
                return tools, plan.structured_content, client.server_info.version

    tools, free, version = asyncio.run(run())
    assert tools == ["bay_plan", "free_bays", "propose_move"] and free == {"result": [6, 8]} and version == "1.4.0"


def test_the_public_host_and_origin_are_invented_names_under_example():
    assert PUBLIC_HOST.endswith(".example") and OPS_ORIGIN.endswith(".example")
