"""Tests for step 4.4. The graph runs in memory with an in-memory checkpointer; time is a number each test chooses."""

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from mcp.server.mcpserver.exceptions import ToolError

from access import Caller, Refused
from audit import AuditLog
from dock import propose, sample_yard
from main import (
    COORDINATOR,
    DEADLINE_SECONDS,
    DEPOT_SUPERVISORS,
    REGIONAL_MANAGER,
    Outbox,
    Run,
    answer,
    build_graph,
    deadline_check,
    decide_on_screen,
    start,
    waiting_at,
)

T0 = 1_800_000_000.0
MINUTE = 60.0
# The supervisors' screen is one program (client id acme-ops-screen) for every supervisor and for the regional
# transport manager; each person is told apart by their subject, an employee id.
SUP = Caller(
    client_id="acme-ops-screen",
    scopes=["dock:read", "dock:approve"],
    depot="DEP-MID",
    subject="emp-2214",
    name="A. Supervisor",
)
# The regional transport manager's token holds the regional scope that an escalated run needs.
MANAGER = SUP.model_copy(
    update={"subject": "emp-0907", "name": "R. Manager", "scopes": ["dock:approve", "dock:approve-regional"]}
)


def setup(*bookings: str, audit: AuditLog | None = None):
    yard, outbox, saver = sample_yard(), Outbox(), InMemorySaver()
    app = build_graph(yard, outbox, audit or AuditLog()).compile(checkpointer=saver)
    for booking_id in bookings or ("BK-MID-004",):
        bay = 6 if booking_id.endswith("4") else 8
        proposal = propose(yard, booking_id, bay, "acme-coordinator", "acme-coordinator", at=T0)
        start(app, yard, outbox, proposal.proposal_id, T0)
    return yard, outbox, saver, app


def decide(app, yard, decision, caller=SUP, now=T0 + MINUTE, proposal_id="PR-0001", audit=None):
    return answer(app, yard, audit or AuditLog(), proposal_id, decision, caller, now)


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
    final = decide(app, yard, "approve")
    assert final["outcome"] == "done" and waiting_at(app, "PR-0001") is None
    assert yard.bookings["BK-MID-004"].bay == 6 and yard.proposals["PR-0001"].decided_by == "A. Supervisor"


def test_a_rejection_ends_the_run_and_moves_nothing():
    yard, _, _, app = setup()
    final = decide(app, yard, "reject")
    assert final["outcome"] == "rejected" and yard.proposals["PR-0001"].status == "rejected"
    assert yard.bookings["BK-MID-004"].bay == 7 and yard.proposals["PR-0001"].decided_by == "A. Supervisor"


def test_only_a_named_supervisor_of_the_depot_who_did_not_propose_may_answer():
    yard, _, _, app = setup()
    with pytest.raises(Refused, match="needs the scope dock:approve"):
        decide(app, yard, "approve", SUP.model_copy(update={"scopes": ["dock:read"]}))
    with pytest.raises(Refused, match="named person"):
        decide(app, yard, "approve", SUP.model_copy(update={"name": None}))
    with pytest.raises(Refused, match="only, not DEP-MID"):
        decide(app, yard, "approve", SUP.model_copy(update={"depot": "DEP-NW"}))
    with pytest.raises(Refused, match=r"^You proposed PR-0001; another person decides it\.$"):
        decide(app, yard, "approve", SUP.model_copy(update={"subject": "acme-coordinator", "name": "Bot"}))
    assert waiting_at(app, "PR-0001") is not None and yard.bookings["BK-MID-004"].bay == 7


def test_a_run_that_is_not_waiting_cannot_be_answered():
    yard, _, _, app = setup()
    decide(app, yard, "approve")
    with pytest.raises(ToolError, match=r"^PR-0001 is not waiting for a decision\.$"):
        decide(app, yard, "approve")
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
    assert decide(app, yard, "approve", MANAGER, now=T0 + 20 * MINUTE)["outcome"] == "done"
    proposal = yard.proposals["PR-0001"]
    assert (proposal.decided_by, proposal.decider, proposal.decided_at) == ("R. Manager", "emp-0907", T0 + 20 * MINUTE)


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
    decide(app, yard, "reject", proposal_id="PR-0002")
    assert deadline_check(app, saver, T0 + 15 * MINUTE) == ["PR-0001", "PR-0003"]


# The pause survives a restart.


