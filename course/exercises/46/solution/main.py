"""Step 4.4: nobody answers. A LangGraph run waits for a decision, with a deadline, and escalates when it passes.

Everything runs offline, in memory: time is a number the tests choose, and notifications go to a list. Run it with
`python main.py`.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict, cast

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt
from mcp.server.mcpserver.exceptions import ToolError

from access import Caller, Refused, require_depot, require_scope
from audit import AuditLog, Outcome, audit_line
from dock import Booking, Proposal, Yard, propose, sample_yard

DEADLINE_SECONDS = 15 * 60  # the depot supervisor has 15 minutes, then the regional transport manager has 15 more
DEPOT_SUPERVISORS = {
    "DEP-MID": "supervisors@dep-mid.acme-freight.example",
    "DEP-NW": "supervisors@dep-nw.acme-freight.example",
}
REGIONAL_MANAGER = "regional-transport@acme-freight.example"
COORDINATOR = "coordinator@acme-freight.example"
REGIONAL_SCOPE = "dock:approve-regional"  # who may decide once a run is escalated: the regional transport manager
RUN_ID = "acme-dock-run"  # the proposal's run, as it appears in the audit trail when it ends a move itself
# The scheduled deadline check is a program; its audit lines name it as the caller.
SCHEDULER = Caller(client_id="acme-deadline-check", scopes=[], depot=None, subject="acme-deadline-check")

Answer = Literal["approve", "reject", "timeout"]


class Run(TypedDict, total=False):
    """The state of one proposal's run, saved by the checkpointer at every pause."""

    proposal_id: str
    deadline: float  # seconds since 1 January 1970
    level: int  # 1: the depot's supervisors decide; 2: escalated, only the regional transport manager decides
    answer: Answer
    decided_by: str | None  # the person's name, for display
    decider: str | None  # the person's subject
    at: float  # when the run was resumed: the decision, or the deadline check
    checked_level: int | None  # the level that answer checked the decider against
    outcome: Literal["done", "rejected", "expired", "already decided"]
    reason: str  # why an approved move expired, or how the proposal was decided outside the run


@dataclass
class Outbox:
    """Where notifications go. At a customer, their email or chat; here, a list of (to, text). A notice sent with an
    `event` id is sent once: a node that runs again sends the same id, and the outbox skips it. Given."""

    sent: list[tuple[str, str]] = field(default_factory=list)
    events: set[str] = field(default_factory=set)

    def send(self, to: str, text: str, event: str | None = None) -> None:
        if event is not None:
            if event in self.events:
                return
            self.events.add(event)
        self.sent.append((to, text))


def node(action: Callable[[Run], Run]) -> Any:
    """A node's function, as add_node takes it. LangGraph 1.3.6's type hints for add_node do not accept a plain
    function under mypy --strict, so this passes it through unchanged. Given."""
    return action


def still_true(yard: Yard, proposal: Proposal) -> str | None:
    """Step 4.2's check: why the proposal no longer describes the yard, or None. Given."""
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


def decide_on_screen(
    yard: Yard, proposal_id: str, decision: Literal["approve", "reject"], caller: Caller, at: float
) -> Proposal:
    """Step 4.1's decide, as the supervisors' screen calls it, outside any run, with the proposal's own rule: its
    needs scope and its decide_by. Given."""
    require_scope(caller, "dock:approve")
    if not caller.name:
        raise Refused("A decision needs a named person. Sign in as yourself, not as a program.")
    proposal = yard.proposals[proposal_id]
    require_depot(caller, yard.bookings[proposal.booking_id].depot)
    if caller.subject == proposal.proposer:
        raise Refused(f"You proposed {proposal_id}; another person decides it.")
    if proposal.status != "waiting":
        raise ToolError(f"{proposal_id} is already {proposal.status}.")
    require_scope(caller, proposal.needs)
    if proposal.decide_by is not None and at > proposal.decide_by:
        raise ToolError(f"{proposal_id} passed its deadline; the deadline check passes it on.")
    proposal.decided_by, proposal.decider, proposal.decided_at = caller.name, caller.subject, at
    if decision == "reject":
        proposal.status = "rejected"
    else:
        carry_out(yard, proposal)
    return proposal


