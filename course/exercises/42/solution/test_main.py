"""Tests for step 4.2. The server runs in memory, and time is a number each test chooses."""

import asyncio
import hashlib
import json
from typing import Any

import pytest
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError

from access import Caller, Refused
from audit import AuditLog
from dock import propose, sample_yard
from main import PROPOSAL_TTL_SECONDS, change_of, decide_exact, fingerprint, make_dock_server, signed_in, still_true

T0 = 1_800_000_000.0
# The supervisors' screen is one program (client id acme-ops-screen); emp-2214 is A. Supervisor's subject, her id.
SUP = Caller(
    client_id="acme-ops-screen",
    scopes=["dock:read", "dock:approve"],
    depot="DEP-MID",
    subject="emp-2214",
    name="A. Supervisor",
)


def text(result) -> str:
    return "\n".join(block.text for block in result.content)


def proposed(yard, booking_id: str = "BK-MID-004", bay: int = 6, at: float = T0, proposer: str = "acme-coordinator"):
    return propose(yard, booking_id, bay, "acme-coordinator", proposer, at=at)


def fp(yard, proposal) -> str:
    return fingerprint(change_of(yard, proposal))


# fingerprint


def test_the_fingerprint_is_sha256_of_canonical_json():
    change = {"to_bay": 6, "booking_id": "BK-MID-004", "from_bay": 7}
    expected = hashlib.sha256(b'{"booking_id":"BK-MID-004","from_bay":7,"to_bay":6}').hexdigest()
    assert fingerprint(change) == expected


def test_the_order_of_keys_does_not_change_the_fingerprint():
    assert fingerprint({"a": 1, "b": 2}) == fingerprint({"b": 2, "a": 1})


@pytest.mark.parametrize("field", ["to_bay", "from_bay", "booking_version"])
def test_any_difference_changes_the_fingerprint(field):
    yard = sample_yard()
    change = change_of(yard, proposed(yard))
    assert fingerprint(change) != fingerprint({**change, field: int(change[field]) + 1})  # type: ignore[call-overload]


def test_the_fingerprint_is_64_hex_characters():
    yard = sample_yard()
    value = fp(yard, proposed(yard))
    assert len(value) == 64 and set(value) <= set("0123456789abcdef")


def test_text_that_is_not_canonical_json_gives_another_fingerprint():
    change = {"booking_id": "BK-MID-004"}
    loose = hashlib.sha256(json.dumps(change).encode()).hexdigest()
    assert fingerprint(change) != loose


# still_true


def test_a_proposal_on_an_unchanged_yard_is_still_true():
    yard = sample_yard()
    assert still_true(yard, proposed(yard)) is None


def test_a_booking_that_changed_since_is_no_longer_true():
    yard = sample_yard()
    proposal = proposed(yard)
    yard.bookings["BK-MID-004"].version += 1
    assert still_true(yard, proposal) == "BK-MID-004 has changed since PR-0001 was proposed. Propose again."


def test_a_bay_that_is_taken_since_is_no_longer_true():
    yard = sample_yard()
    proposal = proposed(yard)
    yard.bookings["BK-MID-001"].bay = 6
    assert still_true(yard, proposal) == "Bay 6 at DEP-MID is no longer free. Propose again."


def test_a_bay_taken_at_the_other_depot_does_not_matter():
    yard = sample_yard()
    proposal = proposed(yard)
    yard.bookings["BK-NW-001"].bay = 6
    assert still_true(yard, proposal) is None


# decide_exact


def test_an_approval_of_the_exact_change_moves_the_booking():
    yard = sample_yard()
    proposal = proposed(yard)
    done = decide_exact(yard, "PR-0001", "approve", fp(yard, proposal), SUP, T0 + 60)
    assert (done.status, done.decided_by, yard.bookings["BK-MID-004"].bay) == ("done", "A. Supervisor", 6)
    assert (done.decider, done.decided_at) == ("emp-2214", T0 + 60)


