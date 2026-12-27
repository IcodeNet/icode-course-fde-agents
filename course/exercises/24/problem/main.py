"""Step 2.3: a scope for each tool, and each caller kept to the depot in its token.

Everything runs offline: tokens are signed in memory by identity.py, and the HTTP app is called in-process. Run it
with `python main.py`.
"""

import asyncio
from typing import Any

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import TextContent
from pydantic import BaseModel

from dock import DRAFT, READ, BayNumber, BayPlan, BookingId, DepotId, ProposalView, Yard, plan, propose, sample_yard
from identity import issue
from signin import http_app, mcp_client, secured, serving

# What each scope allows, in the words a caller reads when it lacks one (step 0.1's access map).
SCOPES = {
    "dock:read": "see the bays and the bookings at a depot",
    "dock:propose": "suggest a change to a booking for a person to approve",
}
ASK_IT = "Ask Acme Freight's IT team."
# The depot a booking belongs to, from the middle of its id: BK-MID-004 is at DEP-MID.
DEPOT_OF = {"MID": "DEP-MID", "NW": "DEP-NW"}


class Caller(BaseModel):
    """The caller of the tool that is running, from its access token."""

    client_id: str
    scopes: list[str]
    depot: str | None


def current_caller() -> Caller:
    """The caller of the tool that is running: the client id, scopes and "depot" claim of get_access_token().

    With no access token (the SDK lets no such request reach a tool, so this is a safety net), raise
    ToolError("Sign in first.").
    """
    raise NotImplementedError("Not implemented: current_caller")


def require_scope(caller: Caller, scope: str) -> None:
    """Raise ToolError unless `scope` is one of the caller's scopes:

    "This needs the scope <scope>, to <what SCOPES says it allows>, and your sign-in does not have it. <ASK_IT>"
    """
    raise NotImplementedError("Not implemented: require_scope")


def require_depot(caller: Caller, depot: str) -> None:
    """Raise ToolError unless `depot` is the caller's depot:

    - no depot in the token: "Your sign-in is for no depot. <ASK_IT>"
    - another depot: "Your sign-in is for <caller's depot> only, not <depot>."
    """
    raise NotImplementedError("Not implemented: require_depot")


def make_dock_server(yard: Yard) -> MCPServer:
    """The "acme-dock" server, version "1.5.0", from secured(), with three tools that check the caller first:

    - bay_plan(depot) and free_bays(depot), annotated READ: require_scope "dock:read", then require_depot(depot).
    - propose_move(booking_id, bay), annotated DRAFT: require_scope "dock:propose", then require_depot of the booking's
      depot (DEPOT_OF the middle of its id), before the yard is looked at; the proposal records the caller's
      client_id as proposed_by.
    - whoami() -> Caller, annotated READ: current_caller(), with no other check (step 2.2's tool, kept, so that this
      release removes nothing from the listing).
    """
    raise NotImplementedError("Not implemented: make_dock_server")


def text_of(content: list[Any]) -> str:
    """The text blocks of a result, joined. Given."""
    return "\n".join(block.text for block in content if isinstance(block, TextContent))


async def show() -> None:
    async with serving(http_app(make_dock_server(sample_yard()))) as transport:
        async with mcp_client(transport, issue(client_id="acme-coordinator-nw", depot="DEP-NW")) as client:
            mine = await client.call_tool("free_bays", {"depot": "DEP-NW"})
            print("My depot:", mine.structured_content)
            other = await client.call_tool("free_bays", {"depot": "DEP-MID"})
            print("Another depot:", text_of(other.content))
        async with mcp_client(transport, issue(client_id="acme-ops-screen", scopes="dock:read")) as screen:
            refused = await screen.call_tool("propose_move", {"booking_id": "BK-MID-004", "bay": 6})
            print("No dock:propose:", text_of(refused.content))


if __name__ == "__main__":
    asyncio.run(show())
