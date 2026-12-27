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
from dock import Booking, Proposal, Yard, propose, sample_yard

DEADLINE_SECONDS = 15 * 60  # the depot supervisor has 15 minutes, then the regional transport manager has 15 more
DEPOT_SUPERVISORS = {
    "DEP-MID": "supervisors@dep-mid.acme-freight.example",
    "DEP-NW": "supervisors@dep-nw.acme-freight.example",
}
REGIONAL_MANAGER = "regional-transport@acme-freight.example"
COORDINATOR = "coordinator@acme-freight.example"

Answer = Literal["approve", "reject", "timeout"]


class Run(TypedDict, total=False):
    """The state of one proposal's run, saved by the checkpointer at every pause."""

    proposal_id: str
    deadline: float  # seconds since 1 January 1970
    level: int  # 1: the depot's supervisors; 2: the regional transport manager
    answer: Answer
    decided_by: str | None
    outcome: Literal["done", "rejected", "expired"]


@dataclass
class Outbox:
    """Where notifications go. At a customer, their email or chat; here, a list of (to, text). Given."""

    sent: list[tuple[str, str]] = field(default_factory=list)

    def send(self, to: str, text: str) -> None:
        self.sent.append((to, text))


def node(action: Callable[[Run], Run]) -> Any:
    """A node's function, as add_node takes it. LangGraph 1.3.6's type hints for add_node do not accept a plain
    function under mypy --strict, so this passes it through unchanged. Given."""
    return action


def carry_out(yard: Yard, proposal: Proposal) -> Booking:
    """Step 4.1's move. Given."""
    booking = yard.bookings[proposal.booking_id]
    booking.bay = proposal.to_bay
    booking.version += 1
    proposal.status = "done"
    return booking


def build_graph(yard: Yard, outbox: Outbox) -> StateGraph[Run]:
    """The graph of one proposal's run, uncompiled. Nodes and edges:

    Add each node with graph.add_node(name, node(function)).

    - "wait": interrupt({"proposal_id": ..., "deadline": ..., "level": ...}); the value it resumes with is
      {"answer": Answer, "decided_by": str | None}, which the node returns into the state.
    - After "wait": "approve" goes to "approved", "reject" to "rejected", "timeout" at level 1 to "escalate", and
      "timeout" at level 2 to "expire".
    - "approved": carry_out the proposal; outcome "done"; then END.
    - "rejected": the proposal's status "rejected" and decided_by; outcome "rejected"; then END.
    - "escalate": send REGIONAL_MANAGER "<id> at <depot> waits for a decision: nobody decided in 15 minutes.",
      set level 2 and deadline + DEADLINE_SECONDS; then back to "wait".
    - "expire": the proposal's status "expired"; send COORDINATOR "<id> expired: nobody decided in 30 minutes.
      Propose again if it is still needed."; outcome "expired"; then END.
    START goes to "wait".
    """
    graph: StateGraph[Run] = StateGraph(Run)

    def depot_of(run: Run) -> str:
        return yard.bookings[yard.proposals[run["proposal_id"]].booking_id].depot

    def wait(run: Run) -> Run:
        reply = interrupt({"proposal_id": run["proposal_id"], "deadline": run["deadline"], "level": run["level"]})
        return {"answer": reply["answer"], "decided_by": reply.get("decided_by")}

    def after_wait(run: Run) -> str:
        if run["answer"] == "timeout":
            return "escalate" if run["level"] == 1 else "expire"
        return "approved" if run["answer"] == "approve" else "rejected"

    def approved(run: Run) -> Run:
        proposal = yard.proposals[run["proposal_id"]]
        proposal.decided_by = run.get("decided_by")
        carry_out(yard, proposal)
        return {"outcome": "done"}

    def rejected(run: Run) -> Run:
        proposal = yard.proposals[run["proposal_id"]]
        proposal.status = "rejected"
        proposal.decided_by = run.get("decided_by")
        return {"outcome": "rejected"}

    def escalate(run: Run) -> Run:
        text = f"{run['proposal_id']} at {depot_of(run)} waits for a decision: nobody decided in 15 minutes."
        outbox.send(REGIONAL_MANAGER, text)
        return {"level": 2, "deadline": run["deadline"] + DEADLINE_SECONDS}

    def expire(run: Run) -> Run:
        yard.proposals[run["proposal_id"]].status = "expired"
        outbox.send(
            COORDINATOR,
            f"{run['proposal_id']} expired: nobody decided in 30 minutes. Propose again if it is still needed.",
        )
        return {"outcome": "expired"}

    graph.add_node("wait", node(wait))
    graph.add_node("approved", node(approved))
    graph.add_node("rejected", node(rejected))
    graph.add_node("escalate", node(escalate))
    graph.add_node("expire", node(expire))
    graph.add_edge(START, "wait")
    graph.add_conditional_edges("wait", after_wait, ["approved", "rejected", "escalate", "expire"])
    graph.add_edge("escalate", "wait")
    for name in ("approved", "rejected", "expire"):
        graph.add_edge(name, END)
    return graph