def test_a_new_process_with_the_same_saved_runs_carries_on():
    yard, outbox, saver, app = setup()
    restarted = build_graph(yard, outbox, AuditLog()).compile(checkpointer=saver)
    assert waiting_at(restarted, "PR-0001") is not None
    assert deadline_check(restarted, saver, T0 + 15 * MINUTE) == ["PR-0001"]
    assert decide(restarted, yard, "approve", MANAGER, now=T0 + 16 * MINUTE)["outcome"] == "done"
    assert yard.bookings["BK-MID-004"].bay == 6


def test_the_graph_has_its_five_nodes():
    yard, outbox = sample_yard(), Outbox()
    nodes = set(build_graph(yard, outbox, AuditLog()).compile().get_graph().nodes)
    assert {"wait", "approved", "rejected", "escalate", "expire"} <= nodes


# Late answers, a yard that moved, and a node that runs twice.


def test_an_answer_after_the_deadline_is_refused_even_when_the_check_has_not_run():
    yard, _, _, app = setup()  # the scheduler is down: nothing has escalated the run
    with pytest.raises(ToolError, match=r"^PR-0001 passed its deadline; the deadline check passes it on\.$"):
        decide(app, yard, "approve", now=T0 + 3 * 60 * MINUTE)
    assert waiting_at(app, "PR-0001") is not None and yard.bookings["BK-MID-004"].bay == 7


def test_an_answer_exactly_at_the_deadline_is_in_time():
    yard, _, _, app = setup()
    assert decide(app, yard, "approve", now=T0 + DEADLINE_SECONDS)["outcome"] == "done"


def test_an_approval_after_the_bay_was_taken_expires_and_tells_the_coordinator():
    yard, outbox, _, app = setup()
    yard.bookings["BK-MID-001"].bay = 6  # another move lands in bay 6 while the run waits
    final = decide(app, yard, "approve")
    assert final["outcome"] == "expired" and final["reason"] == "Bay 6 at DEP-MID is no longer free. Propose again."
    assert yard.proposals["PR-0001"].status == "expired" and yard.bookings["BK-MID-004"].bay == 7
    assert outbox.sent[-1] == (COORDINATOR, "PR-0001 expired: Bay 6 at DEP-MID is no longer free. Propose again.")


def test_an_approval_of_a_proposal_decided_elsewhere_moves_nothing():
    yard, _, _, app = setup()
    yard.proposals["PR-0001"].status = "rejected"  # decided through step 4.1's decide tool meanwhile
    final = decide(app, yard, "approve")
    assert final["outcome"] == "already decided" and final["reason"] == "PR-0001 is already rejected."
    assert yard.proposals["PR-0001"].status == "rejected" and yard.bookings["BK-MID-004"].bay == 7


def test_the_approved_node_run_twice_moves_the_booking_once():
    yard, _, _, app = setup()
    decide(app, yard, "approve", now=T0 + MINUTE)
    state: Run = {"proposal_id": "PR-0001", "decided_by": "A. Supervisor", "decider": "emp-2214", "at": T0 + MINUTE}
    approved = build_graph(yard, Outbox(), AuditLog()).compile().nodes["approved"]
    assert approved.invoke(state)["outcome"] == "done"  # a retry after a crash runs the node again from its start
    assert yard.bookings["BK-MID-004"].version == 2 and yard.bookings["BK-MID-004"].bay == 6


def test_the_approved_node_records_who_decided_and_when():
    yard, _, _, app = setup()
    decide(app, yard, "approve", now=T0 + 2 * MINUTE)
    proposal = yard.proposals["PR-0001"]
    assert (proposal.decided_by, proposal.decider, proposal.decided_at) == (
        "A. Supervisor",
        "emp-2214",
        T0 + 2 * MINUTE,
    )


def test_the_person_who_proposed_cannot_answer_through_another_program():
    yard, _, _, app = setup()
    yard.proposals["PR-0001"].proposer = "emp-2214"  # A. Supervisor asked the coordinator to propose it
    with pytest.raises(Refused, match="another person decides it"):
        decide(app, yard, "approve", SUP)
    assert decide(app, yard, "approve", MANAGER)["outcome"] == "done"


# The audit trail.


