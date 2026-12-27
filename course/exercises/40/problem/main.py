"""Step 4.1: proposals, not actions. The agent proposes; a named supervisor decides; the server carries it out.

Everything runs offline, in memory: the tests set the signed-in caller where the SDK's sign-in puts it. Run it with
`python main.py`.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any, Literal

from mcp import Client
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from access import DEPOT_OF, Caller, Refused, require_depot, require_scope
from audit import AuditLog, guard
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


def add_module_2_tools(server: MCPServer, yard: Yard, run: Callable[..., Awaitable[Any]]) -> None:
    """free_bays and whoami, with step 2.3's checks, so the listing keeps what agents use, each through `run`
    (step 2.4's guard), so they are audited as every other tool is. Given."""

    @server.tool(name="free_bays", annotations=READ)
    async def free_bays(depot: DepotId) -> list[int]:
        """The bays at your depot that have no booking today."""

        async def work(caller: Caller) -> list[int]:
            require_scope(caller, "dock:read")
            require_depot(caller, depot)
            return yard.free_bays(depot)

        result: list[int] = await run("free_bays", {"depot": depot}, work)
        return result

    @server.tool(name="whoami", annotations=READ)
    async def whoami() -> Caller:
        """Who this server thinks you are: your client id, your scopes, your depot, your subject and your name."""

        async def work(caller: Caller) -> Caller:
            return caller

        result: Caller = await run("whoami", {}, work)
        return result


def carry_out(yard: Yard, proposal: Proposal) -> Booking:
    """Make the change a proposal describes: the booking moves to proposal.to_bay and its version goes up by one.
    The proposal's status becomes "done". Returns the booking."""
    raise NotImplementedError("Not implemented: carry_out")


def decide(yard: Yard, proposal_id: str, decision: Decision, caller: Caller, at: float = 0.0) -> Proposal:
    """A supervisor's decision on one proposal, made at time `at`, checked in this order:

    1. require_scope(caller, "dock:approve").
    2. A named person: a caller with no name raises
       Refused("A decision needs a named person. Sign in as yourself, not as a program.").
    3. An unknown proposal raises ToolError("No proposal <id>. Call waiting to see the proposals at your depot.").
    4. require_depot(caller, the depot of the proposal's booking).
    5. The caller's subject is the proposal's proposer, whatever program either of them used:
       Refused("You proposed <id>; another person decides it.").
    6. A proposal that is not "waiting": ToolError("<id> is already <status>.").
    7. require_scope(caller, proposal.needs): after an escalation (step 4.4) only the regional transport manager.
    8. A proposal past its decide_by: ToolError("<id> passed its deadline; the deadline check passes it on.").
    Then "reject" sets the status to "rejected"; "approve" calls carry_out. Either way decided_by is the caller's
    name, decider the caller's subject and decided_at `at`.
    """
    raise NotImplementedError("Not implemented: decide")


def make_dock_server(yard: Yard, audit: AuditLog, now: Callable[[], float] = time.time) -> MCPServer:
    """The "acme-dock" server, version "1.7.0": free_bays and whoami (add_module_2_tools, given `run`), and three
    tools, one per tier, all five run through run = guard(audit, now), so every call writes one audit line:

    - propose_move(booking_id, bay) -> ProposalView, DRAFT: require_scope "dock:propose", require_depot of the
      booking (DEPOT_OF the middle of its id), then propose() with the caller's client_id as proposed_by, the
      caller's subject as proposer, at now().
    - waiting(depot) -> list[ProposalView], READ: require_scope "dock:approve", require_depot; the proposals at that
      depot whose status is "waiting", in id order.
    - decide(proposal_id, decision) -> ProposalView, ACT: decide() for the current caller, at now().
    """
    raise NotImplementedError("Not implemented: make_dock_server")


def signed_in(client_id: str, scopes: str, depot: str, subject: str, name: str | None = None) -> None:
    """Set the signed-in caller for what follows, where the SDK's sign-in puts it: the program (client_id), who
    signed in (subject, the token's "sub") and a person's name. Given, for tests and the demo."""
    claims = {"depot": depot, "sub": subject, **({"name": name} if name else {})}
    access = AccessToken(token="t", client_id=client_id, scopes=scopes.split(), subject=subject, claims=claims)
    auth_context_var.set(AuthenticatedUser(access))


async def show() -> None:
    yard, audit = sample_yard(), AuditLog()
    server = make_dock_server(yard, audit)
    signed_in("acme-coordinator", "dock:read dock:propose", "DEP-MID", "acme-coordinator")
    async with Client(server) as agent:
        made = await agent.call_tool("propose_move", {"booking_id": "BK-MID-004", "bay": 6})
        print("The agent proposes:", made.structured_content)
    print("The booking is still at bay", yard.bookings["BK-MID-004"].bay)
    signed_in("acme-ops-screen", "dock:read dock:approve", "DEP-MID", "emp-2214", name="A. Supervisor")
    async with Client(server) as screen:
        done = await screen.call_tool("decide", {"proposal_id": "PR-0001", "decision": "approve"})
        print("The supervisor approves:", done.structured_content)
    print("The booking is now at bay", yard.bookings["BK-MID-004"].bay)
    for line in audit.lines:
        print("  audit:", line)


if __name__ == "__main__":
    asyncio.run(show())