def build_graph(yard: Yard, outbox: Outbox, audit: AuditLog) -> StateGraph[Run]:
    """The graph of one proposal's run, uncompiled. Nodes and edges:

    Add each node with graph.add_node(name, node(function)). A node runs again from its start when a run resumes
    or is retried, so each one must be safe to run twice: a move happens once, and each notice and audit line is
    sent with an event id, so it is sent once. A node sends its notices and writes its lines first and changes the
    proposal's status last, so a crash between the two leaves the proposal waiting and the node is retried in full.

    A proposal can be decided outside the run, on the supervisors' screen (step 4.1). So "approved", "rejected",
    "escalate" and "expire" each start by checking that the proposal is still "waiting" (after "approved" and
    "rejected" have checked whether this run itself decided it). If it is not, the node changes nothing and sends
    nothing: outcome "already decided", reason "<id> is already <status>.", then END.

    - "wait": interrupt({"proposal_id": ..., "deadline": ..., "level": ...}), with nothing before it; the value it
      resumes with is {"answer": Answer, "decided_by": str | None, "decider": str | None, "at": float, "level": the
      level answer checked, or None for a timeout}, which the node returns into the state (the level as
      checked_level).
    - After "wait": "timeout" at level 1 goes to "escalate", and at level 2 to "expire". An "approve" or "reject"
      whose checked_level is not the run's level goes back to "wait": the run was escalated after the decider was
      checked. Otherwise "approve" goes to "approved" and "reject" to "rejected".
    - "approved", then END:
      1. Already done by this run (status "done" and decider and decided_at are the run's): outcome "done".
      2. Not "waiting": "already decided", as above.
      3. still_true gives a reason: send COORDINATOR "<id> expired: <reason>" (event "<id>:expired"), write the
         audit line (a Caller with client id RUN_ID and the run's decider as subject, "approved", {"proposal_id":
         id}, "expired", the run's at) with the same event, then status "expired"; outcome "expired" with the
         reason.
      4. Otherwise record who decided and when (decided_by, decider, decided_at from the run) and carry_out;
         outcome "done".
    - "rejected", then END: already rejected by this run: outcome "rejected"; not "waiting": "already decided";
      otherwise status "rejected", who decided and when; outcome "rejected".
    - "escalate": not "waiting": "already decided", then END. Otherwise send REGIONAL_MANAGER "<id> at <depot> waits
      for a decision: nobody decided in 15 minutes." (event "<id>:1:escalated"), write the audit line (SCHEDULER,
      "deadline_check", {"proposal_id": id}, "escalated", the run's at) with the same event, then hand the
      decision on: the proposal's needs becomes REGIONAL_SCOPE and its decide_by deadline + DEADLINE_SECONDS, and
      the run's level 2 and deadline + DEADLINE_SECONDS; then back to "wait". (The 1 in the event id is the level
      that timed out.)
    - "expire": not "waiting": "already decided". Otherwise send COORDINATOR "<id> expired: nobody decided in 30
      minutes. Propose again if it is still needed." (event "<id>:expired"), write the audit line as for escalate,
      with "expired" (event "<id>:expired"), then status "expired"; outcome "expired". Then END.
    START goes to "wait".
    """
    graph: StateGraph[Run] = StateGraph(Run)

    def depot_of(run: Run) -> str:
        return yard.bookings[yard.proposals[run["proposal_id"]].booking_id].depot

    def wait(run: Run) -> Run:
        reply = interrupt({"proposal_id": run["proposal_id"], "deadline": run["deadline"], "level": run["level"]})
        return {
            "answer": reply["answer"],
            "decided_by": reply.get("decided_by"),
            "decider": reply.get("decider"),
            "at": reply["at"],
            "checked_level": reply.get("level"),
        }

    def after_wait(run: Run) -> str:
        if run["answer"] == "timeout":
            return "escalate" if run["level"] == 1 else "expire"
        if run.get("checked_level") != run["level"]:
            return "wait"  # escalated after the decider was checked: the decision is no longer theirs
        return "approved" if run["answer"] == "approve" else "rejected"

    def after_escalate(run: Run) -> str:
        return END if run.get("outcome") == "already decided" else "wait"

    def record(proposal: Proposal, run: Run) -> None:
        proposal.decided_by, proposal.decider, proposal.decided_at = (
            run.get("decided_by"),
            run.get("decider"),
            run["at"],
        )

    def by_this_run(proposal: Proposal, run: Run) -> bool:
        return (proposal.decider, proposal.decided_at) == (run.get("decider"), run["at"])

    def decided_elsewhere(proposal: Proposal) -> Run | None:
        if proposal.status == "waiting":
            return None
        return {"outcome": "already decided", "reason": f"{proposal.proposal_id} is already {proposal.status}."}

    def approved(run: Run) -> Run:
        proposal = yard.proposals[run["proposal_id"]]
        if proposal.status == "done" and by_this_run(proposal, run):
            return {"outcome": "done"}
        elsewhere = decided_elsewhere(proposal)
        if elsewhere is not None:
            return elsewhere
        reason = still_true(yard, proposal)
        if reason is not None:
            event = f"{proposal.proposal_id}:expired"
            outbox.send(COORDINATOR, f"{proposal.proposal_id} expired: {reason}", event=event)
            # The line names the run, acting on the person's approval: whoever finishes it, answer or the check.
            by = Caller(client_id=RUN_ID, scopes=[], depot=None, subject=run.get("decider") or RUN_ID)
            audit.write(
                audit_line(by, "approved", {"proposal_id": proposal.proposal_id}, "expired", run["at"]), event=event
            )
            proposal.status = "expired"  # last, after the notice and the line, so a crash before it is retried in full
            return {"outcome": "expired", "reason": reason}
        record(proposal, run)
        carry_out(yard, proposal)
        return {"outcome": "done"}

    def rejected(run: Run) -> Run:
        proposal = yard.proposals[run["proposal_id"]]
        if proposal.status == "rejected" and by_this_run(proposal, run):
            return {"outcome": "rejected"}
        elsewhere = decided_elsewhere(proposal)
        if elsewhere is not None:
            return elsewhere
        proposal.status = "rejected"
        record(proposal, run)
        return {"outcome": "rejected"}

    def escalate(run: Run) -> Run:
        proposal_id = run["proposal_id"]
        elsewhere = decided_elsewhere(yard.proposals[proposal_id])
        if elsewhere is not None:
            return elsewhere
        event = f"{proposal_id}:1:escalated"
        text = f"{proposal_id} at {depot_of(run)} waits for a decision: nobody decided in 15 minutes."
        outbox.send(REGIONAL_MANAGER, text, event=event)
        line = audit_line(SCHEDULER, "deadline_check", {"proposal_id": proposal_id}, "escalated", run["at"])
        audit.write(line, event=event)
        proposal = yard.proposals[proposal_id]  # hand the decision on, on the proposal, so every way to decide sees it
        proposal.needs, proposal.decide_by = REGIONAL_SCOPE, run["deadline"] + DEADLINE_SECONDS
        return {"level": 2, "deadline": run["deadline"] + DEADLINE_SECONDS}

    def expire(run: Run) -> Run:
        proposal_id = run["proposal_id"]
        elsewhere = decided_elsewhere(yard.proposals[proposal_id])
        if elsewhere is not None:
            return elsewhere
        event = f"{proposal_id}:expired"
        text = f"{proposal_id} expired: nobody decided in 30 minutes. Propose again if it is still needed."
        outbox.send(COORDINATOR, text, event=event)
        line = audit_line(SCHEDULER, "deadline_check", {"proposal_id": proposal_id}, "expired", run["at"])
        audit.write(line, event=event)
        yard.proposals[proposal_id].status = "expired"  # last, after the notice and the line
        return {"outcome": "expired"}

    graph.add_node("wait", node(wait))
    graph.add_node("approved", node(approved))
    graph.add_node("rejected", node(rejected))
    graph.add_node("escalate", node(escalate))
    graph.add_node("expire", node(expire))
    graph.add_edge(START, "wait")
    graph.add_conditional_edges("wait", after_wait, ["approved", "rejected", "escalate", "expire", "wait"])
    graph.add_conditional_edges("escalate", after_escalate, ["wait", END])
    for name in ("approved", "rejected", "expire"):
        graph.add_edge(name, END)
    return graph


