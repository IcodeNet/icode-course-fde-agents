"""A pretend copy of Acme Freight's identity provider, served as a web app in-process. Given.

It signs tokens as JWTs (JSON Web Tokens) with an RSA key made when this file is imported: the key exists only in
memory, for this process, and no token leaves the test. It answers two requests, as a real identity provider does:

- GET /.well-known/oauth-authorization-server: its metadata (RFC 8414), which says where to ask for tokens.
- POST /token: a token for a registered program (the client credentials grant, RFC 6749 section 4.4), or a token
  swapped for a person's token (token exchange, RFC 8693).

A program proves who it is with its client id and client secret, in the Authorization header ("client_secret_basic")
or in the form ("client_secret_post"), never both: a request that uses both is refused with invalid_request, as RFC
6749 section 2.3 asks. The test makes each secret with secrets.token_urlsafe, so no secret is ever written in a file.
`requests` records each token request without its secret or token, where the secret came ("basic", "post" or
"both") and whether the form held one ("secret_in_form", "yes" or "no"), so a test can count and check them;
`issued` keeps the claims of every token it signs. Every token's header says "typ": "at+jwt", the type RFC 9068
gives an access token, so a server can tell it from other kinds of token.

Being registered is not enough to exchange a person's token: `exchanges` says which program may exchange a token
issued for the coordinator, and for which systems (RFC 8693 leaves that choice to the identity provider). Any other
program gets unauthorized_client, and a listed program asking for a system not on its list gets invalid_target.
A subject token that is not a good access token for the coordinator (wrong type, signature, issuer or audience, or
expired) gets invalid_request, as RFC 8693 section 2.2.2 asks.
"""

import base64
import binascii
import hmac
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
MANIFESTS_API = "https://manifests.acme-freight.example"
DOCK_MCP = "https://dock.acme-freight.example/mcp"
# Which program may exchange a person's token for the coordinator, and for which systems: only the coordinator, and
# only for the manifest system.
EXCHANGES = {"acme-coordinator": {MANIFESTS_API}}
SIGNING_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_KEY = SIGNING_KEY.public_key()  # what a server needs to check a signature; it can sign nothing

# The systems a token can be for (its audience), and the scopes each one understands.
RESOURCES = {
    DOCK_MCP: {"dock:read", "dock:propose"},
    "https://tracker.acme-freight.example": {"tracker:read"},
    "https://tracker.acme-freight.example/mcp": {"tracker:read"},
    MANIFESTS_API: {"manifests:read"},
}


# The claims a resource server requires in every access token. PyJWT checks exp only when it is there, so a token
# with no expiry would otherwise live for ever. Step 2.2's verifier requires these and more.
REQUIRED_CLAIMS = ["exp", "iss", "aud", "sub"]
ACCESS_TOKEN_JWT = "at+jwt"  # the "typ" header RFC 9068 gives a JWT access token


def access_token_claims(token: str, audience: str) -> dict[str, Any]:
    """The claims of an access token for `audience`, checked as this course's resource servers check one: the "typ"
    header ACCESS_TOKEN_JWT (so another kind of token, such as an ID token, is refused), the signature with
    PUBLIC_KEY and RS256 only, the issuer, the audience, the expiry and every claim in REQUIRED_CLAIMS. Raises a
    jwt.PyJWTError for any failure."""
    if jwt.get_unverified_header(token).get("typ") != ACCESS_TOKEN_JWT:
        raise jwt.InvalidTokenError("Not an access token.")
    claims: dict[str, Any] = jwt.decode(
        token,
        PUBLIC_KEY,
        algorithms=["RS256"],
        audience=audience,
        issuer=ISSUER,
        options={"require": REQUIRED_CLAIMS},
    )
    return claims


def oauth_error(code: str, status: int = 400) -> JSONResponse:
    """An OAuth error answer: a code from the standard and nothing else, never a secret or a token."""
    return JSONResponse({"error": code}, status_code=status)


