"""Tests for step 4.1. The server runs in memory; each test sets the signed-in caller as the SDK's sign-in would."""

import asyncio
from typing import Any

import pytest
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError

from access import Caller, Refused
from audit import AuditLog
from dock import propose, sample_yard
from main import carry_out, decide, make_dock_server, signed_in

T0 = 1_800_000_000.0  # 2027-01-15T08:00:00+00:00
# (client id, scopes, depot, subject, name). The supervisors' screen is one program for every supervisor.
AGENT = ("acme-coordinator", "dock:read dock:propose", "DEP-MID", "acme-coordinator", None)
SUPERVISOR = ("acme-ops-screen", "dock:read dock:approve", "DEP-MID", "emp-2214", "A. Supervisor")
SUP = Caller(
    client_id="acme-ops-screen", scopes=["dock:approve"], depot="DEP-MID", subject="emp-2214", name="A. Supervisor"
)


def text(result) -> str:
    return "\n".join(block.text for block in result.content)


def call(yard, who: tuple[str, str, str, str, str | None], name: str, arguments: dict[str, Any], audit=None):
    async def run():
        signed_in(*who)
        async with Client(make_dock_server(yard, audit or AuditLog(), now=lambda: T0)) as client:
            return await client.call_tool(name, arguments)

    return asyncio.run(run())


def proposed(yard, booking_id: str = "BK-MID-004", bay: int = 6, by: str = "acme-coordinator", proposer: str = ""):
    return propose(yard, booking_id, bay, by, proposer or by)


# carry_out


def test_carrying_out_moves_the_booking_and_raises_its_version():
    yard = sample_yard()
    proposal = proposed(yard)
    booking = carry_out(yard, proposal)
    assert (booking.booking_id, booking.bay, booking.version, proposal.status) == ("BK-MID-004", 6, 2, "done")


# decide: every check, in order.


def test_an_approval_by_a_named_supervisor_moves_the_booking_and_records_who_and_when():
    yard = sample_yard()
    proposed(yard)
    proposal = decide(yard, "PR-0001", "approve", SUP, T0)
    assert (proposal.status, proposal.decided_by, proposal.decider, proposal.decided_at) == (
        "done",
        "A. Supervisor",
        "emp-2214",
        T0,
    )
    assert yard.bookings["BK-MID-004"].bay == 6


def test_a_rejection_moves_nothing_and_records_who_rejected():
    yard = sample_yard()
    proposed(yard)
    proposal = decide(yard, "PR-0001", "reject", SUP, T0)
    assert (proposal.status, proposal.decided_by, proposal.decider) == ("rejected", "A. Supervisor", "emp-2214")
    assert yard.bookings["BK-MID-004"].bay == 7 and yard.bookings["BK-MID-004"].version == 1


def test_deciding_needs_the_approve_scope():
    yard = sample_yard()
    proposed(yard)
    agent = Caller(client_id="acme-other", scopes=["dock:propose"], depot="DEP-MID", subject="emp-9001", name="Bot")
    with pytest.raises(Refused, match="needs the scope dock:approve"):
        decide(yard, "PR-0001", "approve", agent)
    assert yard.bookings["BK-MID-004"].bay == 7


def test_a_program_with_the_scope_but_no_name_cannot_decide():
    yard = sample_yard()
    proposed(yard)
    program = SUP.model_copy(update={"name": None, "subject": "acme-ops-screen"})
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


def test_the_same_person_through_another_program_cannot_decide_their_own_proposal():
    # A. Supervisor asked the coordinator to propose for her; she then opens the supervisors' screen.
    yard = sample_yard()
    proposed(yard, by="acme-coordinator", proposer="emp-2214")
    with pytest.raises(Refused, match=r"^You proposed PR-0001; another person decides it\.$"):
        decide(yard, "PR-0001", "approve", SUP)
    assert yard.bookings["BK-MID-004"].bay == 7


def test_another_person_on_the_same_program_may_decide():
    # Two supervisors share one program, the supervisors' screen; one proposes, the other approves.
    yard = sample_yard()
    proposed(yard, by="acme-ops-screen", proposer="emp-1180")
    assert decide(yard, "PR-0001", "approve", SUP, T0).status == "done"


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
    no_scope_no_name = Caller(client_id="x", scopes=["dock:read"], depot="DEP-NW", subject="emp-0001", name=None)
    with pytest.raises(Refused, match="needs the scope"):
        decide(yard, "PR-0001", "approve", no_scope_no_name)
    with pytest.raises(Refused, match="named person"):
        decide(yard, "PR-0042", "approve", no_scope_no_name.model_copy(update={"scopes": ["dock:approve"]}))


# Through the server: the draft tier.


def test_the_agent_proposes_and_nothing_moves():
    yard = sample_yard()
    result = call(yard, AGENT, "propose_move", {"booking_id": "BK-MID-004", "bay": 6})
    assert result.structured_content["status"] == "waiting" and result.structured_content["vehicle"] == "ACME-104"
    assert yard.bookings["BK-MID-004"].bay == 7


