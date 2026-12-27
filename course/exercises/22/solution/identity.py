"""A pretend copy of Acme Freight's identity provider, the system that signs people and programs in. Given.

It signs access tokens as JWTs (JSON Web Tokens: three base64 parts, a header, the claims and a signature) with an
RSA key made when this file is imported. The key exists only in memory, for this process; nothing here is a real
credential, and no token leaves the test. OTHER_KEY is a second key, for tokens that a forger signs.
"""

import time
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

ISSUER = "https://login.acme-freight.example"  # who signs the tokens
AUDIENCE = "https://dock.acme-freight.example/mcp"  # the server a token is for
SIGNING_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_KEY = SIGNING_KEY.public_key()  # what a server needs to check a signature; it can sign nothing
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def issue(
    client_id: str = "acme-coordinator",
    scopes: str = "dock:read dock:propose",
    depot: str | None = "DEP-MID",
    minutes: int = 5,
    now: int | None = None,
    key: Any = SIGNING_KEY,
    algorithm: str = "RS256",
    **claims: Any,
) -> str:
    """An access token for `client_id`, signed with `key`, valid for `minutes` from `now`.

    The claims follow RFC 9068 (JWT access tokens): iss, aud, sub, client_id, scope (space-separated), iat, exp and
    jti (a unique id), plus Acme Freight's own `depot`. Extra keyword arguments replace or add claims.
    """
    issued = int(time.time()) if now is None else now
    body: dict[str, Any] = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": client_id,
        "client_id": client_id,
        "scope": scopes,
        "iat": issued,
        "exp": issued + minutes * 60,
        "jti": f"tok-{client_id}-{issued}",
    }
    if depot is not None:
        body["depot"] = depot
    body.update(claims)
    return jwt.encode(body, key, algorithm=algorithm)
