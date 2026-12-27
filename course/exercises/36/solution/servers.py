"""Two of Acme Freight's MCP servers, secured as in step 2.2, served as web apps in-process. Given.

- The dock server at https://dock.acme-freight.example/mcp, which needs dock:read.
- The tracker server at https://tracker.acme-freight.example/mcp, which needs tracker:read.

Each is a resource server: it checks every token's signature, issuer and audience (itself), answers 401 with its
protected resource metadata (RFC 9728) when a request has no good token, and has the tool whoami. `received` keeps
the audience of every token each server accepted, so a test can see which token went where.
"""

from typing import Any

import jwt
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel
from starlette.applications import Starlette

from idp import ISSUER, PUBLIC_KEY

DOCK = "https://dock.acme-freight.example/mcp"
TRACKER = "https://tracker.acme-freight.example/mcp"
READ = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)


class Caller(BaseModel):
    server: str
    client_id: str
    scopes: list[str]


class Verifier:
    """The SDK calls verify_token for every request that carries a bearer token."""

    def __init__(self, audience: str, received: list[str]) -> None:
        self.audience, self.received = audience, received

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            claims: dict[str, Any] = jwt.decode(
                token,
                PUBLIC_KEY,
                algorithms=["RS256"],
                audience=self.audience,
                issuer=ISSUER,
            )
        except jwt.PyJWTError:
            return None
        self.received.append(str(claims["aud"]))
        return AccessToken(
            token=token,
            client_id=str(claims["client_id"]),
            scopes=str(claims["scope"]).split(),
            expires_at=int(claims["exp"]),
            resource=str(claims["aud"]),
            subject=str(claims["sub"]),
            claims=claims,
        )


def make_app(url: str, scope: str, received: list[str], issuer: str = ISSUER) -> Starlette:
    """The secured MCP server at `url` that needs `scope`, as an HTTP app. `issuer` is the identity provider its
    metadata names: a test passes another one to play a server that sends clients somewhere else."""
    host = url.split("/")[2]
    settings = AuthSettings.model_validate(
        {
            "issuer_url": issuer,
            "resource_server_url": url,
            "required_scopes": [scope],
            "scopes_supported": [scope],
            "validate_token_resource": True,
        }
    )
    server = MCPServer(
        host.split(".")[0],
        log_level="WARNING",
        token_verifier=Verifier(url, received),
        auth=settings,
    )

    @server.tool(name="whoami", annotations=READ)
    async def whoami() -> Caller:
        """Who this server thinks you are."""
        access = get_access_token()
        assert access is not None  # the SDK lets no request without a token reach a tool
        return Caller(server=host, client_id=access.client_id, scopes=access.scopes)

    return server.streamable_http_app(
        streamable_http_path="/mcp",
        transport_security=TransportSecuritySettings(allowed_hosts=[host, f"{host}:*"]),
    )