def test_a_proposal_records_the_program_and_the_person_from_the_token():
    yard = sample_yard()
    call(
        yard,
        ("acme-ops-screen", "dock:propose", "DEP-MID", "emp-2214", "A. Supervisor"),
        "propose_move",
        {"booking_id": "BK-MID-004", "bay": 6},
    )
    proposal = yard.proposals["PR-0001"]
    assert (proposal.proposed_by, proposal.proposer, proposal.proposed_at) == ("acme-ops-screen", "emp-2214", T0)


def test_proposing_needs_the_propose_scope():
    yard = sample_yard()
    result = call(
        yard,
        ("acme-ops-screen", "dock:read", "DEP-MID", "emp-2214", "A. Supervisor"),
        "propose_move",
        {"booking_id": "BK-MID-004", "bay": 6},
    )
    assert result.is_error and "needs the scope dock:propose" in text(result) and yard.proposals == {}


def test_proposing_for_another_depots_booking_is_refused():
    yard = sample_yard()
    result = call(yard, AGENT, "propose_move", {"booking_id": "BK-NW-004", "bay": 6})
    assert result.is_error and text(result).endswith("Your sign-in is for DEP-MID only, not DEP-NW.")
    assert yard.proposals == {}


# Through the server: deciding.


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
    assert yard.bookings["BK-MID-004"].bay == 6 and yard.proposals["PR-0001"].decided_at == T0


def test_a_decision_that_is_neither_approve_nor_reject_is_refused_by_the_schema():
    yard = sample_yard()
    proposed(yard)
    assert call(yard, SUPERVISOR, "decide", {"proposal_id": "PR-0001", "decision": "approve all"}).is_error
    assert yard.proposals["PR-0001"].status == "waiting"


# The audit trail: every call that reaches a tool writes one line.


def test_every_outcome_of_decide_is_written_with_the_person():
    yard, audit = sample_yard(), AuditLog()
    proposed(yard)
    call(yard, AGENT, "decide", {"proposal_id": "PR-0001", "decision": "approve"}, audit)
    call(yard, SUPERVISOR, "decide", {"proposal_id": "PR-0042", "decision": "approve"}, audit)
    call(yard, SUPERVISOR, "decide", {"proposal_id": "PR-0001", "decision": "approve"}, audit)
    assert [(line["client_id"], line["subject"], line["outcome"]) for line in audit.lines] == [
        ("acme-coordinator", "acme-coordinator", "refused"),
        ("acme-ops-screen", "emp-2214", "failed"),
        ("acme-ops-screen", "emp-2214", "done"),
    ]
    assert audit.lines[-1]["arguments"] == {"proposal_id": "PR-0001", "decision": "approve"}
    assert audit.lines[-1]["at"] == "2027-01-15T08:00:00+00:00"


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("propose_move", {"booking_id": "BK-MID-004", "bay": 6}),
        ("waiting", {"depot": "DEP-MID"}),
        ("free_bays", {"depot": "DEP-MID"}),
        ("whoami", {}),
    ],
)
def test_proposing_and_listing_are_audited_too(tool, arguments):
    audit = AuditLog()
    call(sample_yard(), AGENT, tool, arguments, audit)
    assert [line["tool"] for line in audit.lines] == [tool]


def test_each_tool_says_its_tier():
    async def run():
        signed_in(*SUPERVISOR)
        async with Client(make_dock_server(sample_yard(), AuditLog())) as client:
            return client.server_info.version, {t.name: t.annotations for t in (await client.list_tools()).tools}

    version, hints = asyncio.run(run())
    assert version == "1.7.0" and sorted(hints) == ["decide", "free_bays", "propose_move", "waiting", "whoami"]
    assert hints["waiting"].read_only_hint is True
    assert hints["propose_move"].read_only_hint is False and hints["propose_move"].destructive_hint is False
    assert hints["decide"].destructive_hint is True


# The proposal's own rule: who may decide and until when (step 4.4 sets it).

REGIONAL = SUP.model_copy(
    update={"subject": "emp-0907", "name": "R. Manager", "scopes": ["dock:approve", "dock:approve-regional"]}
)


def test_after_an_escalation_a_depot_supervisor_may_not_decide_on_the_screen():
    yard = sample_yard()
    proposal = proposed(yard)
    proposal.needs = "dock:approve-regional"
    with pytest.raises(Refused, match="needs the scope dock:approve-regional"):
        decide(yard, "PR-0001", "approve", SUP, T0)
    assert proposal.status == "waiting" and yard.bookings["BK-MID-004"].bay == 7


def test_after_an_escalation_the_regional_manager_decides_on_the_screen():
    yard = sample_yard()
    proposal = proposed(yard)
    proposal.needs = "dock:approve-regional"
    assert decide(yard, "PR-0001", "approve", REGIONAL, T0).decider == "emp-0907"


def test_a_decision_after_the_proposals_deadline_does_not_count():
    yard = sample_yard()
    proposal = proposed(yard)
    proposal.decide_by = T0
    with pytest.raises(ToolError, match=r"^PR-0001 passed its deadline; the deadline check passes it on\.$"):
        decide(yard, "PR-0001", "approve", SUP, T0 + 1)
    assert decide(yard, "PR-0001", "reject", SUP, T0).status == "rejected"  # exactly at the deadline is in time