def test_an_approval_of_another_change_moves_nothing_and_keeps_the_proposal_waiting():
    yard = sample_yard()
    other = proposed(yard, "BK-MID-001", 8)
    proposed(yard)
    with pytest.raises(
        ToolError, match=r"^The change you approved is not the change on file\. Call show_change and decide again\.$"
    ):
        decide_exact(yard, "PR-0002", "approve", fp(yard, other), SUP, T0 + 60)
    assert yard.proposals["PR-0002"].status == "waiting" and yard.bookings["BK-MID-004"].bay == 7


def test_an_approval_after_the_booking_moved_is_refused_and_the_proposal_expires():
    yard = sample_yard()
    proposal = proposed(yard)
    approved = fp(yard, proposal)
    yard.bookings["BK-MID-004"].version += 1
    with pytest.raises(ToolError, match="has changed since PR-0001"):
        decide_exact(yard, "PR-0001", "approve", approved, SUP, T0 + 60)
    assert proposal.status == "expired" and yard.bookings["BK-MID-004"].bay == 7


def test_an_approval_after_the_bay_was_taken_is_refused():
    yard = sample_yard()
    proposal = proposed(yard)
    approved = fp(yard, proposal)
    yard.bookings["BK-MID-001"].bay = 6
    with pytest.raises(ToolError, match="no longer free"):
        decide_exact(yard, "PR-0001", "approve", approved, SUP, T0 + 60)
    assert proposal.status == "expired" and yard.bookings["BK-MID-004"].bay == 7


def test_a_proposal_older_than_an_hour_expires():
    yard = sample_yard()
    proposal = proposed(yard)
    with pytest.raises(ToolError, match=r"^PR-0001 waited more than an hour and has expired\. Propose again\.$"):
        decide_exact(yard, "PR-0001", "approve", fp(yard, proposal), SUP, T0 + PROPOSAL_TTL_SECONDS + 1)
    assert proposal.status == "expired" and yard.bookings["BK-MID-004"].bay == 7


def test_exactly_an_hour_is_still_in_time():
    yard = sample_yard()
    proposal = proposed(yard)
    try:
        done = decide_exact(yard, "PR-0001", "approve", fp(yard, proposal), SUP, T0 + PROPOSAL_TTL_SECONDS)
    except ToolError as error:
        pytest.fail(f"a proposal exactly an hour old was refused: {error}")
    assert done.status == "done"


def test_a_rejection_needs_no_fingerprint():
    yard = sample_yard()
    proposed(yard)
    done = decide_exact(yard, "PR-0001", "reject", "", SUP, T0 + 60)
    assert (done.status, done.decided_by, done.decider, done.decided_at) == (
        "rejected",
        "A. Supervisor",
        "emp-2214",
        T0 + 60,
    )


def test_an_approval_is_used_once():
    yard = sample_yard()
    proposal = proposed(yard)
    approved = fp(yard, proposal)
    decide_exact(yard, "PR-0001", "approve", approved, SUP, T0 + 60)
    with pytest.raises(ToolError, match="already done"):
        decide_exact(yard, "PR-0001", "approve", approved, SUP, T0 + 61)
    assert yard.bookings["BK-MID-004"].version == 2


def test_step_4_1s_checks_still_come_first():
    yard = sample_yard()
    proposal = proposed(yard)
    with pytest.raises(Refused, match="needs the scope dock:approve"):
        decide_exact(
            yard, "PR-0001", "approve", fp(yard, proposal), SUP.model_copy(update={"scopes": ["dock:read"]}), T0
        )


def test_the_person_who_proposed_cannot_approve_through_another_program():
    yard = sample_yard()
    proposal = proposed(yard, proposer="emp-2214")
    with pytest.raises(Refused, match="another person decides it"):
        decide_exact(yard, "PR-0001", "approve", fp(yard, proposal), SUP, T0 + 60)
    assert yard.bookings["BK-MID-004"].bay == 7


# Through the server.


def call(yard, calls: list[tuple[str, dict[str, Any]]], now: float = T0 + 60, audit=None):
    async def run():
        signed_in("acme-ops-screen", "dock:read dock:approve", "DEP-MID", "emp-2214", "A. Supervisor")
        async with Client(make_dock_server(yard, audit or AuditLog(), now=lambda: now)) as client:
            return [await client.call_tool(name, arguments) for name, arguments in calls]

    return asyncio.run(run())


