"""Step 4.3: the server asks the person at the client for the yes, through MCP's elicitation.

Everything runs offline, in memory: the person is played by a callback in the test. Run it with `python main.py`.
"""

import asyncio
import time
from collections.abc import Callable
from typing import Annotated, Any, Literal

import mcp.types as types
from mcp import Client
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from mcp.server.elicitation import AcceptedElicitation, CancelledElicitation, ElicitationResult
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.resolve import Elicit, Resolve
from pydantic import BaseModel, ConfigDict, Field

from access import Caller, Refused, current_caller, require_depot, require_scope
from audit import AuditLog, Outcome, audit_line, guard
from dock import ACT, Booking, Proposal, ProposalId, Yard, propose, sample_yard

Answer = Literal["approved", "rejected", "unanswered"]
NO_FORM = "This client cannot ask you directly. Decide on the supervisors' screen."
PROPOSAL_TTL_SECONDS = 60 * 60  # step 4.2's limit


class Confirm(BaseModel):
    """The form the person fills in: one yes or no. Elicitation allows only plain values such as this."""

    approve: bool = Field(description="Yes to move the lorry now, no to reject the proposal")


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposal_id: str
    answer: Answer
    status: str


def change_of(yard: Yard, proposal: Proposal) -> dict[str, Any]:
    """The facts of a proposal that the person decides on, with the booking's version, as in step 4.2. Given."""
    booking = yard.bookings[proposal.booking_id]
    return {
        "depot": booking.depot,
        "booking_id": proposal.booking_id,
        "vehicle": booking.vehicle,
        "from_bay": proposal.from_bay,
        "to_bay": proposal.to_bay,
        "booking_version": proposal.booking_version,
    }


def check_decider(yard: Yard, proposal_id: str, caller: Caller, at: float) -> Proposal:
    """Step 4.1's checks of who may decide, with the four-eyes rule by subject, and that it is still waiting. Then
    the proposal's own rule (step 4.4): require_scope(caller, proposal.needs), and no decision after
    proposal.decide_by. Given."""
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


def no_longer_true(yard: Yard, proposal: Proposal, now: float) -> str | None:
    """Step 4.2's checks at the moment of the move: too old, the booking changed, or the bay taken. Given."""
    if now - proposal.proposed_at > PROPOSAL_TTL_SECONDS:
        return f"{proposal.proposal_id} waited more than an hour and has expired. Propose again."
    booking = yard.bookings[proposal.booking_id]
    if booking.version != proposal.booking_version:
        return f"{booking.booking_id} has changed since {proposal.proposal_id} was proposed. Propose again."
    if proposal.to_bay not in yard.free_bays(booking.depot):
        return f"Bay {proposal.to_bay} at {booking.depot} is no longer free. Propose again."
    return None


def carry_out(yard: Yard, proposal: Proposal) -> Booking:
    """Step 4.1's move. Given."""
    booking = yard.bookings[proposal.booking_id]
    booking.bay = proposal.to_bay
    booking.version += 1
    proposal.status = "done"
    return booking


def confirmation_message(change: dict[str, Any]) -> str:
    """The question the person reads, built only from the change's typed facts, exactly:

    "Move <vehicle> (<booking_id>) at <depot> from bay <from_bay> to bay <to_bay>? Yes moves it now; no rejects it."
    """
    return (
        f"Move {change['vehicle']} ({change['booking_id']}) at {change['depot']} from bay {change['from_bay']} "
        f"to bay {change['to_bay']}? Yes moves it now; no rejects it."
    )


def outcome_of(answer: ElicitationResult[Confirm]) -> Answer:
    """What the person's answer means: accept with approve true is "approved"; accept with approve false, or
    decline, is "rejected"; cancel (the person closed the form without answering) is "unanswered"."""
    if isinstance(answer, AcceptedElicitation):
        return "approved" if answer.data.approve else "rejected"
    if isinstance(answer, CancelledElicitation):
        return "unanswered"
    return "rejected"


