"""Step 4.3: the server asks the person at the client, in the middle of a call, through MCP's elicitation.

Everything runs offline, in memory: the person is played by a callback in the test. Run it with `python main.py`.
"""

import asyncio
from typing import Any, Literal

import mcp.types as types
from mcp import Client
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from access import Caller, Refused, current_caller, require_depot, require_scope
from dock import ACT, Booking, Proposal, ProposalId, Yard, propose, sample_yard

Answer = Literal["approved", "rejected", "unanswered", "unavailable"]
NO_FORM = "This client cannot ask you directly. Decide on the supervisors' screen."


class Confirm(BaseModel):
    """The form the person fills in: one yes or no. Elicitation allows only plain values such as this."""

    approve: bool = Field(description="Yes to move the lorry now, no to reject the proposal")


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposal_id: str
    answer: Answer
    status: str


def change_of(yard: Yard, proposal: Proposal) -> dict[str, Any]:
    """The facts of a proposal that the person decides on. Given."""
    booking = yard.bookings[proposal.booking_id]
    return {
        "depot": booking.depot,
        "booking_id": proposal.booking_id,
        "vehicle": booking.vehicle,
        "from_bay": proposal.from_bay,
        "to_bay": proposal.to_bay,
    }


def check_decider(yard: Yard, proposal_id: str, caller: Caller) -> Proposal:
    """Step 4.1's checks of who may decide. Given."""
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
    return proposal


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


async def ask_person(ctx: Context, change: dict[str, Any]) -> Answer:
    """Ask the person at the client, and say what they answered:

    - the client declares no elicitation (ctx.client_capabilities is None, or its elicitation is None): "unavailable",
      without asking;
    - otherwise ctx.elicit(confirmation_message(change), Confirm), and then
      accept with approve true: "approved"; accept with approve false: "rejected"; decline: "rejected";
      cancel (the person closed the form): "unanswered".
    """
    capabilities = ctx.client_capabilities
    if capabilities is None or capabilities.elicitation is None:
        return "unavailable"
    result = await ctx.elicit(confirmation_message(change), Confirm)
    if result.action == "accept":
        return "approved" if result.data.approve else "rejected"
    if result.action == "decline":
        return "rejected"
    return "unanswered"


def make_dock_server(yard: Yard) -> MCPServer:
    """The "acme-dock" server, version "1.9.0", with one tool:

    - confirm_move(proposal_id) -> Confirmation, ACT. check_decider for the current caller, then ask_person:
      "unavailable" raises ToolError(NO_FORM); "approved" carries the move out (the status becomes "done") and sets
      decided_by; "rejected" sets the status to "rejected" and decided_by; "unanswered" leaves it "waiting".
      The Confirmation gives the proposal id, the answer and the status after it.
    """
    server = MCPServer("acme-dock", version="1.9.0", log_level="WARNING")

    @server.tool(name="confirm_move", annotations=ACT)
    async def confirm_move(proposal_id: ProposalId, ctx: Context) -> Confirmation:
        """Ask the supervisor using this client to approve or reject a proposal, here and now."""
        caller = current_caller()
        proposal = check_decider(yard, proposal_id, caller)
        answer = await ask_person(ctx, change_of(yard, proposal))
        if answer == "unavailable":
            raise ToolError(NO_FORM)
        if answer == "approved":
            proposal.decided_by = caller.name
            carry_out(yard, proposal)
        elif answer == "rejected":
            proposal.decided_by = caller.name
            proposal.status = "rejected"
        return Confirmation(proposal_id=proposal_id, answer=answer, status=proposal.status)

    return server


def signed_in(client_id: str, scopes: str, depot: str, name: str | None = None) -> None:
    """Set the signed-in caller for what follows, where the SDK's sign-in puts it. Given."""
    claims = {"depot": depot, **({"name": name} if name else {})}
    access = AccessToken(token="t", client_id=client_id, scopes=scopes.split(), claims=claims)
    auth_context_var.set(AuthenticatedUser(access))


async def show() -> None:
    yard = sample_yard()
    propose(yard, "BK-MID-004", 6, "acme-coordinator")

    async def supervisor(context: Any, params: types.ElicitRequestParams) -> types.ElicitResult:
        print("The supervisor reads:", params.message)
        return types.ElicitResult(action="accept", content={"approve": True})

    signed_in("acme-ops-chat-sup-17", "dock:read dock:approve", "DEP-MID", name="A. Supervisor")
    async with Client(make_dock_server(yard), mode="legacy", elicitation_callback=supervisor) as client:
        result = await client.call_tool("confirm_move", {"proposal_id": "PR-0001"})
        print("The server records:", result.structured_content)


if __name__ == "__main__":
    asyncio.run(show())
