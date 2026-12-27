"""Step 1.1: the dock schedule server, with narrow, typed tools in place of the demo's run_sql.

Everything runs offline: the server runs inside this program, over a yard made in memory. Run it with `python main.py`.
"""

import asyncio
from typing import Annotated, Any, Literal

from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import TextContent, ToolAnnotations
from pydantic import Field

from yard import BAYS, Proposal, Yard, sample_yard

# The types of the tools' arguments. Each becomes part of the tool's input schema, so the model sees the rule and the
# server refuses an argument that breaks it before any of our code runs.
DepotId = Annotated[
    Literal["DEP-MID", "DEP-NW"],
    Field(description="The depot: DEP-MID (the Midlands hub) or DEP-NW (the North West hub)."),
]
BookingId = Annotated[str, Field(pattern=r"^BK-(MID|NW)-\d{3}$", description="A booking id, such as BK-MID-004.")]
BayNumber = Annotated[int, Field(ge=1, le=8, description="A bay number, from 1 to 8.")]

# What each tier may claim. Read tools change nothing; a draft tool records work for a person and changes nothing in the
# yard. The act tier (moving a booking) is not on this server: Module 4 adds it behind a supervisor's approval.
READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
DRAFT = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)


def bay_plan(yard: Yard, depot: str) -> str:
    """Today's bookings at one depot, one line each, by bay and then by arrival:

    "<booking id>: bay <bay>, <vehicle>, due <arrives>"

    Only the depot asked for, and never the driver's name: the answer does not need it.
    """
    raise NotImplementedError("Not implemented: bay_plan")


def free_bays(yard: Yard, depot: str) -> list[int]:
    """The bays at one depot with no booking today, in order."""
    raise NotImplementedError("Not implemented: free_bays")


def propose_move(yard: Yard, booking_id: str, bay: int) -> str:
    """Record a proposal to move a booking to another bay, and change nothing else.

    - An unknown booking raises ToolError("No booking <id> today. Call bay_plan to see the depot's bookings.").
    - A booking already at that bay raises ToolError("<id> is already at bay <bay>. Choose another bay.").
    - Otherwise it appends a Proposal with the id "PR-0001", "PR-0002", ... (one more than the proposals so far) and
      returns "Proposal <id>: move <booking> from bay <from> to bay <to>. A supervisor must approve it; nothing has
      changed yet."
    """
    raise NotImplementedError("Not implemented: propose_move")


def make_dock_server(yard: Yard) -> MCPServer:
    """The dock schedule server, named "acme-dock", version "0.1.0", over `yard`, with exactly three tools:

    - bay_plan(depot: DepotId) and free_bays(depot: DepotId), annotated READ;
    - propose_move(booking_id: BookingId, bay: BayNumber), annotated DRAFT.

    Each tool's description (its docstring) is written for the model. bay_plan's and free_bays' say "one depot";
    propose_move's starts with "Propose", names "a supervisor" and says it "changes nothing" until then.
    """
    raise NotImplementedError("Not implemented: make_dock_server")


def text_of(content: list[Any]) -> str:
    """The text blocks of a result, joined. Given."""
    return "\n".join(block.text for block in content if isinstance(block, TextContent))


async def show() -> None:
    yard = sample_yard()
    async with Client(make_dock_server(yard)) as client:
        for tool in (await client.list_tools()).tools:
            print(f"{tool.name}: {tool.description}")
        print((await client.call_tool("free_bays", {"depot": "DEP-NW"})).structured_content)
        result = await client.call_tool("propose_move", {"booking_id": "BK-NW-004", "bay": 6})
        print(text_of(result.content))
        refused = await client.call_tool("bay_plan", {"depot": "DEP-SOUTH"})
        print("Refused by the schema:", refused.is_error)


if __name__ == "__main__":
    asyncio.run(show())
