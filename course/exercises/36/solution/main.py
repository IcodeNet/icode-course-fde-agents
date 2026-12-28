"""Step 3.4: an MCP client that signs in. Before it trusts a server, the coordinator reads the server's protected
resource metadata; then the MCP SDK's OAuth support gets it a token for each server, from Acme Freight's identity
provider only, and sends each token only to the server it is for.

Everything runs offline: the identity provider and both MCP servers are served in-process. Run it with
`python main.py`.
"""

import asyncio
import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any
from urllib.parse import urlsplit

import httpx2
from mcp import Client
from mcp.client.oauth import ClientCredentialsAuth
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, SecretStr, ValidationError
from starlette.applications import Starlette

from idp import ISSUER, FakeIdP
from servers import DOCK, TRACKER, make_app

CLIENT_ID = "acme-coordinator"
# What the coordinator asks each server for: the least each job needs (step 3.1).
SCOPES = {DOCK: ["dock:read"], TRACKER: ["tracker:read"]}


class SignInProblem(Exception):
    """A server that cannot be signed in to as expected."""


class Discovered(BaseModel):
    """What a server's protected resource metadata (RFC 9728) says about it."""

    resource: str
    authorization_servers: list[str]
    scopes_supported: list[str]


async def discover(http: httpx2.AsyncClient, server_url: str) -> Discovered:
    """Ask `server_url` with no token, and read the metadata its answer points to:

    - POST server_url with the JSON body {} and no token. Any status but 401 raises SignInProblem("<server_url>
      answered <status> without a token, so it is not protected.").
    - The 401's WWW-Authenticate header holds resource_metadata="<url>". With none, SignInProblem("<server_url> does
      not say where its metadata is.").
    - That url must be an https url on the server's own host (read with urllib.parse.urlsplit); otherwise
      SignInProblem("<server_url> points to metadata on another host, <that url's host, or "none">."), and nothing is
      fetched there. A url that cannot be read at all gives the same problem, with "none".
    - GET that url; its JSON gives resource, authorization_servers and scopes_supported (an empty list if missing).
      Any status but 200, a body that is not a JSON object, or a resource that is not a string or
      authorization_servers that is not a list of strings: SignInProblem("<server_url>'s metadata could not be
      read.").
    """
    first = await http.post(server_url, json={})
    if first.status_code != 401:
        raise SignInProblem(f"{server_url} answered {first.status_code} without a token, so it is not protected.")
    header = first.headers.get("www-authenticate", "")
    marker = 'resource_metadata="'
    if marker not in header:
        raise SignInProblem(f"{server_url} does not say where its metadata is.")
    url = header.split(marker, 1)[1].split('"', 1)[0]
    try:
        where = urlsplit(url)
    except ValueError:  # not a url at all, such as "https://["
        raise SignInProblem(f"{server_url} points to metadata on another host, none.") from None
    if where.scheme != "https" or where.netloc != urlsplit(server_url).netloc:
        raise SignInProblem(f"{server_url} points to metadata on another host, {where.netloc or 'none'}.")
    unreadable = SignInProblem(f"{server_url}'s metadata could not be read.")
    answer = await http.get(url)
    try:
        body = answer.json()
    except ValueError as error:
        raise unreadable from error
    if answer.status_code != 200 or not isinstance(body, dict):
        raise unreadable
    try:
        return Discovered(
            resource=body["resource"],
            authorization_servers=body["authorization_servers"],
            scopes_supported=body.get("scopes_supported", []),
        )
    except (KeyError, ValidationError) as error:
        raise unreadable from error


def preflight(found: Discovered, server_url: str, needed: list[str]) -> list[str]:
    """What stops the coordinator from signing in to this server as expected, in this order:

    - the metadata's resource is not server_url: "The metadata is for <resource>, not <server_url>."
    - ISSUER is not among its authorization_servers: "<server_url> sends clients to <the servers, joined by ", ">,
      not to Acme Freight's identity provider."
    - each needed scope it does not offer, in sorted order: "<server_url> does not offer <scope>."
    An empty list means go ahead.
    """
    problems = []
    if found.resource != server_url:
        problems.append(f"The metadata is for {found.resource}, not {server_url}.")
    if ISSUER not in found.authorization_servers:
        sent_to = ", ".join(found.authorization_servers)
        problems.append(f"{server_url} sends clients to {sent_to}, not to Acme Freight's identity provider.")
    problems += [f"{server_url} does not offer {scope}." for scope in sorted(set(needed) - set(found.scopes_supported))]
    return problems