def thread(proposal_id: str) -> RunnableConfig:
    """The checkpointer's key for one proposal's run: its thread id is the proposal id. Given."""
    return {"configurable": {"thread_id": proposal_id}}


def start(app: CompiledStateGraph[Run], yard: Yard, outbox: Outbox, proposal_id: str, now: float) -> None:
    """Start a proposal's run: level 1, deadline now + DEADLINE_SECONDS, and tell the depot's supervisors. Given."""
    depot = yard.bookings[yard.proposals[proposal_id].booking_id].depot
    outbox.send(DEPOT_SUPERVISORS[depot], f"{proposal_id} at {depot} waits for your decision within 15 minutes.")
    app.invoke({"proposal_id": proposal_id, "deadline": now + DEADLINE_SECONDS, "level": 1}, thread(proposal_id))


def waiting_at(app: CompiledStateGraph[Run], proposal_id: str) -> Run | None:
    """The run's state when it is paused at "wait", or None. Given."""
    state = app.get_state(thread(proposal_id))
    return state.values if state.next == ("wait",) else None  # type: ignore[return-value]


def answer(
    app: CompiledStateGraph[Run], yard: Yard, proposal_id: str, decision: Literal["approve", "reject"], caller: Caller
) -> Run:
    """A person's decision on a waiting run. Checks, in order: require_scope "dock:approve"; a named person
    (Refused("A decision needs a named person. Sign in as yourself, not as a program.")); a run paused at "wait"
    (otherwise ToolError("<id> is not waiting for a decision.")); require_depot of the proposal's booking; not the
    proposer (Refused("You proposed <id>; another person decides it.")). Then resume the run with
    Command(resume={"answer": decision, "decided_by": the caller's name}) and return the run's final state.
    """
    require_scope(caller, "dock:approve")
    if not caller.name:
        raise Refused("A decision needs a named person. Sign in as yourself, not as a program.")
    if waiting_at(app, proposal_id) is None:
        raise ToolError(f"{proposal_id} is not waiting for a decision.")
    proposal = yard.proposals[proposal_id]
    require_depot(caller, yard.bookings[proposal.booking_id].depot)
    if caller.client_id == proposal.proposed_by:
        raise Refused(f"You proposed {proposal_id}; another person decides it.")
    result: Run = cast(
        Run, app.invoke(Command(resume={"answer": decision, "decided_by": caller.name}), thread(proposal_id))
    )
    return result


def deadline_check(app: CompiledStateGraph[Run], saver: InMemorySaver, now: float) -> list[str]:
    """The check that runs on a schedule, every minute at a customer. For every run in `saver` that is paused at
    "wait" with its deadline at or before `now`, in order of proposal id, resume it with
    Command(resume={"answer": "timeout", "decided_by": None}). Return the ids it resumed.
    """
    resumed = []
    for proposal_id in sorted({str(c.config["configurable"]["thread_id"]) for c in saver.list(None)}):
        run = waiting_at(app, proposal_id)
        if run is not None and run["deadline"] <= now:
            app.invoke(Command(resume={"answer": "timeout", "decided_by": None}), thread(proposal_id))
            resumed.append(proposal_id)
    return resumed


if __name__ == "__main__":
    yard, outbox, saver = sample_yard(), Outbox(), InMemorySaver()
    t0 = 1_800_000_000.0
    propose(yard, "BK-MID-004", 6, "acme-coordinator", at=t0)
    app = build_graph(yard, outbox).compile(checkpointer=saver)
    start(app, yard, outbox, "PR-0001", t0)
    print("At 14 minutes, resumed:", deadline_check(app, saver, t0 + 14 * 60))
    print("At 15 minutes, resumed:", deadline_check(app, saver, t0 + 15 * 60))
    restarted = build_graph(yard, outbox).compile(checkpointer=saver)  # a new process, the same saved runs
    manager = Caller(client_id="acme-regional-7", scopes=["dock:approve"], depot="DEP-MID", name="R. Manager")
    print("The regional manager decides:", answer(restarted, yard, "PR-0001", "approve", manager).get("outcome"))
    for to, text in outbox.sent:
        print(f"  to {to}: {text}")
