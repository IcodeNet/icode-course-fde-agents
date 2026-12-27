"""Step 4.2: an approval bound to one exact change, that expires, is used once, and fails if the world has moved.

Everything runs offline, in memory, with a clock the tests set. Run it with `python main.py`.
"""

import asyncio
import hashlib
import json
import time
from collections.abc import Callable
from typing import Annotated, Literal

from mcp import Client
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import TextContent
from pydantic import BaseModel, ConfigDict, Field

from access import Caller, Refused, require_depot, require_scope
from audit import AuditLog, guard
from dock import ACT, READ, Booking, Proposal, ProposalId, ProposalView, Yard, propose, sample_yard, view

Decision = Literal["approve", "reject"]
PROPOSAL_TTL_SECONDS = 60 * 60  # a proposal that waits longer than an hour no longer describes the yard


class ChangeView(BaseModel):
    """Exactly what a supervisor approves: shown on the screen, and fingerprinted."""

    model_config = ConfigDict(extra="forbid")
    proposal_id: str
    depot: str
    booking_id: str
    vehicle: str
    from_bay: int
    to_bay: int
    booking_version: int
    fingerprint: str = Field(description="SHA-256 of the change; send it back with the decision")


def change_of(yard: Yard, proposal: Proposal) -> dict[str, object]:
    """The facts a supervisor sees and approves, as a dictionary. Given."""
    booking = yard.bookings[proposal.booking_id]
    return {
        "proposal_id": proposal.proposal_id,
        "depot": booking.depot,
        "booking_id": proposal.booking_id,
        "vehicle": booking.vehicle,
        "from_bay": proposal.from_bay,
        "to_bay": proposal.to_bay,
        "booking_version": proposal.booking_version,
    }