def test_answers_escalations_and_expiries_each_write_one_line():
    audit = AuditLog()
    yard, _, saver, app = setup("BK-MID-004", "BK-MID-001", audit=audit)
    with pytest.raises(Refused):
        decide(app, yard, "approve", SUP.model_copy(update={"scopes": ["dock:read"]}), audit=audit)
    decide(app, yard, "approve", audit=audit)
    deadline_check(app, saver, T0 + 15 * MINUTE)
    deadline_check(app, saver, T0 + 30 * MINUTE)
    assert [(line["tool"], line["subject"], line["outcome"], line["at"]) for line in audit.lines] == [
        ("answer", "emp-2214", "refused", "2027-01-15T08:01:00+00:00"),
        ("answer", "emp-2214", "done", "2027-01-15T08:01:00+00:00"),
        ("deadline_check", "acme-deadline-check", "escalated", "2027-01-15T08:15:00+00:00"),
        ("deadline_check", "acme-deadline-check", "expired", "2027-01-15T08:30:00+00:00"),
    ]
    assert [line["arguments"]["proposal_id"] for line in audit.lines] == ["PR-0001", "PR-0001", "PR-0002", "PR-0002"]


# A decision made outside the run is never overwritten.


def screen_decides(yard, status):
    """B. Supervisor decides PR-0001 on the supervisors' screen (step 4.1), outside the run."""
    proposal = yard.proposals["PR-0001"]
    proposal.decided_by, proposal.decider, proposal.decided_at = "B. Supervisor", "emp-3051", T0 + 2 * MINUTE
    if status == "done":
        yard.bookings["BK-MID-004"].bay, yard.bookings["BK-MID-004"].version = 6, 2
    proposal.status = status


def test_a_late_reject_does_not_overwrite_an_approval_made_on_the_screen():
    yard, outbox, _, app = setup()
    screen_decides(yard, "done")
    final = decide(app, yard, "reject", now=T0 + 3 * MINUTE)
    assert final["outcome"] == "already decided" and final["reason"] == "PR-0001 is already done."
    proposal = yard.proposals["PR-0001"]
    assert (proposal.status, proposal.decider) == ("done", "emp-3051") and yard.bookings["BK-MID-004"].bay == 6
    assert len(outbox.sent) == 1 and waiting_at(app, "PR-0001") is None


def test_a_deadline_after_a_rejection_on_the_screen_changes_nothing_and_tells_nobody():
    audit = AuditLog()
    yard, outbox, saver, app = setup(audit=audit)
    screen_decides(yard, "rejected")
    assert deadline_check(app, saver, T0 + 15 * MINUTE) == ["PR-0001"]
    assert waiting_at(app, "PR-0001") is None and deadline_check(app, saver, T0 + 30 * MINUTE) == []
    assert yard.proposals["PR-0001"].status == "rejected" and yard.proposals["PR-0001"].decider == "emp-3051"
    assert len(outbox.sent) == 1 and audit.lines == []


def test_an_expiry_after_a_decision_on_the_screen_changes_nothing():
    yard, outbox, saver, app = setup()
    deadline_check(app, saver, T0 + 15 * MINUTE)
    screen_decides(yard, "done")
    deadline_check(app, saver, T0 + 30 * MINUTE)
    assert yard.proposals["PR-0001"].status == "done" and len(outbox.sent) == 2


# Escalation hands the decision to the regional transport manager.


def test_after_the_escalation_a_depot_supervisor_may_not_decide():
    yard, _, saver, app = setup()
    deadline_check(app, saver, T0 + 15 * MINUTE)
    with pytest.raises(Refused, match="needs the scope dock:approve-regional"):
        decide(app, yard, "approve", SUP, now=T0 + 20 * MINUTE)
    assert waiting_at(app, "PR-0001") is not None and yard.bookings["BK-MID-004"].bay == 7


def test_before_the_escalation_a_depot_supervisor_needs_no_regional_scope():
    yard, _, _, app = setup()
    assert decide(app, yard, "approve", SUP, now=T0 + 5 * MINUTE)["outcome"] == "done"


# A node that runs again sends each notice once.


def test_an_escalation_run_twice_tells_the_regional_manager_once_and_writes_one_line():
    yard, outbox, audit = sample_yard(), Outbox(), AuditLog()
    propose(yard, "BK-MID-004", 6, "acme-coordinator", "acme-coordinator", at=T0)
    escalate = build_graph(yard, outbox, audit).compile().nodes["escalate"]
    state: Run = {"proposal_id": "PR-0001", "deadline": T0 + DEADLINE_SECONDS, "level": 1, "at": T0 + DEADLINE_SECONDS}
    escalate.invoke(state)
    escalate.invoke(state)
    assert [to for to, _ in outbox.sent] == [REGIONAL_MANAGER] and len(audit.lines) == 1


