"""Step 2.2's sign-in, given: the token checks and the server's settings as a resource server.

Read the solution of step 2.2 for how they are built. This step decides what a signed-in caller may do.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx2
import jwt
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette

from identity import AUDIENCE, ISSUER, PUBLIC_KEY

PUBLIC_HOST = "dock.acme-freight.example"
BASE_URL = f"https://{PUBLIC_HOST}"
MCP_PATH = "/mcp"
OPS_ORIGIN = "https://ops.acme-freight.example"
MAX_BODY_BYTES = 64 * 1024
LEEWAY_SECONDS = 30


class DockTokenVerifier:
    """Checks each token's signature, algorithm, issuer, audience, expiry and claims, as in step 2.2."""

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            claims: dict[str, Any] = jwt.decode(
                token,
                PUBLIC_KEY,
                algorithms=["RS256"],
                audience=AUDIENCE,
                issuer=ISSUER,
                leeway=LEEWAY_SECONDS,
                options={"require": ["iss", "aud", "sub", "client_id", "scope", "iat", "exp"]},
            )
        except jwt.PyJWTError:
            return None
        if not isinstance(claims["scope"], str):
            return None
        return AccessToken(
            token=token,
            client_id=str(claims["client_id"]),
            scopes=str(claims["scope"]).split(),
            expires_at=int(claims["exp"]) + LEEWAY_SECONDS,
            resource=AUDIENCE if isinstance(claims["aud"], list) and AUDIENCE in claims["aud"] else str(claims["aud"]),
            subject=str(claims["sub"]),
            claims=claims,
        )


def secured(name: str, version: str) -> MCPServer:
    """A new server that lets in only callers with a valid token and the scope dock:read."""
    settings = AuthSettings.model_validate(
        {
            "issuer_url": ISSUER,
            "resource_server_url": AUDIENCE,
            "required_scopes": ["dock:read"],
            "scopes_supported": ["dock:read", "dock:propose"],
            "validate_token_resource": True,
        }
    )
    return MCPServer(name, version=version, log_level="WARNING", token_verifier=DockTokenVerifier(), auth=settings)


def http_app(server: MCPServer) -> Starlette:
    """The server's HTTP app with step 2.1's checks: PUBLIC_HOST (with any port), OPS_ORIGIN and MAX_BODY_BYTES."""
    settings = TransportSecuritySettings(allowed_hosts=[PUBLIC_HOST, f"{PUBLIC_HOST}:*"], allowed_origins=[OPS_ORIGIN])
    return server.streamable_http_app(
        streamable_http_path=MCP_PATH, transport_security=settings, max_request_body_size=MAX_BODY_BYTES
    )


@asynccontextmanager
async def serving(app: Starlette) -> AsyncIterator[httpx2.ASGITransport]:
    """Run the app's start-up and shut-down around a block, and give a transport that calls it in-process."""
    async with app.router.lifespan_context(app):
        yield httpx2.ASGITransport(app=app)


@asynccontextmanager
async def mcp_client(transport: httpx2.ASGITransport, token: str) -> AsyncIterator[Client]:
    """An MCP client over HTTP that sends `token` with every request."""
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx2.AsyncClient(transport=transport, base_url=BASE_URL, headers=headers) as http:
        async with Client(streamable_http_client(BASE_URL + MCP_PATH, http_client=http)) as client:
            yield client
