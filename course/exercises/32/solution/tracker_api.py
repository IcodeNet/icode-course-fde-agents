"""A pretend copy of Acme Freight's lorry tracker API, served as a web app in-process. Given.

GET /lorries/late lists the lorries running late. Every request needs a token from the identity provider, for this
API (its audience) and with tracker:read; anything else gets 401. `revoked` holds the ids (jti) of tokens the
identity provider has withdrawn before they expire, and `seen` counts the requests, so a test can check retries.
"""

import jwt
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from idp import ISSUER, PUBLIC_KEY

TRACKER = "https://tracker.acme-freight.example"
LATE = [{"vehicle": "ACME-104", "booking_id": "BK-MID-004", "minutes_late": 25}]


class TrackerApi:
    def __init__(self) -> None:
        self.revoked: set[str] = set()
        self.seen = 0
        self.app = Starlette(routes=[Route("/lorries/late", self.late)])

    def _claims(self, request: Request) -> dict[str, object] | None:
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer "):
            return None
        try:
            claims = jwt.decode(header[7:], PUBLIC_KEY, algorithms=["RS256"], audience=TRACKER, issuer=ISSUER)
        except jwt.PyJWTError:
            return None
        if claims.get("jti") in self.revoked or "tracker:read" not in str(claims.get("scope", "")).split():
            return None
        return claims

    async def late(self, request: Request) -> JSONResponse:
        self.seen += 1
        if self._claims(request) is None:
            return JSONResponse({"error": "invalid_token"}, status_code=401, headers={"WWW-Authenticate": "Bearer"})
        return JSONResponse(LATE)