def test_an_expiry_run_twice_tells_the_coordinator_once_and_writes_one_line():
    yard, outbox, audit = sample_yard(), Outbox(), AuditLog()
    propose(yard, "BK-MID-004", 6, "acme-coordinator", "acme-coordinator", at=T0)
    expire = build_graph(yard, outbox, audit).compile().nodes["expire"]
    state: Run = {"proposal_id": "PR-0001", "deadline": T0 + 30 * MINUTE, "level": 2, "at": T0 + 30 * MINUTE}
    expire.invoke(state)
    expire.invoke(state)
    assert [to for to, _ in outbox.sent] == [COORDINATOR] and len(audit.lines) == 1


# A run that stopped midway is carried on by the deadline check.


def test_a_run_that_crashed_in_approved_is_carried_on_by_the_next_check():
    yard, _, saver, app = setup()
    real_free_bays = yard.free_bays
    calls = []

    def flaky(depot):
        calls.append(depot)
        if len(calls) == 1:
            raise RuntimeError("the dock system went away")
        return real_free_bays(depot)

    yard.free_bays = flaky  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        decide(app, yard, "approve", now=T0 + MINUTE)
    assert waiting_at(app, "PR-0001") is None and yard.bookings["BK-MID-004"].bay == 7
    assert deadline_check(app, saver, T0 + 2 * MINUTE) == ["PR-0001"]
    assert yard.bookings["BK-MID-004"].bay == 6 and yard.bookings["BK-MID-004"].version == 2
    assert deadline_check(app, saver, T0 + 60 * MINUTE) == []


# Every resume saves its checkpoint before the next step starts.


class Watched:
    """A compiled graph that records the keyword arguments of every invoke."""

    def __init__(self, app):
        self.app, self.durability = app, []

    def invoke(self, *args, **kwargs):
        self.durability.append(kwargs.get("durability"))
        return self.app.invoke(*args, **kwargs)

    def get_state(self, *args, **kwargs):
        return self.app.get_state(*args, **kwargs)


def test_answers_and_checks_resume_with_durability_sync():
    yard, _, saver, app = setup("BK-MID-004", "BK-MID-001")
    watched = Watched(app)
    decide(watched, yard, "approve", now=T0 + MINUTE)
    deadline_check(watched, saver, T0 + 15 * MINUTE)
    assert watched.durability == ["sync", "sync"]


# The hand-over holds on every way to decide.


def test_after_the_escalation_the_screen_refuses_a_depot_supervisor_and_takes_the_regional_manager():
    yard, outbox, saver, app = setup()
    deadline_check(app, saver, T0 + 15 * MINUTE)
    with pytest.raises(Refused, match="needs the scope dock:approve-regional"):
        decide_on_screen(yard, "PR-0001", "approve", SUP, T0 + 20 * MINUTE)
    assert decide_on_screen(yard, "PR-0001", "approve", MANAGER, T0 + 20 * MINUTE).decider == "emp-0907"
    deadline_check(app, saver, T0 + 30 * MINUTE)  # the run sees it decided, and tells nobody
    assert yard.bookings["BK-MID-004"].bay == 6 and len(outbox.sent) == 2


def test_the_screen_refuses_a_yes_long_after_the_deadline_when_the_check_is_down():
    yard, _, _, app = setup()
    with pytest.raises(ToolError, match="passed its deadline"):
        decide_on_screen(yard, "PR-0001", "approve", SUP, T0 + 3 * 60 * MINUTE)
    assert yard.bookings["BK-MID-004"].bay == 7


def test_an_answer_checked_before_an_escalation_that_lands_after_it_does_not_count():
    yard, outbox, saver, app = setup()

    class EscalatesFirst:
        """The scheduler, in another process, escalates the run between answer's checks and its resume."""

        def get_state(self, *args, **kwargs):
            return app.get_state(*args, **kwargs)

        def invoke(self, value, *args, **kwargs):
            deadline_check(app, saver, T0 + 15 * MINUTE)
            return app.invoke(value, *args, **kwargs)

    with pytest.raises(ToolError, match=r"^PR-0001 was escalated while you decided"):
        decide(EscalatesFirst(), yard, "approve", SUP, now=T0 + 15 * MINUTE)
    assert yard.bookings["BK-MID-004"].bay == 7 and waiting_at(app, "PR-0001")["level"] == 2
    assert decide(app, yard, "approve", MANAGER, now=T0 + 16 * MINUTE)["outcome"] == "done"


