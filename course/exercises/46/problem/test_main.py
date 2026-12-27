"""Tests for step 4.4. The graph runs in memory with an in-memory checkpointer; time is a number each test chooses."""

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from mcp.server.mcpserver.exceptions import ToolError

from access import Caller, Refused
from dock import propose, sample_yard
from main import (
    COORDINATOR,
    DEADLINE_SECONDS,
    DEPOT_SUPERVISORS,
    REGIONAL_MANAGER,
    Outbox,
    answer,
    build_graph,
    deadline_check,
    start,
    waiting_at,
)

T0 = 1_800_000_000.0
MINUTE = 60.0
SUP = Caller(
    client_id="acme-ops-screen-sup-17", scopes=["dock:read", "dock:approve"], depot="DEP-MID", name="A. Supervisor"
)


def setup(*bookings: str):
    yard, outbox, saver = sample_yard(), Outbox(), InMemorySaver()
    app = build_graph(yard, outbox).compile(checkpointer=saver)
    for booking_id in bookings or ("BK-MID-004",):
        proposal = propose(yard, booking_id, 6 if booking_id.endswith("4") else 8, "acme-coordinator", at=T0)
        start(app, yard, outbox, proposal.proposal_id, T0)
    return yard, outbox, saver, app


# The run waits, and a person decides.


def test_a_new_run_waits_at_level_1_with_a_deadline_15_minutes_away():
    _, outbox, _, app = setup()
    run = waiting_at(app, "PR-0001")
    assert run is not None and run["level"] == 1 and run["deadline"] == T0 + 15 * MINUTE == T0 + DEADLINE_SECONDS
    assert outbox.sent == [
        (DEPOT_SUPERVISORS["DEP-MID"], "PR-0001 at DEP-MID waits for your decision within 15 minutes.")
    ]


def test_an_approval_resumes_the_run_and_moves_the_booking():
    yard, _, _, app = setup()
    final = answer(app, yard, "PR-0001", "approve", SUP)
    assert final["outcome"] == "done" and waiting_at(app, "PR-0001") is None
    assert yard.bookings["BK-MID-004"].bay == 6 and yard.proposals["PR-0001"].decided_by == "A. Supervisor"


def test_a_rejection_ends_the_run_and_moves_nothing():
    yard, _, _, app = setup()
    final = answer(app, yard, "PR-0001", "reject", SUP)
    assert final["outcome"] == "rejected" and yard.proposals["PR-0001"].status == "rejected"
    assert yard.bookings["BK-MID-004"].bay == 7 and yard.proposals["PR-0001"].decided_by == "A. Supervisor"


def test_only_a_named_supervisor_of_the_depot_who_did_not_propose_may_answer():
    yard, _, _, app = setup()
    with pytest.raises(Refused, match="needs the scope dock:approve"):
        answer(app, yard, "PR-0001", "approve", SUP.model_copy(update={"scopes": ["dock:read"]}))
    with pytest.raises(Refused, match="named person"):
        answer(app, yard, "PR-0001", "approve", SUP.model_copy(update={"name": None}))
    with pytest.raises(Refused, match="only, not DEP-MID"):
        answer(app, yard, "PR-0001", "approve", SUP.model_copy(update={"depot": "DEP-NW"}))
    with pytest.raises(Refused, match=r"^You proposed PR-0001; another person decides it\.$"):
        answer(app, yard, "PR-0001", "approve", SUP.model_copy(update={"client_id": "acme-coordinator"}))
    assert waiting_at(app, "PR-0001") is not None and yard.bookings["BK-MID-004"].bay == 7


def test_a_run_that_is_not_waiting_cannot_be_answered():
    yard, _, _, app = setup()
    answer(app, yard, "PR-0001", "approve", SUP)
    with pytest.raises(ToolError, match=r"^PR-0001 is not waiting for a decision\.$"):
        answer(app, yard, "PR-0001", "approve", SUP)
    assert yard.bookings["BK-MID-004"].version == 2


