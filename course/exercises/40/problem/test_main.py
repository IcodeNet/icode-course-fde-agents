"""Tests for step 4.1. The server runs in memory; each test sets the signed-in caller as the SDK's sign-in would."""

import asyncio
from typing import Any

import pytest
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError

from access import Caller, Refused
from dock import propose, sample_yard
from main import carry_out, decide, make_dock_server, signed_in

AGENT = ("acme-coordinator", "dock:read dock:propose", "DEP-MID", None)
SUPERVISOR = ("acme-ops-screen-sup-17", "dock:read dock:approve", "DEP-MID", "A. Supervisor")
SUP = Caller(
    client_id="acme-ops-screen-sup-17", scopes=["dock:read", "dock:approve"], depot="DEP-MID", name="A. Supervisor"
)


def text(result) -> str:
    return "\n".join(block.text for block in result.content)


def call(yard, who: tuple[str, str, str, str | None], name: str, arguments: dict[str, Any]):
    async def run():
        signed_in(*who)
        async with Client(make_dock_server(yard)) as client:
            return await client.call_tool(name, arguments)

    return asyncio.run(run())


def proposed(yard, booking_id: str = "BK-MID-004", bay: int = 6, by: str = "acme-coordinator"):
    return propose(yard, booking_id, bay, by)


# carry_out


def test_carrying_out_moves_the_booking_and_raises_its_version():
    yard = sample_yard()
    proposal = proposed(yard)
    booking = carry_out(yard, proposal)
    assert (booking.booking_id, booking.bay, booking.version, proposal.status) == ("BK-MID-004", 6, 2, "done")


# decide: every check, in order.


def test_an_approval_by_a_named_supervisor_moves_the_booking():
    yard = sample_yard()
    proposed(yard)
    proposal = decide(yard, "PR-0001", "approve", SUP)
    assert (proposal.status, proposal.decided_by) == ("done", "A. Supervisor")
    assert yard.bookings["BK-MID-004"].bay == 6


def test_a_rejection_moves_nothing_and_names_who_rejected():
    yard = sample_yard()
    proposed(yard)
    proposal = decide(yard, "PR-0001", "reject", SUP)
    assert (proposal.status, proposal.decided_by) == ("rejected", "A. Supervisor")
    assert yard.bookings["BK-MID-004"].bay == 7 and yard.bookings["BK-MID-004"].version == 1


def test_deciding_needs_the_approve_scope():
    yard = sample_yard()
    proposed(yard)
    agent = Caller(client_id="acme-other-agent", scopes=["dock:read", "dock:propose"], depot="DEP-MID", name="Bot")
    with pytest.raises(Refused, match="needs the scope dock:approve"):
        decide(yard, "PR-0001", "approve", agent)
    assert yard.bookings["BK-MID-004"].bay == 7


def test_a_program_with_the_scope_but_no_name_cannot_decide():
    yard = sample_yard()
    proposed(yard)
    program = SUP.model_copy(update={"name": None})
    with pytest.raises(Refused, match=r"^A decision needs a named person\. Sign in as yourself, not as a program\.$"):
        decide(yard, "PR-0001", "approve", program)
    assert yard.proposals["PR-0001"].status == "waiting"


def test_an_unknown_proposal_says_where_to_look():
    with pytest.raises(ToolError, match=r"^No proposal PR-0042\. Call waiting to see the proposals at your depot\.$"):
        decide(sample_yard(), "PR-0042", "approve", SUP)


def test_a_supervisor_of_another_depot_cannot_decide():
    yard = sample_yard()
    proposed(yard)
    north_west = SUP.model_copy(update={"depot": "DEP-NW"})
    with pytest.raises(Refused, match=r"^Your sign-in is for DEP-NW only, not DEP-MID\.$"):
        decide(yard, "PR-0001", "approve", north_west)
    assert yard.bookings["BK-MID-004"].bay == 7


def test_whoever_proposed_cannot_decide():
    yard = sample_yard()
    proposed(yard, by="acme-ops-screen-sup-17")
    with pytest.raises(Refused, match=r"^You proposed PR-0001; another person decides it\.$"):
        decide(yard, "PR-0001", "approve", SUP)
    assert yard.bookings["BK-MID-004"].bay == 7