# Notices first, status last: a crash in between is retried in full.


def test_a_notice_that_fails_once_in_expire_is_sent_by_the_next_check():
    audit = AuditLog()
    yard, outbox, saver, app = setup(audit=audit)
    deadline_check(app, saver, T0 + 15 * MINUTE)
    real_send, failures = outbox.send, []

    def flaky(to, text, event=None):
        if to == COORDINATOR and not failures:
            failures.append(to)
            raise RuntimeError("the mail server went away")
        real_send(to, text, event)

    outbox.send = flaky  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        deadline_check(app, saver, T0 + 30 * MINUTE)
    assert yard.proposals["PR-0001"].status == "waiting"
    assert deadline_check(app, saver, T0 + 31 * MINUTE) == ["PR-0001"]
    assert yard.proposals["PR-0001"].status == "expired" and outbox.sent[-1][0] == COORDINATOR
    assert [line["outcome"] for line in audit.lines] == ["escalated", "expired"]


def test_the_rejected_node_run_twice_rejects_once():
    yard, _, _, app = setup()
    decide(app, yard, "reject", now=T0 + MINUTE)
    state: Run = {"proposal_id": "PR-0001", "decided_by": "A. Supervisor", "decider": "emp-2214", "at": T0 + MINUTE}
    rejected = build_graph(yard, Outbox(), AuditLog()).compile().nodes["rejected"]
    assert rejected.invoke(state)["outcome"] == "rejected"
    assert yard.proposals["PR-0001"].decided_at == T0 + MINUTE


def test_the_check_carries_on_a_stopped_run_with_durability_sync():
    yard, _, saver, app = setup()
    real_free_bays, calls = yard.free_bays, []

    def flaky(depot):
        calls.append(depot)
        if len(calls) == 1:
            raise RuntimeError("the dock system went away")
        return real_free_bays(depot)

    yard.free_bays = flaky  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        decide(app, yard, "approve", now=T0 + MINUTE)
    watched = Watched(app)
    deadline_check(watched, saver, T0 + 2 * MINUTE)
    assert watched.durability == ["sync"] and yard.bookings["BK-MID-004"].bay == 6


def test_a_crash_after_the_notice_in_expire_does_not_tell_the_coordinator_twice():
    audit = AuditLog()
    yard, outbox, saver, app = setup(audit=audit)
    deadline_check(app, saver, T0 + 15 * MINUTE)
    real_write, failures = audit.write, []

    def flaky(line, event=None):
        if line["outcome"] == "expired" and not failures:
            failures.append(line)
            raise RuntimeError("the audit store went away")
        real_write(line, event)

    audit.write = flaky  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        deadline_check(app, saver, T0 + 30 * MINUTE)
    deadline_check(app, saver, T0 + 31 * MINUTE)
    assert [to for to, _ in outbox.sent].count(COORDINATOR) == 1
    assert yard.proposals["PR-0001"].status == "expired" and [line["outcome"] for line in audit.lines] == [
        "escalated",
        "expired",
    ]


def test_an_approval_that_expires_is_audited_even_when_the_check_finishes_it():
    audit = AuditLog()
    yard, outbox, saver, app = setup(audit=audit)
    yard.bookings["BK-MID-001"].bay = 6  # bay 6 is taken, so the approval will expire
    real_send, failures = outbox.send, []

    def flaky(to, text, event=None):
        if to == COORDINATOR and not failures:
            failures.append(to)
            raise RuntimeError("the mail server went away")
        real_send(to, text, event)

    outbox.send = flaky  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        decide(app, yard, "approve", audit=audit, now=T0 + MINUTE)
    assert yard.proposals["PR-0001"].status == "waiting"
    assert deadline_check(app, saver, T0 + 2 * MINUTE) == ["PR-0001"]
    assert yard.proposals["PR-0001"].status == "expired"
    assert [(line["tool"], line["subject"], line["outcome"]) for line in audit.lines] == [
        ("answer", "emp-2214", "failed"),
        ("approved", "emp-2214", "expired"),
    ]
    deadline_check(app, saver, T0 + 3 * MINUTE)
    assert len(audit.lines) == 2 and [to for to, _ in outbox.sent].count(COORDINATOR) == 1