def thread(proposal_id: str) -> RunnableConfig:
    """The checkpointer's key for one proposal's run: its thread id is the proposal id. Given."""
    return {"configurable": {"thread_id": proposal_id}}


def start(app: CompiledStateGraph[Run], yard: Yard, outbox: Outbox, proposal_id: str, now: float) -> None:
    """Start a proposal's run: level 1, deadline now + DEADLINE_SECONDS (on the run and on the proposal's
    decide_by), and tell the depot's supervisors. Given."""
    depot = yard.bookings[yard.proposals[proposal_id].booking_id].depot
    outbox.send(DEPOT_SUPERVISORS[depot], f"{proposal_id} at {depot} waits for your decision within 15 minutes.")
    yard.proposals[proposal_id].decide_by = now + DEADLINE_SECONDS  # every way to decide stops counting then
    first: Run = {"proposal_id": proposal_id, "deadline": now + DEADLINE_SECONDS, "level": 1}
    app.invoke(first, thread(proposal_id), durability="sync")


def waiting_at(app: CompiledStateGraph[Run], proposal_id: str) -> Run | None:
    """The run's state when it is paused at "wait", or None. Given."""
    state = app.get_state(thread(proposal_id))
    return state.values if state.next == ("wait",) else None  # type: ignore[return-value]


