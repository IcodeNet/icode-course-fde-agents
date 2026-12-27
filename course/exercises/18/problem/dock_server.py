"""The dock schedule server as it stands today, version 1.2.0: step 1.4's server, with the same listing. Given: step
1.5 checks its listing against the one that agents already use. Its tools here return fixed answers, because only
their listing matters in this step."""

from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

VERSION = "1.2.0"
DepotId = Annotated[
    Literal["DEP-MID", "DEP-NW"],
    Field(description="The depot: DEP-MID (the Midlands hub) or DEP-NW (the North West hub)."),
]
BookingId = Annotated[str, Field(pattern=r"^BK-(MID|NW)-\d{3}$", description="A booking id, such as BK-MID-004.")]
BayNumber = Annotated[int, Field(ge=1, le=8, description="A bay number, from 1 to 8.")]
Cursor = Annotated[str, Field(pattern=r"^pg_\d{1,6}$", description="The next_cursor of the page before, to read on.")]
READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)
DRAFT = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=True)


class BookingView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    booking_id: str
    bay: int
    vehicle: str
    arrives: str


class BookingPage(BaseModel):
    """At most PAGE_SIZE bookings, and the cursor to read on, or None on the last page."""

    model_config = ConfigDict(extra="forbid")
    depot: str
    bookings: list[BookingView]
    next_cursor: str | None
    total: int


class ProposalView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposal_id: str
    booking_id: str
    from_bay: int
    to_bay: int
    status: Literal["waiting for a supervisor"] = "waiting for a supervisor"


def make_dock_server() -> MCPServer:
    server = MCPServer("acme-dock", version=VERSION, log_level="WARNING")

    @server.tool(name="bay_plan", annotations=READ)
    async def bay_plan(depot: DepotId, cursor: Cursor | None = None) -> BookingPage:
        """Today's bookings at one depot, 20 at a time. If next_cursor is set, call again with it to read on."""
        return BookingPage(depot=depot, bookings=[], next_cursor=None, total=0)

    @server.tool(name="free_bays", annotations=READ)
    async def free_bays(depot: DepotId) -> list[int]:
        """The bays at one depot that have no booking today."""
        return [6, 8]

    @server.tool(name="propose_move", annotations=DRAFT)
    async def propose_move(booking_id: BookingId, bay: BayNumber) -> ProposalView:
        """Propose moving a booking to another bay. It changes nothing until a supervisor approves it."""
        return ProposalView(proposal_id="PR-0001", booking_id=booking_id, from_bay=1, to_bay=bay)

    return server
