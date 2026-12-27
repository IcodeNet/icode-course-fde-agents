"""The dock schedule server of Module 1 in one file, given: the yard, the result types and the three tools.

Acme Freight is an invented haulier. DEP-MID is the Midlands hub and DEP-NW the North West hub; every booking, lorry
and driver is made up. Module 2 changes how the server is reached and who may call it, not what its tools do.
"""

from dataclasses import dataclass, field
from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

BAYS = range(1, 9)
DepotId = Annotated[
    Literal["DEP-MID", "DEP-NW"],
    Field(description="The depot: DEP-MID (the Midlands hub) or DEP-NW (the North West hub)."),
]
BookingId = Annotated[str, Field(pattern=r"^BK-(MID|NW)-\d{3}$", description="A booking id, such as BK-MID-004.")]
BayNumber = Annotated[int, Field(ge=1, le=8, description="A bay number, from 1 to 8.")]
READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
DRAFT = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)


@dataclass
class Booking:
    booking_id: str
    depot: str
    bay: int
    vehicle: str
    arrives: str
    driver: str  # personal data that no tool result needs


@dataclass(frozen=True)
class Proposal:
    proposal_id: str
    booking_id: str
    from_bay: int
    to_bay: int
    proposed_by: str  # the client that asked for it, from its access token (Module 2)


@dataclass
class Yard:
    bookings: dict[str, Booking]
    proposals: list[Proposal] = field(default_factory=list)

    def at(self, depot: str) -> list[Booking]:
        return sorted((b for b in self.bookings.values() if b.depot == depot), key=lambda b: (b.bay, b.arrives))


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


def plan(yard: Yard, depot: str) -> BayPlan:
    """One depot's plan."""
    bookings = yard.at(depot)
    taken = {b.bay for b in bookings}
    views = [BookingView(booking_id=b.booking_id, bay=b.bay, vehicle=b.vehicle, arrives=b.arrives) for b in bookings]
    return BayPlan(depot=depot, bookings=views, free_bays=[bay for bay in BAYS if bay not in taken])


def propose(yard: Yard, booking_id: str, bay: int, proposed_by: str = "unknown") -> ProposalView:
    """Record a proposal and change nothing else. Raises ToolError for an unknown booking or the same bay."""
    booking = yard.bookings.get(booking_id)
    if booking is None:
        raise ToolError(f"No booking {booking_id} today. Call bay_plan to see the depot's bookings.")
    if booking.bay == bay:
        raise ToolError(f"{booking_id} is already at bay {bay}. Choose another bay.")
    proposal = Proposal(f"PR-{len(yard.proposals) + 1:04d}", booking_id, booking.bay, bay, proposed_by)
    yard.proposals.append(proposal)
    return ProposalView(proposal_id=proposal.proposal_id, booking_id=booking_id, from_bay=booking.bay, to_bay=bay)


def add_dock_tools(server: MCPServer, yard: Yard) -> None:
    """Register Module 1's three tools on `server`, over `yard`, with no check of who is calling."""

    @server.tool(name="bay_plan", annotations=READ)
    async def bay_plan(depot: DepotId) -> BayPlan:
        """Today's bookings and free bays at one depot."""
        return plan(yard, depot)

    @server.tool(name="free_bays", annotations=READ)
    async def free_bays(depot: DepotId) -> list[int]:
        """The bays at one depot that have no booking today."""
        return plan(yard, depot).free_bays

    @server.tool(name="propose_move", annotations=DRAFT)
    async def propose_move(booking_id: BookingId, bay: BayNumber) -> ProposalView:
        """Propose moving a booking to another bay. It changes nothing until a supervisor approves it."""
        return propose(yard, booking_id, bay)


DRIVERS = ("J. Okafor", "M. Lewis", "P. Novak", "S. Iqbal", "R. Evans", "T. Byrne")
TODAY = [(1, 4, "06:00"), (2, 2, "06:20"), (3, 4, "06:40"), (4, 7, "07:00"), (5, 1, "07:20"), (6, 3, "07:40")]
TODAY += [(7, 4, "08:00"), (8, 5, "08:20")]


def sample_yard() -> Yard:
    """A fresh yard: eight bookings at each depot. Bays 6 and 8 are free at both."""
    bookings = {}
    for depot, offset in (("DEP-MID", 100), ("DEP-NW", 200)):
        for number, bay, arrives in TODAY:
            booking_id = f"BK-{depot[4:]}-{number:03d}"
            driver = DRIVERS[(number + offset // 100) % len(DRIVERS)]
            bookings[booking_id] = Booking(booking_id, depot, bay, f"ACME-{offset + number:03d}", arrives, driver)
    return Yard(bookings)
