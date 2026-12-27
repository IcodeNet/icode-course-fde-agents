"""Step 1.2: results the agent can read, and errors that help it without showing anything internal.

Everything runs offline, over a yard made in memory. Run it with `python main.py`.
"""

import asyncio
from typing import Annotated, Any, Literal

from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import TextContent, ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from yard import BAYS, BookingNotFound, DepotClosed, Yard, sample_yard

DepotId = Annotated[
    Literal["DEP-MID", "DEP-NW"],
    Field(description="The depot: DEP-MID (the Midlands hub) or DEP-NW (the North West hub)."),
]
BookingId = Annotated[str, Field(pattern=r"^BK-(MID|NW)-\d{3}$", description="A booking id, such as BK-MID-004.")]
BayNumber = Annotated[int, Field(ge=1, le=8, description="A bay number, from 1 to 8.")]
READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
DRAFT = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)

# What the model reads when the failure is ours, not its: no detail, and a clear next step.
UNEXPECTED = "The dock schedule cannot answer right now. Tell the supervisor; do not call this tool again for a while."


class BookingView(BaseModel):
    """One booking as a tool shows it: the fields a bay question needs, and nothing personal."""

    model_config = ConfigDict(extra="forbid")
    booking_id: str
    bay: int
    vehicle: str
    arrives: str = Field(description="Expected arrival, HH:MM")


class BayPlan(BaseModel):
    """Today's plan for one depot. The model and the supervisor's screen read the same fields."""

    model_config = ConfigDict(extra="forbid")
    depot: str
    bookings: list[BookingView]
    free_bays: list[int]


class ProposalView(BaseModel):
    """A proposal as recorded. `status` is always "waiting for a supervisor" on this server."""

    model_config = ConfigDict(extra="forbid")
    proposal_id: str
    booking_id: str
    from_bay: int
    to_bay: int
    status: Literal["waiting for a supervisor"] = "waiting for a supervisor"


def plan_for(yard: Yard, depot: str) -> BayPlan:
    """The BayPlan for one depot: its bookings as BookingView, in the yard's order, and its free bays in order.

    Errors from the yard (DepotClosed, YardUnavailable) are not caught here: the tool turns them into ToolError.
    """
    bookings = yard.at(depot)
    taken = {booking.bay for booking in bookings}
    return BayPlan(
        depot=depot,
        bookings=[
            BookingView(booking_id=b.booking_id, bay=b.bay, vehicle=b.vehicle, arrives=b.arrives) for b in bookings
        ],
        free_bays=[bay for bay in BAYS if bay not in taken],
    )


def to_tool_error(error: Exception) -> ToolError:
    """The ToolError that the model sees for a failure, never with the yard's own message:

    - BookingNotFound: "No booking <id> today. Call bay_plan to see the depot's bookings."
    - DepotClosed: "<depot> is closed until <opens>. Ask again after <opens>."
    - YardUnavailable, or any other exception: UNEXPECTED.
    """
    if isinstance(error, BookingNotFound):
        return ToolError(f"No booking {error.booking_id} today. Call bay_plan to see the depot's bookings.")
    if isinstance(error, DepotClosed):
        return ToolError(f"{error.depot} is closed until {error.opens}. Ask again after {error.opens}.")
    return ToolError(UNEXPECTED)


def make_dock_server(yard: Yard) -> MCPServer:
    """The "acme-dock" server, version "1.0.0", with three tools whose results are structured:

    - bay_plan(depot: DepotId) -> BayPlan, annotated READ.
    - free_bays(depot: DepotId) -> list[int], annotated READ: plan_for(yard, depot).free_bays.
    - propose_move(booking_id: BookingId, bay: BayNumber) -> ProposalView, annotated DRAFT. A booking already at that
      bay raises ToolError("<id> is already at bay <bay>. Choose another bay.").

    Every exception from the yard, or from anything else in a tool, is raised to the client as to_tool_error(error),
    `from None`, so no internal message travels with it.
    """
    server = MCPServer("acme-dock", version="1.0.0", log_level="WARNING")

    @server.tool(name="bay_plan", annotations=READ)
    async def bay_plan_tool(depot: DepotId) -> BayPlan:
        """Today's bookings and free bays at one depot."""
        try:
            return plan_for(yard, depot)
        except Exception as error:
            raise to_tool_error(error) from None

    @server.tool(name="free_bays", annotations=READ)
    async def free_bays_tool(depot: DepotId) -> list[int]:
        """The bays at one depot that have no booking today."""
        try:
            return plan_for(yard, depot).free_bays
        except Exception as error:
            raise to_tool_error(error) from None

    @server.tool(name="propose_move", annotations=DRAFT)
    async def propose_move_tool(booking_id: BookingId, bay: BayNumber) -> ProposalView:
        """Propose moving a booking to another bay. It changes nothing until a supervisor approves it."""
        try:
            booking = yard.lookup(booking_id)
            if booking.bay == bay:
                raise ToolError(f"{booking_id} is already at bay {bay}. Choose another bay.")
            proposal = yard.propose(booking, bay)
        except ToolError:
            raise
        except Exception as error:
            raise to_tool_error(error) from None
        return ProposalView(
            proposal_id=proposal.proposal_id,
            booking_id=proposal.booking_id,
            from_bay=proposal.from_bay,
            to_bay=proposal.to_bay,
        )

    return server


def text_of(content: list[Any]) -> str:
    """The text blocks of a result, joined. Given."""
    return "\n".join(block.text for block in content if isinstance(block, TextContent))


async def show() -> None:
    yard = sample_yard()
    async with Client(make_dock_server(yard)) as client:
        plan = await client.call_tool("bay_plan", {"depot": "DEP-MID"})
        print("Structured:", plan.structured_content["free_bays"] if plan.structured_content else None)
        yard.closed["DEP-NW"] = "05:00"
        closed = await client.call_tool("bay_plan", {"depot": "DEP-NW"})
        print("Closed:", text_of(closed.content))
        yard.offline = True
        down = await client.call_tool("propose_move", {"booking_id": "BK-MID-004", "bay": 6})
        print("Offline:", text_of(down.content))


if __name__ == "__main__":
    asyncio.run(show())