def stopped_midway(app: CompiledStateGraph[Run], proposal_id: str) -> bool:
    """True when a run stopped between two nodes, for example after a crash in "approved": it has a next node, and
    that node is not "wait". Such a run waits for nobody, so only the deadline check picks it up again. Given."""
    state = app.get_state(thread(proposal_id))
    return bool(state.next) and state.next != ("wait",)


def audited(audit: AuditLog, caller: Caller, arguments: dict[str, Any], now: float, work: Callable[[], Run]) -> Run:
    """Step 2.4's one line per call, for a decision made through answer: "refused" for a Refused, "failed" for
    another error or for a run that finds the proposal already decided, "expired" when the run ends expired,
    otherwise "done". Given."""
    try:
        result = work()
    except Refused:
        audit.write(audit_line(caller, "answer", arguments, "refused", now))
        raise
    except Exception:
        audit.write(audit_line(caller, "answer", arguments, "failed", now))
        raise
    ended = result.get("outcome")
    outcome: Outcome = "expired" if ended == "expired" else "failed" if ended == "already decided" else "done"
    audit.write(audit_line(caller, "answer", arguments, outcome, now))
    return result


def answer(
    app: CompiledStateGraph[Run],
    yard: Yard,
    audit: AuditLog,
    proposal_id: str,
    decision: Literal["approve", "reject"],
    caller: Caller,
    now: float,
) -> Run:
    """A person's decision on a waiting run, at time `now`, inside audited(audit, caller, {"proposal_id": ...,
    "decision": ...}, now, ...). Checks, in order: require_scope "dock:approve"; a named person
    (Refused("A decision needs a named person. Sign in as yourself, not as a program.")); a run paused at "wait"
    (otherwise ToolError("<id> is not waiting for a decision.")); require_depot of the proposal's booking; not the
    same person as the proposer, by subject (Refused("You proposed <id>; another person decides it.")); `now` not
    after the run's deadline (otherwise ToolError("<id> passed its deadline; the deadline check passes it on."));
    require_scope(caller, proposal.needs), which escalate raises to REGIONAL_SCOPE, so after the escalation only the
    regional transport manager decides. Then resume the run with Command(resume={"answer": decision, "decided_by":
    the caller's name, "decider": the caller's subject, "at": now, "level": the run's level that was checked}), with
    durability="sync". If the run was escalated in between, it goes back to "wait" with no outcome: raise
    ToolError("<id> was escalated while you decided; the regional transport manager decides it."). Otherwise return
    the run's final state.
    """

    def work() -> Run:
        require_scope(caller, "dock:approve")
        if not caller.name:
            raise Refused("A decision needs a named person. Sign in as yourself, not as a program.")
        run = waiting_at(app, proposal_id)
        if run is None:
            raise ToolError(f"{proposal_id} is not waiting for a decision.")
        proposal = yard.proposals[proposal_id]
        require_depot(caller, yard.bookings[proposal.booking_id].depot)
        if caller.subject == proposal.proposer:
            raise Refused(f"You proposed {proposal_id}; another person decides it.")
        if now > run["deadline"]:
            raise ToolError(f"{proposal_id} passed its deadline; the deadline check passes it on.")
        require_scope(caller, proposal.needs)
        reply = {"answer": decision, "decided_by": caller.name, "decider": caller.subject, "at": now}
        reply["level"] = run["level"]
        final = cast(Run, app.invoke(Command(resume=reply), thread(proposal_id), durability="sync"))
        if "outcome" not in final:
            raise ToolError(
                f"{proposal_id} was escalated while you decided; the regional transport manager decides it."
            )
        return final

    return audited(audit, caller, {"proposal_id": proposal_id, "decision": decision}, now, work)


