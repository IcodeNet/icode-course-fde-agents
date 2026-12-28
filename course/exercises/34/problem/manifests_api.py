"""A pretend copy of Acme Freight's manifest system, served as a web app in-process. Given.

GET /loads lists the loads at the caller's depot: the "depot" claim of an access token for this system (its
audience), sent as "Bearer <token>", with manifests:read. Anything else gets 401, or 403 for a missing scope. Every
caller from a depot sees its full manifests, hazardous goods included: the rules about who may read hazardous
details are left out of this course. Each answered request is written to `log` with the person (sub) and the
program acting for them (act), as the system's own audit trail would.
"""

from typing import Any

import jwt
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from idp import access_token_claims

MANIFESTS = "https://manifests.acme-freight.example"
LOADS = [
    {
        "booking_id": "BK-MID-004",
        "depot": "DEP-MID",
        "goods": "flat-pack furniture",
        "hazardous": False,
    },
    {
        "booking_id": "BK-MID-001",
        "depot": "DEP-MID",
        "goods": "paint, UN1263",  # UN1263: the United Nations number for paint, a flammable liquid
        "hazardous": True,
    },
    {
        "booking_id": "BK-NW-004",
        "depot": "DEP-NW",
        "goods": "chilled food",
        "hazardous": False,
    },
]


class ManifestsApi:
    def __init__(self) -> None:
        self.log: list[dict[str, Any]] = []
        self.app = Starlette(routes=[Route("/loads", self.loads)])

    async def loads(self, request: Request) -> JSONResponse:
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer "):  # a token sent without the word Bearer is refused, not guessed at
            return JSONResponse({"error": "invalid_token"}, status_code=401)
        try:
            claims = access_token_claims(header.removeprefix("Bearer "), MANIFESTS)
        except jwt.PyJWTError:
            return JSONResponse({"error": "invalid_token"}, status_code=401)
        if "manifests:read" not in str(claims.get("scope", "")).split():
            return JSONResponse({"error": "insufficient_scope"}, status_code=403)
        act = claims.get("act")
        if act is not None and not isinstance(act, dict):  # RFC 8693's actor is an object; anything else is refused
            return JSONResponse({"error": "invalid_token"}, status_code=401)
        self.log.append({"sub": claims["sub"], "act": act.get("sub") if act else None})
        return JSONResponse([load for load in LOADS if load["depot"] == claims.get("depot")])
