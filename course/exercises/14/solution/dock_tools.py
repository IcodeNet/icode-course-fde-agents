"""The dock schedule's three tools from step 1.1, given, so this step's server is the whole server.

Read the solution of step 1.1 for how they are built. This step adds what the agent reads (resources) and what a
person picks (a prompt) beside them.
"""

from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from yard import BAYS, Proposal, Yard

DepotId = Annotated[
    Literal["DEP-MID", "DEP-NW"],
    Field(description="The depot: DEP-MID (the Midlands hub) or DEP-NW (the North West hub)."),
]
BookingId = Annotated[str, Field(pattern=r"^BK-(MID|NW)-\d{3}$", description="A booking id, such as BK-MID-004.")]
BayNumber = Annotated[int, Field(ge=1, le=8, description="A bay number, from 1 to 8.")]
READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
DRAFT = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)


def add_dock_tools(server: MCPServer, yard: Yard) -> None:
    """Register bay_plan, free_bays and propose_move on `server`, over `yard`."""

    @server.tool(name="bay_plan", annotations=READ)
    async def bay_plan(depot: DepotId) -> str:
        """Today's bookings at one depot: booking id, bay, vehicle and expected arrival, by bay."""
        return "\n".join(f"{b.booking_id}: bay {b.bay}, {b.vehicle}, due {b.arrives}" for b in yard.at(depot))

    @server.tool(name="free_bays", annotations=READ)
    async def free_bays(depot: DepotId) -> list[int]:
        """The bays at one depot that have no booking today."""
        taken = {b.bay for b in yard.at(depot)}
        return [bay for bay in BAYS if bay not in taken]

    @server.tool(name="propose_move", annotations=DRAFT)
    async def propose_move(booking_id: BookingId, bay: BayNumber) -> str:
        """Propose moving a booking to another bay. It changes nothing until a supervisor approves it."""
        booking = yard.bookings.get(booking_id)
        if booking is None:
            raise ToolError(f"No booking {booking_id} today. Call bay_plan to see the depot's bookings.")
        if booking.bay == bay:
            raise ToolError(f"{booking_id} is already at bay {bay}. Choose another bay.")
        proposal = Proposal(f"PR-{len(yard.proposals) + 1:04d}", booking_id, booking.bay, bay)
        yard.proposals.append(proposal)
        return f"Proposal {proposal.proposal_id}: move {booking_id} from bay {booking.bay} to bay {bay}."
