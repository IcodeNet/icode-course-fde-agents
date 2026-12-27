"""A pretend copy of Acme Freight's manifest system, served as a web app in-process. Given.

GET /loads lists the loads at the caller's depot: the "depot" claim of a token for this system (its audience) with
manifests:read. Anything else gets 401. Each answered request is written to `log` with the person (sub) and the
program acting for them (act), as the system's own audit trail would.
"""

from typing import Any

import jwt
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from idp import ISSUER, PUBLIC_KEY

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
        "goods": "paint, UN1263",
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
        try:
            claims = jwt.decode(
                header.removeprefix("Bearer "),
                PUBLIC_KEY,
                algorithms=["RS256"],
                audience=MANIFESTS,
                issuer=ISSUER,
            )
        except jwt.PyJWTError:
            return JSONResponse({"error": "invalid_token"}, status_code=401)
        if "manifests:read" not in str(claims.get("scope", "")).split():
            return JSONResponse({"error": "insufficient_scope"}, status_code=403)
        self.log.append({"sub": claims["sub"], "act": (claims.get("act") or {}).get("sub")})
        return JSONResponse([load for load in LOADS if load["depot"] == claims.get("depot")])
