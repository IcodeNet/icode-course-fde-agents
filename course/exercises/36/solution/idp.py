"""A pretend copy of Acme Freight's identity provider, served as a web app in-process. Given.

It signs tokens as JWTs (JSON Web Tokens) with an RSA key made when this file is imported: the key exists only in
memory, for this process, and no token leaves the test. It answers two requests, as a real identity provider does:

- GET /.well-known/oauth-authorization-server: its metadata (RFC 8414), which says where to ask for tokens.
- POST /token: a token for a registered program (the client credentials grant, RFC 6749 section 4.4), or a token
  swapped for a person's token (token exchange, RFC 8693).

A program proves who it is with its client id and client secret, in the Authorization header ("client_secret_basic")
or in the form ("client_secret_post"). The test makes each secret with secrets.token_urlsafe, so no secret is ever
written in a file. `requests` records each token request without its secret or token, and where the secret came
("basic" or "post"), so a test can count them; `issued` keeps the claims of every token it signs.
"""

import base64
import itertools
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import unquote

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

ISSUER = "https://login.acme-freight.example"
TOKEN_URL = f"{ISSUER}/token"
COORDINATOR_API = "https://coordinator.acme-freight.example"  # the audience of a person's token for the coordinator
CLIENT_CREDENTIALS = "client_credentials"
TOKEN_EXCHANGE = "urn:ietf:params:oauth:grant-type:token-exchange"
ACCESS_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:access_token"
TOKEN_SECONDS = 300  # every token lives five minutes
SIGNING_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_KEY = SIGNING_KEY.public_key()  # what a server needs to check a signature; it can sign nothing

# The systems a token can be for (its audience), and the scopes each one understands.
RESOURCES = {
    "https://dock.acme-freight.example/mcp": {"dock:read", "dock:propose"},
    "https://tracker.acme-freight.example": {"tracker:read"},
    "https://tracker.acme-freight.example/mcp": {"tracker:read"},
    "https://manifests.acme-freight.example": {"manifests:read"},
}


def oauth_error(code: str, status: int = 400) -> JSONResponse:
    """An OAuth error answer: a code from the standard and nothing else, never a secret or a token."""
    return JSONResponse({"error": code}, status_code=status)


class FakeIdP:
    """The identity provider. `clients` maps each registered program's client id to its secret and the scopes it may
    have; `clock` gives the time in seconds, so a test can move it. `faults` lets a test make it misbehave:
    "wider" adds manifests:write to an exchanged token, "other-subject" gives it another person's sub, and
    "no-actor" leaves out who acts for the person."""

    def __init__(self, clients: dict[str, tuple[str, set[str]]], clock: Callable[[], float] = time.time) -> None:
        self.clients = clients
        self.clock = clock
        self.faults: set[str] = set()
        self.requests: list[dict[str, str]] = []
        self.issued: list[dict[str, Any]] = []
        self._ids = itertools.count(1)
        self.app = Starlette(
            routes=[
                Route("/.well-known/oauth-authorization-server", self.metadata),
                Route("/token", self.token, methods=["POST"]),
            ]
        )

    async def metadata(self, request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "issuer": ISSUER,
                "token_endpoint": TOKEN_URL,
                "grant_types_supported": [CLIENT_CREDENTIALS, TOKEN_EXCHANGE],
                "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post"],
                "response_types_supported": ["token"],
                "scopes_supported": sorted(set().union(*RESOURCES.values())),
            }
        )

    def sign(self, claims: dict[str, Any]) -> str:
        return jwt.encode(claims, SIGNING_KEY, algorithm="RS256")

    def person_token(self, sub: str, name: str, scopes: str, depot: str, minutes: int = 60) -> str:
        """A person's token for the coordinator, as the supervisors' chat gets it when they sign in."""
        now = int(self.clock())
        claims = {
            "iss": ISSUER,
            "aud": COORDINATOR_API,
            "sub": sub,
            "client_id": "acme-ops-chat",
            "name": name,
            "scope": scopes,
            "depot": depot,
            "iat": now,
            "exp": now + minutes * 60,
            "jti": f"tok-person-{next(self._ids)}",
        }
        return self.sign(claims)

    def _client(self, request: Request, form: Any) -> str | None:
        """The client id of a program whose secret matches, or None."""
        header = request.headers.get("authorization", "")
        if header.startswith("Basic "):
            client_id, _, secret = base64.b64decode(header[6:]).decode("utf-8").partition(":")
            client_id, secret = unquote(client_id), unquote(secret)
        else:
            client_id, secret = str(form.get("client_id", "")), str(form.get("client_secret", ""))
        registered = self.clients.get(client_id)
        return client_id if registered is not None and registered[0] == secret else None

    async def token(self, request: Request) -> JSONResponse:
        form = await request.form()
        client_id = self._client(request, form)
        recorded = {key: str(value) for key, value in form.items() if key not in ("client_secret", "subject_token")}
        recorded["client_auth"] = "basic" if request.headers.get("authorization", "").startswith("Basic ") else "post"
        self.requests.append(recorded)
        if client_id is None:
            return oauth_error("invalid_client", 401)
        resource = str(form.get("resource", ""))
        if resource not in RESOURCES:
            return oauth_error("invalid_target")
        scopes = str(form.get("scope", "")).split()
        allowed = self.clients[client_id][1] & RESOURCES[resource]
        now = int(self.clock())
        claims: dict[str, Any] = {"iss": ISSUER, "aud": resource, "client_id": client_id, "iat": now}
        if form.get("grant_type") == CLIENT_CREDENTIALS:
            if not set(scopes) <= allowed:
                return oauth_error("invalid_scope")
            claims |= {"sub": client_id, "scope": " ".join(scopes), "exp": now + TOKEN_SECONDS, "depot": "DEP-MID"}
        elif form.get("grant_type") == TOKEN_EXCHANGE:
            if form.get("subject_token_type") != ACCESS_TOKEN_TYPE:
                return oauth_error("invalid_request")
            try:
                person = jwt.decode(
                    str(form.get("subject_token", "")),
                    PUBLIC_KEY,
                    algorithms=["RS256"],
                    audience=COORDINATOR_API,
                    issuer=ISSUER,
                    options={"verify_exp": False},
                )
            except jwt.PyJWTError:
                return oauth_error("invalid_grant")
            if person["exp"] <= now:
                return oauth_error("invalid_grant")
            held = set(str(person["scope"]).split())
            if not set(scopes) <= held & RESOURCES[resource]:
                return oauth_error("invalid_scope")
            given = [*scopes, "manifests:write"] if "wider" in self.faults else scopes
            claims |= {
                "sub": "emp-9999" if "other-subject" in self.faults else person["sub"],
                "act": None if "no-actor" in self.faults else {"sub": client_id},  # who acts: RFC 8693's actor
                "name": person.get("name"),
                "scope": " ".join(given),
                "depot": person.get("depot"),
                "exp": min(int(person["exp"]), now + TOKEN_SECONDS),  # never outlives the person's own token
            }
        else:
            return oauth_error("unsupported_grant_type")
        claims["jti"] = f"tok-{next(self._ids)}"
        self.issued.append(claims)
        return JSONResponse(
            {
                "access_token": self.sign(claims),
                "token_type": "Bearer",
                "expires_in": int(claims["exp"]) - now,
                "scope": claims["scope"],
                "issued_token_type": ACCESS_TOKEN_TYPE,
            }
        )