class FakeIdP:
    """The identity provider. `clients` maps each registered program's client id to its secret and the scopes it may
    have; `clock` gives the time in seconds, so a test can move it; `exchanges` is EXCHANGES unless a test gives
    another. That default exists only in this fake: a real identity provider lets no program exchange tokens until
    the customer's administrator says which may, for which systems. `faults` lets a test make it misbehave, in an
    exchanged token:

    - "wider" adds manifests:write; "other-subject" gives another person's sub; "no-subject" gives no sub;
    - "no-actor" leaves out who acts for the person; "actor-as-text" gives act as a plain string, not an object;
    - "other-key" signs it with another key; "other-audience" makes it for the dock server; "two-audiences" makes it
      for the system asked for and the dock server;
    - "longer" makes it outlive the person's own token by an hour;
    - "other-issuer" names another identity provider as its issuer, signed with the same key: some providers sign
      for many issuers (such as a cloud directory with many organisations) with one key, so only the issuer check
      tells such a token apart.
    """

    def __init__(
        self,
        clients: dict[str, tuple[str, set[str]]],
        clock: Callable[[], float] = time.time,
        exchanges: dict[str, set[str]] | None = None,
    ) -> None:
        self.clients = clients
        self.clock = clock
        self.exchanges = EXCHANGES if exchanges is None else exchanges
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

    def sign(self, claims: dict[str, Any], key: rsa.RSAPrivateKey = SIGNING_KEY) -> str:
        return jwt.encode(claims, key, algorithm="RS256", headers={"typ": ACCESS_TOKEN_JWT})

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
            try:
                decoded = base64.b64decode(header[6:], validate=True).decode("utf-8")
            except (binascii.Error, UnicodeDecodeError):  # a broken header proves nothing
                return None
            client_id, _, secret = decoded.partition(":")
            client_id, secret = unquote(client_id), unquote(secret)
        else:
            client_id, secret = str(form.get("client_id", "")), str(form.get("client_secret", ""))
        registered = self.clients.get(client_id)
        # compare_digest takes as long for a near miss as for a far one, so timing gives nothing away
        return (
            client_id
            if registered is not None and hmac.compare_digest(registered[0].encode("utf-8"), secret.encode("utf-8"))
            else None
        )

    async def token(self, request: Request) -> JSONResponse:
        form = await request.form()
        basic = request.headers.get("authorization", "").startswith("Basic ")
        in_form = "client_secret" in form
        recorded = {key: str(value) for key, value in form.items() if key not in ("client_secret", "subject_token")}
        recorded["client_auth"] = "both" if basic and in_form else "basic" if basic else "post"
        recorded["secret_in_form"] = "yes" if in_form else "no"
        self.requests.append(recorded)
        if basic and in_form:
            return oauth_error("invalid_request")  # one way to send the secret, never two (RFC 6749 section 2.3)
        client_id = self._client(request, form)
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
            if client_id not in self.exchanges:
                return oauth_error("unauthorized_client")  # registered, but not allowed to act for people
            if resource not in self.exchanges[client_id]:
                return oauth_error("invalid_target")  # allowed to act for people, but not at this system
            subject = str(form.get("subject_token", ""))
            try:
                if jwt.get_unverified_header(subject).get("typ") != ACCESS_TOKEN_JWT:
                    return oauth_error("invalid_request")  # an ID token or another kind is not an access token
                person = jwt.decode(
                    subject,
                    PUBLIC_KEY,
                    algorithms=["RS256"],
                    audience=COORDINATOR_API,
                    issuer=ISSUER,
                    options={"verify_exp": False, "require": REQUIRED_CLAIMS},  # expiry: by this clock, below
                )
            except jwt.PyJWTError:
                return oauth_error("invalid_request")
            if int(person["exp"]) <= now:
                return oauth_error("invalid_request")
            held = set(str(person["scope"]).split())
            if not set(scopes) <= held & RESOURCES[resource]:
                return oauth_error("invalid_scope")
            given = [*scopes, "manifests:write"] if "wider" in self.faults else scopes
            claims |= {
                "sub": "emp-9999" if "other-subject" in self.faults else person["sub"],
                "act": {"sub": client_id},  # who acts for the person: RFC 8693's actor claim
                "name": person.get("name"),
                "scope": " ".join(given),
                "depot": person.get("depot"),
                "exp": min(int(person["exp"]), now + TOKEN_SECONDS),  # never outlives the person's own token
            }
            claims |= self._exchange_faults(claims, resource, int(person["exp"]))
        else:
            return oauth_error("unsupported_grant_type")
        claims = {key: value for key, value in claims.items() if value is not None}
        claims["jti"] = f"tok-{next(self._ids)}"
        self.issued.append(claims)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048) if "other-key" in self.faults else None
        return JSONResponse(
            {
                "access_token": self.sign(claims) if key is None else self.sign(claims, key),
                "token_type": "Bearer",
                "expires_in": int(claims["exp"]) - now,
                "scope": claims["scope"],
                "issued_token_type": ACCESS_TOKEN_TYPE,
            }
        )

    def _exchange_faults(self, claims: dict[str, Any], resource: str, person_exp: int) -> dict[str, Any]:
        """The changes a test's faults make to an exchanged token; None removes a claim."""
        changes: dict[str, Any] = {}
        if "no-subject" in self.faults:
            changes["sub"] = None
        if "no-actor" in self.faults:
            changes["act"] = None
        if "actor-as-text" in self.faults:
            changes["act"] = claims["client_id"]
        if "other-audience" in self.faults:
            changes["aud"] = DOCK_MCP
        if "two-audiences" in self.faults:
            changes["aud"] = [resource, DOCK_MCP]
        if "longer" in self.faults:
            changes["exp"] = person_exp + 3600
        if "other-issuer" in self.faults:
            changes["iss"] = "https://login.other.example"
        return changes
