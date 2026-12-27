"""The dock schedule's three tools from step 1.2, with structured results, given, so this step's server is the whole
server.

Read the solution of step 1.2 for how they are built. This step adds what the agent reads (resources) and what a
person picks (a prompt) beside them.
"""

from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from yard import BAYS, Proposal, Yard

DepotId = Annotated[
    Literal["DEP-MID", "DEP-NW"],
    Field(description="The depot: DEP-MID (the Midlands hub) or DEP-NW (the North West hub)."),
]
BookingId = Annotated[str, Field(pattern=r"^BK-(MID|NW)-\d{3}$", description="A booking id, such as BK-MID-004.")]
BayNumber = Annotated[int, Field(ge=1, le=8, description="A bay number, from 1 to 8.")]
READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
DRAFT = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)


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


def add_dock_tools(server: MCPServer, yard: Yard) -> None:
    """Register bay_plan, free_bays and propose_move on `server`, over `yard`."""

    def plan(depot: str) -> BayPlan:
        bookings = yard.at(depot)
        taken = {b.bay for b in bookings}
        views = [
            BookingView(booking_id=b.booking_id, bay=b.bay, vehicle=b.vehicle, arrives=b.arrives) for b in bookings
        ]
        return BayPlan(depot=depot, bookings=views, free_bays=[bay for bay in BAYS if bay not in taken])

    @server.tool(name="bay_plan", annotations=READ)
    async def bay_plan(depot: DepotId) -> BayPlan:
        """Today's bookings and free bays at one depot."""
        return plan(depot)

    @server.tool(name="free_bays", annotations=READ)
    async def free_bays(depot: DepotId) -> list[int]:
        """The bays at one depot that have no booking today."""
        return plan(depot).free_bays

    @server.tool(name="propose_move", annotations=DRAFT)
    async def propose_move(booking_id: BookingId, bay: BayNumber) -> ProposalView:
        """Propose moving a booking to another bay. It changes nothing until a supervisor approves it."""
        booking = yard.bookings.get(booking_id)
        if booking is None:
            raise ToolError(f"No booking {booking_id} today. Call bay_plan to see the depot's bookings.")
        if booking.bay == bay:
            raise ToolError(f"{booking_id} is already at bay {bay}. Choose another bay.")
        proposal = Proposal(f"PR-{len(yard.proposals) + 1:04d}", booking_id, booking.bay, bay)
        yard.proposals.append(proposal)
        return ProposalView(proposal_id=proposal.proposal_id, booking_id=booking_id, from_bay=booking.bay, to_bay=bay)