def make_auth(server_url: str, secret: SecretStr, factory: Callable[[], httpx2.AsyncClient]) -> ClientCredentialsAuth:
    """The SDK's client credentials sign-in for one server: ClientCredentialsAuth for server_url, with issuer ISSUER
    (so the secret goes to Acme Freight's identity provider only, whatever a server's metadata says), CLIENT_ID, the
    secret's value, scopes SCOPES[server_url], and http_client_factory=factory for its own requests."""
    return ClientCredentialsAuth(
        server_url,
        issuer=ISSUER,
        client_id=CLIENT_ID,
        client_secret=secret.get_secret_value(),
        scopes=SCOPES[server_url],
        http_client_factory=factory,
    )


@asynccontextmanager
async def connect(
    server_url: str,
    auth: ClientCredentialsAuth,
    factory: Callable[..., httpx2.AsyncClient],
) -> AsyncIterator[Client]:
    """An MCP client for server_url over HTTP, whose requests sign in with `auth`. Given."""
    async with factory(auth=auth) as http:
        async with Client(streamable_http_client(server_url, http_client=http)) as client:
            yield client


async def ask_all(
    secret: SecretStr,
    factory: Callable[..., httpx2.AsyncClient],
    calls: list[tuple[str, str]],
) -> list[dict[str, Any]]:
    """Call each (server_url, tool) in `calls`, in order, with no arguments, and return each result's structured
    content.

    First, before any sign-in, check every server in `calls`, in the order they first appear: discover it with a
    client from factory() (no auth), then preflight it with SCOPES[server_url]. Any problem raises
    SignInProblem(<the problems, joined by spaces>), so no secret and no token is sent to any server.
    Then each server gets one make_auth and one connect, made the first time it is called and kept open for its
    later calls, so each server's token is fetched once and goes only to that server."""
    for server_url in dict.fromkeys(server_url for server_url, _ in calls):
        async with factory() as http:
            found = await discover(http, server_url)
        problems = preflight(found, server_url, SCOPES[server_url])
        if problems:
            raise SignInProblem(" ".join(problems))
    results = []
    async with AsyncExitStack() as stack:
        clients: dict[str, Client] = {}
        for server_url, tool in calls:
            if server_url not in clients:
                auth = make_auth(server_url, secret, factory)
                clients[server_url] = await stack.enter_async_context(connect(server_url, auth, factory))
            results.append((await clients[server_url].call_tool(tool, {})).structured_content or {})
    return results


def network(
    idp: FakeIdP, apps: dict[str, Starlette], others: dict[str, httpx2.AsyncBaseTransport] | None = None
) -> Callable[..., httpx2.AsyncClient]:
    """A maker of HTTP clients that reach the identity provider and the servers in-process, by their names, and any
    `others` (a test's recording of a host that must never be called). An app can be started only once. Given."""
    mounts: dict[str, httpx2.AsyncBaseTransport] = {ISSUER: httpx2.ASGITransport(app=idp.app)}
    mounts |= {"https://" + url.split("/")[2]: httpx2.ASGITransport(app=app) for url, app in apps.items()}
    mounts |= others or {}
    return lambda **options: httpx2.AsyncClient(mounts=mounts, **options)


@asynccontextmanager
async def running(apps: dict[str, Starlette]) -> AsyncIterator[None]:
    """Start every app, as a web server would, and stop them after the block. Given."""
    async with AsyncExitStack() as stack:
        for app in apps.values():
            await stack.enter_async_context(app.router.lifespan_context(app))
        yield


async def show() -> None:
    secret = SecretStr(secrets.token_urlsafe(24))  # in production, step 3.2's client_secret reads it
    idp = FakeIdP({CLIENT_ID: (secret.get_secret_value(), {"dock:read", "tracker:read"})})
    received: list[str] = []
    apps = {
        DOCK: make_app(DOCK, "dock:read", received),
        TRACKER: make_app(TRACKER, "tracker:read", received),
    }
    factory = network(idp, apps)
    async with running(apps):
        async with factory() as http:
            for url in (DOCK, TRACKER):
                found = await discover(http, url)
                print(
                    url,
                    "-> sign in at",
                    found.authorization_servers,
                    "| problems:",
                    preflight(found, url, SCOPES[url]),
                )
        for result in await ask_all(secret, factory, [(DOCK, "whoami"), (TRACKER, "whoami"), (DOCK, "whoami")]):
            print("  whoami:", result)
    print("Tokens issued, by audience:", [claims["aud"] for claims in idp.issued])


if __name__ == "__main__":
    asyncio.run(show())