@pytest.mark.parametrize("first", ["approve", "reject"])
def test_a_proposal_is_decided_once(first):
    yard = sample_yard()
    proposed(yard)
    decide(yard, "PR-0001", first, SUP)
    status = "done" if first == "approve" else "rejected"
    with pytest.raises(ToolError, match=rf"^PR-0001 is already {status}\.$"):
        decide(yard, "PR-0001", "approve", SUP)
    assert yard.bookings["BK-MID-004"].version == (2 if first == "approve" else 1)


def test_the_checks_come_in_order():
    yard = sample_yard()
    proposed(yard)
    no_scope_no_name = Caller(client_id="x", scopes=["dock:read"], depot="DEP-NW", name=None)
    with pytest.raises(Refused, match="needs the scope"):
        decide(yard, "PR-0001", "approve", no_scope_no_name)
    with pytest.raises(Refused, match="named person"):
        decide(yard, "PR-0042", "approve", no_scope_no_name.model_copy(update={"scopes": ["dock:approve"]}))


# Through the server.


def test_the_agent_proposes_and_nothing_moves():
    yard = sample_yard()
    result = call(yard, AGENT, "propose_move", {"booking_id": "BK-MID-004", "bay": 6})
    assert result.structured_content["status"] == "waiting" and result.structured_content["vehicle"] == "ACME-104"
    assert yard.bookings["BK-MID-004"].bay == 7


def test_the_agent_cannot_decide_its_own_proposal_or_any_other():
    yard = sample_yard()
    proposed(yard)
    result = call(yard, AGENT, "decide", {"proposal_id": "PR-0001", "decision": "approve"})
    assert result.is_error and "needs the scope dock:approve" in text(result)
    assert yard.bookings["BK-MID-004"].bay == 7


def test_the_supervisor_sees_what_waits_at_their_depot_only():
    yard = sample_yard()
    proposed(yard)
    proposed(yard, "BK-NW-004", 6, "acme-coordinator-nw")
    proposed(yard, "BK-MID-001", 8)
    decide(yard, "PR-0003", "reject", SUP)
    result = call(yard, SUPERVISOR, "waiting", {"depot": "DEP-MID"})
    assert [p["proposal_id"] for p in result.structured_content["result"]] == ["PR-0001"]


def test_waiting_needs_the_approve_scope_and_the_depot():
    yard = sample_yard()
    assert call(yard, AGENT, "waiting", {"depot": "DEP-MID"}).is_error
    assert call(yard, SUPERVISOR, "waiting", {"depot": "DEP-NW"}).is_error


def test_the_supervisor_approves_through_the_server_and_the_booking_moves():
    yard = sample_yard()
    proposed(yard)
    result = call(yard, SUPERVISOR, "decide", {"proposal_id": "PR-0001", "decision": "approve"})
    assert result.structured_content["status"] == "done" and result.structured_content["decided_by"] == "A. Supervisor"
    assert yard.bookings["BK-MID-004"].bay == 6


def test_a_decision_that_is_neither_approve_nor_reject_is_refused_by_the_schema():
    yard = sample_yard()
    proposed(yard)
    assert call(yard, SUPERVISOR, "decide", {"proposal_id": "PR-0001", "decision": "approve all"}).is_error
    assert yard.proposals["PR-0001"].status == "waiting"


def test_each_tool_says_its_tier():
    async def run():
        signed_in(*SUPERVISOR)
        async with Client(make_dock_server(sample_yard())) as client:
            return client.server_info.version, {t.name: t.annotations for t in (await client.list_tools()).tools}

    version, hints = asyncio.run(run())
    assert version == "1.7.0" and sorted(hints) == ["decide", "free_bays", "propose_move", "waiting", "whoami"]
    assert hints["waiting"].read_only_hint is True
    assert hints["propose_move"].read_only_hint is False and hints["propose_move"].destructive_hint is False
    assert hints["decide"].destructive_hint is True