def deadline_check(app: CompiledStateGraph[Run], saver: InMemorySaver, now: float) -> list[str]:
    """The check that runs on a schedule, every minute at a customer. For every run in `saver`, in order of
    proposal id:
    - stopped_midway: carry it on from where it stopped, with app.invoke(None, thread(id), durability="sync");
    - paused at "wait" with its deadline at or before `now`: resume it with Command(resume={"answer": "timeout",
      "decided_by": None, "decider": None, "at": now}), with durability="sync".
    Return the ids it carried on or resumed.
    """
    resumed = []
    for proposal_id in sorted({str(c.config["configurable"]["thread_id"]) for c in saver.list(None)}):
        if stopped_midway(app, proposal_id):
            app.invoke(None, thread(proposal_id), durability="sync")
            resumed.append(proposal_id)
            continue
        run = waiting_at(app, proposal_id)
        if run is not None and run["deadline"] <= now:
            timeout = {"answer": "timeout", "decided_by": None, "decider": None, "at": now}
            app.invoke(Command(resume=timeout), thread(proposal_id), durability="sync")
            resumed.append(proposal_id)
    return resumed


if __name__ == "__main__":
    yard, outbox, saver, audit = sample_yard(), Outbox(), InMemorySaver(), AuditLog()
    t0 = 1_800_000_000.0
    propose(yard, "BK-MID-004", 6, "acme-coordinator", at=t0)
    app = build_graph(yard, outbox, audit).compile(checkpointer=saver)
    start(app, yard, outbox, "PR-0001", t0)
    print("At 14 minutes, resumed:", deadline_check(app, saver, t0 + 14 * 60))
    print("At 15 minutes, resumed:", deadline_check(app, saver, t0 + 15 * 60))
    restarted = build_graph(yard, outbox, audit).compile(checkpointer=saver)  # a new process, the same saved runs
    # The regional manager signs in through the supervisors' screen too; emp-0907 is her subject, and her token holds
    # the regional scope that an escalated run needs.
    manager = Caller(
        client_id="acme-ops-screen",
        scopes=["dock:approve", REGIONAL_SCOPE],
        depot="DEP-MID",
        subject="emp-0907",
        name="R. Manager",
    )
    final = answer(restarted, yard, audit, "PR-0001", "approve", manager, t0 + 20 * 60)
    print("The regional manager decides:", final.get("outcome"))
    for to, text in outbox.sent:
        print(f"  to {to}: {text}")
    for line in audit.lines:
        print("  audit:", line)
