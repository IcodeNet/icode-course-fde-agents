"""Step 4.1: proposals, not actions. The agent proposes; a named supervisor decides; the server carries it out.

Everything runs offline, in memory: the tests set the signed-in caller where the SDK's sign-in puts it. Run it with
`python main.py`.
"""

import asyncio
from typing import Literal

from mcp import Client
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from access import DEPOT_OF, Caller, Refused, current_caller, require_depot, require_scope
from dock import (
    ACT,
    DRAFT,
    READ,
    BayNumber,
    Booking,
    BookingId,
    DepotId,
    Proposal,
    ProposalId,
    ProposalView,
    Yard,
    propose,
    sample_yard,
    view,
)

Decision = Literal["approve", "reject"]


def add_module_2_tools(server: MCPServer, yard: Yard) -> None:
    """free_bays and whoami, with step 2.3's checks, so the listing keeps what agents use. Given."""

    @server.tool(name="free_bays", annotations=READ)
    async def free_bays(depot: DepotId) -> list[int]:
        """The bays at your depot that have no booking today."""
        caller = current_caller()
        require_scope(caller, "dock:read")
        require_depot(caller, depot)
        return yard.free_bays(depot)

    @server.tool(name="whoami", annotations=READ)
    async def whoami() -> Caller:
        """Who this server thinks you are: your client id, your scopes, your depot and your name."""
        return current_caller()


def carry_out(yard: Yard, proposal: Proposal) -> Booking:
    """Make the change a proposal describes: the booking moves to proposal.to_bay and its version goes up by one.
    The proposal's status becomes "done". Returns the booking."""
    booking = yard.bookings[proposal.booking_id]
    booking.bay = proposal.to_bay
    booking.version += 1
    proposal.status = "done"
    return booking


def decide(yard: Yard, proposal_id: str, decision: Decision, caller: Caller) -> Proposal:
    """A supervisor's decision on one proposal, checked in this order:

    1. require_scope(caller, "dock:approve").
    2. A named person: a caller with no name raises
       Refused("A decision needs a named person. Sign in as yourself, not as a program.").
    3. An unknown proposal raises ToolError("No proposal <id>. Call waiting to see the proposals at your depot.").
    4. require_depot(caller, the depot of the proposal's booking).
    5. The caller's client_id is the proposal's proposed_by: Refused("You proposed <id>; another person decides it.").
    6. A proposal that is not "waiting": ToolError("<id> is already <status>.").
    Then "reject" sets the status to "rejected"; "approve" calls carry_out. Either way decided_by is the caller's name.
    """
    require_scope(caller, "dock:approve")
    if not caller.name:
        raise Refused("A decision needs a named person. Sign in as yourself, not as a program.")
    proposal = yard.proposals.get(proposal_id)
    if proposal is None:
        raise ToolError(f"No proposal {proposal_id}. Call waiting to see the proposals at your depot.")
    require_depot(caller, yard.bookings[proposal.booking_id].depot)
    if caller.client_id == proposal.proposed_by:
        raise Refused(f"You proposed {proposal_id}; another person decides it.")
    if proposal.status != "waiting":
        raise ToolError(f"{proposal_id} is already {proposal.status}.")
    proposal.decided_by = caller.name
    if decision == "reject":
        proposal.status = "rejected"
    else:
        carry_out(yard, proposal)
    return proposal


def make_dock_server(yard: Yard) -> MCPServer:
    """The "acme-dock" server, version "1.7.0": free_bays and whoami (add_module_2_tools), and three tools, one per
    tier:

    - propose_move(booking_id, bay) -> ProposalView, DRAFT: require_scope "dock:propose", require_depot of the
      booking (DEPOT_OF the middle of its id), then propose() with the caller's client_id.
    - waiting(depot) -> list[ProposalView], READ: require_scope "dock:approve", require_depot; the proposals at that
      depot whose status is "waiting", in id order.
    - decide(proposal_id, decision) -> ProposalView, ACT: decide() for the current caller.
    """
    server = MCPServer("acme-dock", version="1.7.0", log_level="WARNING")
    add_module_2_tools(server, yard)

    @server.tool(name="propose_move", annotations=DRAFT)
    async def propose_move(booking_id: BookingId, bay: BayNumber) -> ProposalView:
        """Propose moving a booking at your depot to another bay. It changes nothing until a supervisor approves it."""
        caller = current_caller()
        require_scope(caller, "dock:propose")
        require_depot(caller, DEPOT_OF[booking_id.split("-")[1]])
        return view(yard, propose(yard, booking_id, bay, caller.client_id))

    @server.tool(name="waiting", annotations=READ)
    async def waiting(depot: DepotId) -> list[ProposalView]:
        """The proposals at your depot that wait for a supervisor's decision."""
        caller = current_caller()
        require_scope(caller, "dock:approve")
        require_depot(caller, depot)
        mine = [
            p for p in yard.proposals.values() if p.status == "waiting" and yard.bookings[p.booking_id].depot == depot
        ]
        return [view(yard, p) for p in sorted(mine, key=lambda p: p.proposal_id)]

    @server.tool(name="decide", annotations=ACT)
    async def decide_tool(proposal_id: ProposalId, decision: Decision) -> ProposalView:
        """Approve or reject a proposal, as the supervisor of its depot. Approving moves the booking at once."""
        return view(yard, decide(yard, proposal_id, decision, current_caller()))

    return server


def signed_in(client_id: str, scopes: str, depot: str, name: str | None = None) -> None:
    """Set the signed-in caller for what follows, where the SDK's sign-in puts it. Given, for tests and the demo."""
    claims = {"depot": depot, **({"name": name} if name else {})}
    auth_context_var.set(
        AuthenticatedUser(AccessToken(token="t", client_id=client_id, scopes=scopes.split(), claims=claims))
    )


async def show() -> None:
    yard = sample_yard()
    server = make_dock_server(yard)
    signed_in("acme-coordinator", "dock:read dock:propose", "DEP-MID")
    async with Client(server) as agent:
        made = await agent.call_tool("propose_move", {"booking_id": "BK-MID-004", "bay": 6})
        print("The agent proposes:", made.structured_content)
    print("The booking is still at bay", yard.bookings["BK-MID-004"].bay)
    signed_in("acme-ops-screen-sup-17", "dock:read dock:approve", "DEP-MID", name="A. Supervisor")
    async with Client(server) as screen:
        done = await screen.call_tool("decide", {"proposal_id": "PR-0001", "decision": "approve"})
        print("The supervisor approves:", done.structured_content)
    print("The booking is now at bay", yard.bookings["BK-MID-004"].bay)


if __name__ == "__main__":
    asyncio.run(show())