# Nobody answers: the deadline check.


def test_before_the_deadline_nothing_happens():
    _, outbox, saver, app = setup()
    assert deadline_check(app, saver, T0 + 15 * MINUTE - 1) == []
    assert len(outbox.sent) == 1 and waiting_at(app, "PR-0001")["level"] == 1


def test_at_the_deadline_the_run_escalates_to_the_regional_manager():
    _, outbox, saver, app = setup()
    assert deadline_check(app, saver, T0 + 15 * MINUTE) == ["PR-0001"]
    run = waiting_at(app, "PR-0001")
    assert run is not None and run["level"] == 2 and run["deadline"] == T0 + 30 * MINUTE
    assert outbox.sent[-1] == (
        REGIONAL_MANAGER,
        "PR-0001 at DEP-MID waits for a decision: nobody decided in 15 minutes.",
    )


def test_a_second_check_before_the_new_deadline_does_nothing():
    _, outbox, saver, app = setup()
    deadline_check(app, saver, T0 + 15 * MINUTE)
    assert deadline_check(app, saver, T0 + 20 * MINUTE) == [] and len(outbox.sent) == 2


def test_the_regional_manager_can_decide_after_the_escalation():
    yard, _, saver, app = setup()
    deadline_check(app, saver, T0 + 16 * MINUTE)
    manager = Caller(client_id="acme-regional-7", scopes=["dock:approve"], depot="DEP-MID", name="R. Manager")
    assert answer(app, yard, "PR-0001", "approve", manager)["outcome"] == "done"
    assert yard.proposals["PR-0001"].decided_by == "R. Manager"


def test_after_30_minutes_with_no_answer_the_proposal_expires_and_the_coordinator_is_told():
    yard, outbox, saver, app = setup()
    deadline_check(app, saver, T0 + 15 * MINUTE)
    assert deadline_check(app, saver, T0 + 30 * MINUTE) == ["PR-0001"]
    assert waiting_at(app, "PR-0001") is None and yard.proposals["PR-0001"].status == "expired"
    assert outbox.sent[-1] == (
        COORDINATOR,
        "PR-0001 expired: nobody decided in 30 minutes. Propose again if it is still needed.",
    )
    assert yard.bookings["BK-MID-004"].bay == 7


def test_a_check_long_after_both_deadlines_escalates_first_and_does_not_skip_a_level():
    yard, outbox, saver, app = setup()
    assert deadline_check(app, saver, T0 + 3 * 60 * MINUTE) == ["PR-0001"]
    assert waiting_at(app, "PR-0001")["level"] == 2 and outbox.sent[-1][0] == REGIONAL_MANAGER


def test_decided_runs_are_left_alone_and_several_runs_are_checked_in_order():
    yard, _, saver, app = setup("BK-MID-004", "BK-MID-001", "BK-NW-004")
    answer(app, yard, "PR-0002", "reject", SUP)
    assert deadline_check(app, saver, T0 + 15 * MINUTE) == ["PR-0001", "PR-0003"]


# The pause survives a restart.


def test_a_new_process_with_the_same_saved_runs_carries_on():
    yard, outbox, saver, app = setup()
    restarted = build_graph(yard, outbox).compile(checkpointer=saver)
    assert waiting_at(restarted, "PR-0001") is not None
    assert deadline_check(restarted, saver, T0 + 15 * MINUTE) == ["PR-0001"]
    assert answer(restarted, yard, "PR-0001", "approve", SUP)["outcome"] == "done"
    assert yard.bookings["BK-MID-004"].bay == 6


def test_the_graph_has_its_five_nodes():
    yard, outbox = sample_yard(), Outbox()
    nodes = set(build_graph(yard, outbox).compile().get_graph().nodes)
    assert {"wait", "approved", "rejected", "escalate", "expire"} <= nodes
