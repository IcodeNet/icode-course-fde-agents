"""Step 2.2: only signed-in callers. The dock server checks every request's access token before any tool runs.

Everything runs offline: the identity provider is a pretend copy in identity.py, with a key made in memory, and the
HTTP app is called in-process. Run it with `python main.py`.
"""

import asyncio
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any

import httpx2
import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel
from starlette.applications import Starlette

from dock import READ, Yard, add_dock_tools, sample_yard
from identity import AUDIENCE, ISSUER, PUBLIC_KEY, issue

PUBLIC_HOST = "dock.acme-freight.example"
BASE_URL = f"https://{PUBLIC_HOST}"
MCP_PATH = "/mcp"
# The claims every token must carry, and the only signing algorithm accepted.
REQUIRED_CLAIMS = ["iss", "aud", "sub", "client_id", "scope", "iat", "exp"]
ALGORITHMS = ["RS256"]
LEEWAY_SECONDS = 30  # how far the two computers' clocks may differ
READ_SCOPE = "dock:read"  # every caller needs at least this
SCOPES_SUPPORTED = ["dock:read", "dock:propose"]  # what the metadata tells a client it can ask for
OPS_ORIGIN = "https://ops.acme-freight.example"
MAX_BODY_BYTES = 64 * 1024


class Caller(BaseModel):
    """Who the server thinks is calling: the tool `whoami` returns it."""

    client_id: str
    scopes: list[str]
    depot: str | None


def read_token(token: str, public_key: RSAPublicKey = PUBLIC_KEY) -> dict[str, Any] | None:
    """The claims of a token that passes every check, or None for any token that does not.

    With jwt.decode: the signature checked with `public_key`, only ALGORITHMS accepted, the issuer ISSUER, the audience
    AUDIENCE, every claim in REQUIRED_CLAIMS present, the expiry and issue time checked with LEEWAY_SECONDS. Any
    jwt.PyJWTError means None, and so does a "scope" claim that is not a string (RFC 9068 says it is one string of
    scopes separated by spaces). A token is never logged or put into an error message.
    """
    try:
        claims: dict[str, Any] = jwt.decode(
            token,
            public_key,
            algorithms=ALGORITHMS,
            audience=AUDIENCE,
            issuer=ISSUER,
            leeway=LEEWAY_SECONDS,
            options={"require": REQUIRED_CLAIMS},
        )
    except jwt.PyJWTError:
        return None
    if not isinstance(claims["scope"], str):
        return None
    return claims


def to_access_token(token: str, claims: Mapping[str, Any]) -> AccessToken:
    """The SDK's AccessToken for a token's claims: client_id, the scopes (the "scope" claim split on spaces),
    expires_at from exp plus LEEWAY_SECONDS (the SDK checks expires_at again, with no leeway of its own), resource
    from aud (AUDIENCE when aud is a list that holds it), subject from sub, and every claim in `claims`."""
    return AccessToken(
        token=token,
        client_id=str(claims["client_id"]),
        scopes=str(claims["scope"]).split(),
        expires_at=int(claims["exp"]) + LEEWAY_SECONDS,
        resource=AUDIENCE if isinstance(claims["aud"], list) and AUDIENCE in claims["aud"] else str(claims["aud"]),
        subject=str(claims["sub"]),
        claims=dict(claims),
    )


class DockTokenVerifier:
    """The SDK calls verify_token for every HTTP request that carries a bearer token. Given."""

    async def verify_token(self, token: str) -> AccessToken | None:
        claims = read_token(token)
        return None if claims is None else to_access_token(token, claims)


def auth_settings() -> AuthSettings:
    """The server as a resource server: tokens come from ISSUER, the server is AUDIENCE, every token needs READ_SCOPE,
    the metadata lists SCOPES_SUPPORTED, and the SDK checks that each token's resource is this server
    (validate_token_resource=True)."""
    return AuthSettings.model_validate(
        {
            "issuer_url": ISSUER,
            "resource_server_url": AUDIENCE,
            "required_scopes": [READ_SCOPE],
            "scopes_supported": SCOPES_SUPPORTED,
            "validate_token_resource": True,
        }
    )


def make_secured_server(yard: Yard) -> MCPServer:
    """The "acme-dock" server, version "1.4.0", with DockTokenVerifier and auth_settings(), Module 1's three tools
    (add_dock_tools) and one more, annotated read-only:

    - whoami() -> Caller: the client_id and scopes of the caller's token (get_access_token()), and its "depot" claim
      or None.
    """
    server = MCPServer(
        "acme-dock", version="1.4.0", log_level="WARNING", token_verifier=DockTokenVerifier(), auth=auth_settings()
    )
    add_dock_tools(server, yard)

    @server.tool(name="whoami", annotations=READ)
    async def whoami() -> Caller:
        """Who this server thinks you are: your client id, your scopes and your depot."""
        access = get_access_token()
        if access is None:  # the SDK lets no request without a token reach a tool
            return Caller(client_id="nobody", scopes=[], depot=None)
        return Caller(client_id=access.client_id, scopes=access.scopes, depot=(access.claims or {}).get("depot"))

    return server


def make_app(yard: Yard) -> Starlette:
    """The secured server's HTTP app with step 2.1's checks: PUBLIC_HOST (with any port), OPS_ORIGIN and
    MAX_BODY_BYTES. Given."""
    settings = TransportSecuritySettings(allowed_hosts=[PUBLIC_HOST, f"{PUBLIC_HOST}:*"], allowed_origins=[OPS_ORIGIN])
    return make_secured_server(yard).streamable_http_app(
        streamable_http_path=MCP_PATH, transport_security=settings, max_request_body_size=MAX_BODY_BYTES
    )


@asynccontextmanager
async def serving(app: Starlette) -> AsyncIterator[httpx2.ASGITransport]:
    """Run the app's start-up and shut-down around a block, and give a transport that calls it in-process. Given."""
    async with app.router.lifespan_context(app):
        yield httpx2.ASGITransport(app=app)


@asynccontextmanager
async def mcp_client(transport: httpx2.ASGITransport, token: str | None = None) -> AsyncIterator[Client]:
    """An MCP client over HTTP that sends `token` as "Authorization: Bearer <token>". Given."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with httpx2.AsyncClient(transport=transport, base_url=BASE_URL, headers=headers) as http:
        async with Client(streamable_http_client(BASE_URL + MCP_PATH, http_client=http)) as client:
            yield client


async def show() -> None:
    async with serving(make_app(sample_yard())) as transport:
        async with httpx2.AsyncClient(transport=transport, base_url=BASE_URL) as http:
            answer = await http.post(MCP_PATH, json={}, headers={"accept": "application/json, text/event-stream"})
            print("No token:", answer.status_code, answer.headers.get("www-authenticate"))
            metadata = await http.get("/.well-known/oauth-protected-resource/mcp")
            print("Where to sign in:", metadata.json()["authorization_servers"])
        async with mcp_client(transport, issue()) as client:
            print("Signed in as:", (await client.call_tool("whoami", {})).structured_content)


if __name__ == "__main__":
    asyncio.run(show())