def make_dock_server(yard: Yard, audit: AuditLog, now: Callable[[], float] = time.time) -> MCPServer:
    """The "acme-dock" server, version "1.9.0", with one tool, confirm_move(proposal_id) -> Confirmation, ACT.

    Its `answer` parameter is filled by a resolver, `ask`, that runs before the tool's body, takes the proposal id and
    the Context, and:
    - raises ToolError(NO_FORM) when the client declares no elicitation (ctx.client_capabilities is None, or its
      elicitation is None), without asking;
    - runs check_decider for the current caller;
    - returns Elicit(confirmation_message(change_of(...)), Confirm), so the person is asked.
    A refusal in `ask` writes one audit line ("refused" for a Refused, "failed" for another ToolError) and is raised.

    The body runs after the answer, through guard(audit, now), and checks again, because time has passed: it runs
    check_decider (still waiting, so a second call that was answered too is refused). Then, by outcome_of(answer):
    - "approved": no_longer_true at now() gives a reason: status "expired", ToolError(reason). Otherwise record who
      decided and when (decided_by the caller's name, decider the subject, decided_at now()) and carry_out.
    - "rejected": record who decided and when; status "rejected".
    - "unanswered": nothing changes; the proposal keeps waiting.
    It returns the proposal id, the answer and the status after it.
    """
    server = MCPServer("acme-dock", version="1.9.0", log_level="WARNING")
    run = guard(audit, now)

    def ask(proposal_id: ProposalId, ctx: Context) -> Elicit[Confirm]:
        caller: Caller | None = None
        try:
            caller = current_caller()
            capabilities = ctx.client_capabilities
            if capabilities is None or capabilities.elicitation is None:
                raise ToolError(NO_FORM)
            proposal = check_decider(yard, proposal_id, caller, now())
        except ToolError as error:
            outcome: Outcome = "refused" if isinstance(error, Refused) else "failed"
            audit.write(audit_line(caller, "confirm_move", {"proposal_id": proposal_id}, outcome, now()))
            raise
        return Elicit(confirmation_message(change_of(yard, proposal)), Confirm)

    @server.tool(name="confirm_move", annotations=ACT)
    async def confirm_move(
        proposal_id: ProposalId, answer: Annotated[ElicitationResult[Confirm], Resolve(ask)]
    ) -> Confirmation:
        """Ask the supervisor using this client to approve or reject a proposal, here and now."""

        async def work(caller: Caller) -> Confirmation:
            proposal = check_decider(yard, proposal_id, caller, now())
            outcome = outcome_of(answer)
            if outcome == "approved":
                reason = no_longer_true(yard, proposal, now())
                if reason is not None:
                    proposal.status = "expired"
                    raise ToolError(reason)
            if outcome != "unanswered":
                proposal.decided_by, proposal.decider, proposal.decided_at = caller.name, caller.subject, now()
                if outcome == "approved":
                    carry_out(yard, proposal)
                else:
                    proposal.status = "rejected"
            return Confirmation(proposal_id=proposal_id, answer=outcome, status=proposal.status)

        result: Confirmation = await run("confirm_move", {"proposal_id": proposal_id}, work)
        return result

    return server


def signed_in(client_id: str, scopes: str, depot: str, subject: str, name: str | None = None) -> None:
    """Set the signed-in caller for what follows, where the SDK's sign-in puts it: the program (client_id), who
    signed in (subject, the token's "sub") and a person's name. Given, for tests and the demo."""
    claims = {"depot": depot, "sub": subject, **({"name": name} if name else {})}
    access = AccessToken(token="t", client_id=client_id, scopes=scopes.split(), subject=subject, claims=claims)
    auth_context_var.set(AuthenticatedUser(access))


async def show() -> None:
    yard, audit = sample_yard(), AuditLog()
    propose(yard, "BK-MID-004", 6, "acme-coordinator", at=time.time())

    async def supervisor(context: Any, params: types.ElicitRequestParams) -> types.ElicitResult:
        print("The supervisor reads:", params.message)
        return types.ElicitResult(action="accept", content={"approve": True})

    # acme-ops-chat is the supervisors' chat client, one program for every supervisor; emp-2214 is A. Supervisor.
    signed_in("acme-ops-chat", "dock:read dock:approve", "DEP-MID", "emp-2214", name="A. Supervisor")
    async with Client(make_dock_server(yard, audit), elicitation_callback=supervisor) as client:
        result = await client.call_tool("confirm_move", {"proposal_id": "PR-0001"})
        print("The server records:", result.structured_content)
    print("  audit:", audit.lines[-1])


if __name__ == "__main__":
    asyncio.run(show())