def fingerprint(change: dict[str, object]) -> str:
    """The SHA-256 hex digest of the change as canonical JSON: json.dumps with sort_keys=True and separators (",", ":"),
    encoded as UTF-8. The same change always gives the same fingerprint, and any difference gives another."""
    return hashlib.sha256(json.dumps(change, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def still_true(yard: Yard, proposal: Proposal) -> str | None:
    """Why the proposal no longer describes the yard, or None when it still does:

    - the booking's version is not the proposal's booking_version:
      "<booking> has changed since <proposal> was proposed. Propose again."
    - the target bay has a booking now: "Bay <to_bay> at <depot> is no longer free. Propose again."
    """
    booking = yard.bookings[proposal.booking_id]
    if booking.version != proposal.booking_version:
        return f"{booking.booking_id} has changed since {proposal.proposal_id} was proposed. Propose again."
    if proposal.to_bay not in yard.free_bays(booking.depot):
        return f"Bay {proposal.to_bay} at {booking.depot} is no longer free. Propose again."
    return None


def check_decider(yard: Yard, proposal_id: str, caller: Caller, at: float) -> Proposal:
    """Step 4.1's checks: the approve scope, a named person, the proposal, its depot, not the same person (by
    subject), still waiting. Then the proposal's own rule (step 4.4): require_scope(caller, proposal.needs), and no
    decision after proposal.decide_by. Given."""
    require_scope(caller, "dock:approve")
    if not caller.name:
        raise Refused("A decision needs a named person. Sign in as yourself, not as a program.")
    proposal = yard.proposals.get(proposal_id)
    if proposal is None:
        raise ToolError(f"No proposal {proposal_id}. Check the proposal id on the supervisors' screen.")
    require_depot(caller, yard.bookings[proposal.booking_id].depot)
    if caller.subject == proposal.proposer:
        raise Refused(f"You proposed {proposal_id}; another person decides it.")
    if proposal.status != "waiting":
        raise ToolError(f"{proposal_id} is already {proposal.status}.")
    require_scope(caller, proposal.needs)
    if proposal.decide_by is not None and at > proposal.decide_by:
        raise ToolError(f"{proposal_id} passed its deadline; the deadline check passes it on.")
    return proposal


def carry_out(yard: Yard, proposal: Proposal) -> Booking:
    """Step 4.1's move. Given."""
    booking = yard.bookings[proposal.booking_id]
    booking.bay = proposal.to_bay
    booking.version += 1
    proposal.status = "done"
    return booking


def decide_exact(
    yard: Yard, proposal_id: str, decision: Decision, approved_fingerprint: str, caller: Caller, now: float
) -> Proposal:
    """A decision bound to one exact change, after check_decider, in this order:

    1. Expired: now - proposed_at is more than PROPOSAL_TTL_SECONDS. Status "expired";
       ToolError("<id> waited more than an hour and has expired. Propose again.").
    2. A rejection needs no fingerprint: status "rejected", and who decided and when are recorded (as in 4.1).
    3. The fingerprint is not fingerprint(change_of(yard, proposal)):
       ToolError("The change you approved is not the change on file. Call show_change and decide again.").
       The status stays "waiting".
    4. still_true gives a reason: status "expired"; ToolError(reason).
    5. Otherwise record who decided and when, and carry_out.
    Who decided and when: decided_by the caller's name, decider the caller's subject, decided_at now.
    """
    proposal = check_decider(yard, proposal_id, caller, now)
    if now - proposal.proposed_at > PROPOSAL_TTL_SECONDS:
        proposal.status = "expired"
        raise ToolError(f"{proposal_id} waited more than an hour and has expired. Propose again.")
    if decision == "reject":
        proposal.status = "rejected"
        proposal.decided_by, proposal.decider, proposal.decided_at = caller.name, caller.subject, now
        return proposal
    if approved_fingerprint != fingerprint(change_of(yard, proposal)):
        raise ToolError("The change you approved is not the change on file. Call show_change and decide again.")
    reason = still_true(yard, proposal)
    if reason is not None:
        proposal.status = "expired"
        raise ToolError(reason)
    proposal.decided_by, proposal.decider, proposal.decided_at = caller.name, caller.subject, now
    carry_out(yard, proposal)
    return proposal


def make_dock_server(yard: Yard, audit: AuditLog, now: Callable[[], float] = time.time) -> MCPServer:
    """The "acme-dock" server, version "1.8.0", with the read tools, propose_move and waiting of step 4.1 left out
    to keep this step short, and two tools for the supervisor, each through step 2.4's guard. Given:

    - show_change(proposal_id) -> ChangeView, READ: the exact change and its fingerprint.
    - decide(proposal_id, decision, fingerprint=None) -> ProposalView, ACT: decide_exact at now(); an approval
      without a fingerprint is refused before it, and a rejection needs none.
    """
    server = MCPServer("acme-dock", version="1.8.0", log_level="WARNING")
    run = guard(audit, now)

    @server.tool(name="show_change", annotations=READ)
    async def show_change(proposal_id: ProposalId) -> ChangeView:
        """Exactly what approving a proposal would change, and the fingerprint to send back with the decision."""

        async def work(caller: Caller) -> ChangeView:
            require_scope(caller, "dock:approve")
            proposal = yard.proposals.get(proposal_id)
            if proposal is None:
                raise ToolError(f"No proposal {proposal_id}. Check the proposal id on the supervisors' screen.")
            require_depot(caller, yard.bookings[proposal.booking_id].depot)
            change = change_of(yard, proposal)
            return ChangeView.model_validate({**change, "fingerprint": fingerprint(change)})

        result: ChangeView = await run("show_change", {"proposal_id": proposal_id}, work)
        return result

    @server.tool(name="decide", annotations=ACT)
    async def decide(
        proposal_id: ProposalId,
        decision: Decision,
        fingerprint: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$", description="From show_change.")] | None = None,
    ) -> ProposalView:
        """Approve or reject the exact change that show_change gave you. Approving moves the booking at once, and
        needs the fingerprint; rejecting needs none."""

        async def work(caller: Caller) -> ProposalView:
            if decision == "approve" and fingerprint is None:
                raise ToolError("An approval needs the fingerprint that show_change gives. Call show_change first.")
            return view(yard, decide_exact(yard, proposal_id, decision, fingerprint or "", caller, now()))

        result: ProposalView = await run("decide", {"proposal_id": proposal_id, "decision": decision}, work)
        return result

    return server


def signed_in(client_id: str, scopes: str, depot: str, subject: str, name: str | None = None) -> None:
    """Set the signed-in caller for what follows, where the SDK's sign-in puts it: the program (client_id), who
    signed in (subject, the token's "sub") and a person's name. Given, for tests and the demo."""
    claims = {"depot": depot, "sub": subject, **({"name": name} if name else {})}
    access = AccessToken(token="t", client_id=client_id, scopes=scopes.split(), subject=subject, claims=claims)
    auth_context_var.set(AuthenticatedUser(access))


async def show() -> None:
    yard = sample_yard()
    propose(yard, "BK-MID-004", 6, "acme-coordinator", at=time.time())
    propose(yard, "BK-MID-001", 6, "acme-coordinator", at=time.time())
    signed_in("acme-ops-screen", "dock:read dock:approve", "DEP-MID", "emp-2214", name="A. Supervisor")
    async with Client(make_dock_server(yard, AuditLog())) as screen:
        first = (await screen.call_tool("show_change", {"proposal_id": "PR-0001"})).structured_content or {}
        second = (await screen.call_tool("show_change", {"proposal_id": "PR-0002"})).structured_content or {}
        done = await screen.call_tool(
            "decide", {"proposal_id": "PR-0001", "decision": "approve", "fingerprint": first["fingerprint"]}
        )
        print("PR-0001:", (done.structured_content or {}).get("status"))
        late = await screen.call_tool(
            "decide", {"proposal_id": "PR-0002", "decision": "approve", "fingerprint": second["fingerprint"]}
        )
        print("PR-0002:", late.content[0].text if late.content and isinstance(late.content[0], TextContent) else "")


if __name__ == "__main__":
    asyncio.run(show())
