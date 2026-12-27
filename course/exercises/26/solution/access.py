"""Step 2.3's checks of the caller, given. A refusal is a Refused, so the audit trail can tell it from a failure.

Read the solution of step 2.3 for how they are built.
"""

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel

SCOPES = {
    "dock:read": "see the bays and the bookings at a depot",
    "dock:propose": "suggest a change to a booking for a person to approve",
}
ASK_IT = "Ask Acme Freight's IT team."
DEPOT_OF = {"MID": "DEP-MID", "NW": "DEP-NW"}


class Refused(ToolError):
    """The caller may not do this: no sign-in, a missing scope or another depot."""


class Caller(BaseModel):
    client_id: str
    scopes: list[str]
    depot: str | None


def current_caller() -> Caller:
    access = get_access_token()
    if access is None:
        raise Refused("Sign in first.")
    depot = (access.claims or {}).get("depot")
    return Caller(client_id=access.client_id, scopes=list(access.scopes), depot=str(depot) if depot else None)


def require_scope(caller: Caller, scope: str) -> None:
    if scope not in caller.scopes:
        raise Refused(f"This needs the scope {scope}, to {SCOPES[scope]}, and your sign-in does not have it. {ASK_IT}")


def require_depot(caller: Caller, depot: str) -> None:
    if caller.depot is None:
        raise Refused(f"Your sign-in is for no depot. {ASK_IT}")
    if caller.depot != depot:
        raise Refused(f"Your sign-in is for {caller.depot} only, not {depot}.")