def test_show_change_gives_the_change_and_its_fingerprint():
    yard = sample_yard()
    proposal = proposed(yard)
    [shown] = call(yard, [("show_change", {"proposal_id": "PR-0001"})])
    assert shown.structured_content["fingerprint"] == fp(yard, proposal)
    assert shown.structured_content["vehicle"] == "ACME-104" and shown.structured_content["booking_version"] == 1


def test_the_screen_approves_with_the_fingerprint_it_was_shown():
    yard = sample_yard()
    proposed(yard)
    [shown] = call(yard, [("show_change", {"proposal_id": "PR-0001"})])
    [done] = call(
        yard,
        [
            (
                "decide",
                {
                    "proposal_id": "PR-0001",
                    "decision": "approve",
                    "fingerprint": shown.structured_content["fingerprint"],
                },
            )
        ],
    )
    assert done.structured_content["status"] == "done" and yard.bookings["BK-MID-004"].bay == 6


def test_a_fingerprint_that_is_not_64_hex_characters_is_refused_by_the_schema():
    yard = sample_yard()
    proposed(yard)
    [result] = call(yard, [("decide", {"proposal_id": "PR-0001", "decision": "approve", "fingerprint": "yes"})])
    assert result.is_error and yard.proposals["PR-0001"].status == "waiting"


def test_every_call_writes_an_audit_line_with_the_person():
    yard, audit = sample_yard(), AuditLog()
    proposal = proposed(yard)
    approved = fp(yard, proposal)
    call(
        yard,
        [
            ("show_change", {"proposal_id": "PR-0001"}),
            ("decide", {"proposal_id": "PR-0001", "decision": "approve", "fingerprint": "0" * 64}),
            ("decide", {"proposal_id": "PR-0001", "decision": "approve", "fingerprint": approved}),
        ],
        audit=audit,
    )
    assert [(line["tool"], line["subject"], line["outcome"]) for line in audit.lines] == [
        ("show_change", "emp-2214", "done"),
        ("decide", "emp-2214", "failed"),
        ("decide", "emp-2214", "done"),
    ]


def test_a_rejection_through_the_server_needs_no_fingerprint():
    yard = sample_yard()
    proposed(yard)
    [result] = call(yard, [("decide", {"proposal_id": "PR-0001", "decision": "reject"})])
    assert not result.is_error and result.structured_content["status"] == "rejected"


def test_an_approval_through_the_server_without_a_fingerprint_is_refused():
    yard = sample_yard()
    proposed(yard)
    [result] = call(yard, [("decide", {"proposal_id": "PR-0001", "decision": "approve"})])
    assert result.is_error and text(result).endswith(
        "An approval needs the fingerprint that show_change gives. Call show_change first."
    )
    assert yard.proposals["PR-0001"].status == "waiting" and yard.bookings["BK-MID-004"].bay == 7


# The proposal's own rule: who may decide and until when (step 4.4 sets it).


def test_after_an_escalation_a_depot_supervisor_may_not_decide_exactly_either():
    yard = sample_yard()
    proposal = proposed(yard)
    proposal.needs = "dock:approve-regional"
    with pytest.raises(Refused, match="needs the scope dock:approve-regional"):
        decide_exact(yard, "PR-0001", "approve", fp(yard, proposal), SUP, T0 + 60)
    regional = SUP.model_copy(update={"subject": "emp-0907", "scopes": ["dock:approve", "dock:approve-regional"]})
    assert decide_exact(yard, "PR-0001", "approve", fp(yard, proposal), regional, T0 + 60).status == "done"


def test_a_decision_after_the_proposals_deadline_does_not_count_exactly_either():
    yard = sample_yard()
    proposal = proposed(yard)
    proposal.decide_by = T0 + 15 * 60
    with pytest.raises(ToolError, match=r"^PR-0001 passed its deadline; the deadline check passes it on\.$"):
        decide_exact(yard, "PR-0001", "approve", fp(yard, proposal), SUP, T0 + 15 * 60 + 1)
    assert yard.bookings["BK-MID-004"].bay == 7
