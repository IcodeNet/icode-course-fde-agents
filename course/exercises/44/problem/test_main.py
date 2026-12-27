"""Tests for step 4.3. The server runs in memory and the person at the client is a callback that the test writes.

The client speaks the newest protocol, 2026-07-28, unless a test says mode="legacy" (the 2025-11-25 way)."""

import asyncio
from typing import Any

import mcp.types as types
import pytest
from mcp import Client
from mcp.server.elicitation import AcceptedElicitation, CancelledElicitation, DeclinedElicitation

from audit import AuditLog
from dock import propose, sample_yard
from main import NO_FORM, PROPOSAL_TTL_SECONDS, Confirm, confirmation_message, make_dock_server, outcome_of, signed_in

T0 = 1_800_000_000.0
# acme-ops-chat is the supervisors' chat client, one program for every supervisor; emp-2214 is A. Supervisor's id.
SUPERVISOR = ("acme-ops-chat", "dock:read dock:approve", "DEP-MID", "emp-2214", "A. Supervisor")
CHANGE = {
    "depot": "DEP-MID",
    "booking_id": "BK-MID-004",
    "vehicle": "ACME-104",
    "from_bay": 7,
    "to_bay": 6,
    "booking_version": 1,
}
QUESTION = "Move ACME-104 (BK-MID-004) at DEP-MID from bay 7 to bay 6? Yes moves it now; no rejects it."


def text(result) -> str:
    return "\n".join(block.text for block in result.content)


def person(action: str, content: dict[str, Any] | None = None, seen: list[types.ElicitRequestParams] | None = None):
    async def answer(context: Any, params: types.ElicitRequestParams) -> types.ElicitResult:
        if seen is not None:
            seen.append(params)
        return types.ElicitResult(action=action, content=content)  # type: ignore[arg-type]

    return answer


def confirm(yard, answer=None, who=SUPERVISOR, proposal_id: str = "PR-0001", audit=None, now=T0 + 60, mode=None):
    async def run():
        signed_in(*who)
        server = make_dock_server(yard, audit or AuditLog(), now=lambda: now)
        options: dict[str, Any] = {"mode": mode} if mode else {}
        async with Client(server, elicitation_callback=answer, **options) as client:
            return await client.call_tool("confirm_move", {"proposal_id": proposal_id})

    return asyncio.run(run())


def waiting_yard(proposer: str = "acme-coordinator"):
    yard = sample_yard()
    propose(yard, "BK-MID-004", 6, "acme-coordinator", proposer, at=T0)
    return yard


# confirmation_message


def test_the_question_names_every_fact_of_the_change():
    assert confirmation_message(CHANGE) == QUESTION


def test_the_question_uses_the_change_it_is_given():
    other = {**CHANGE, "vehicle": "ACME-201", "booking_id": "BK-NW-001", "depot": "DEP-NW", "from_bay": 4, "to_bay": 8}
    assert confirmation_message(other) == (
        "Move ACME-201 (BK-NW-001) at DEP-NW from bay 4 to bay 8? Yes moves it now; no rejects it."
    )


# outcome_of


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (AcceptedElicitation(data=Confirm(approve=True)), "approved"),
        (AcceptedElicitation(data=Confirm(approve=False)), "rejected"),
        (DeclinedElicitation(), "rejected"),
        (CancelledElicitation(), "unanswered"),
    ],
)
def test_each_answer_has_one_meaning(answer, expected):
    assert outcome_of(answer) == expected


# The person answers.


def test_the_person_reads_the_question_and_a_yes_no_form():
    seen: list[types.ElicitRequestParams] = []
    confirm(waiting_yard(), person("accept", {"approve": True}, seen))
    [asked] = seen
    assert asked.message == QUESTION
    assert asked.requested_schema["properties"]["approve"]["type"] == "boolean"
    assert asked.requested_schema["required"] == ["approve"]


def test_yes_moves_the_lorry_and_records_who_said_yes_and_when():
    yard = waiting_yard()
    result = confirm(yard, person("accept", {"approve": True}))
    assert result.structured_content == {"proposal_id": "PR-0001", "answer": "approved", "status": "done"}
    proposal = yard.proposals["PR-0001"]
    assert yard.bookings["BK-MID-004"].bay == 6
    assert (proposal.decided_by, proposal.decider, proposal.decided_at) == ("A. Supervisor", "emp-2214", T0 + 60)


def test_the_older_protocol_asks_the_same_question_with_the_same_result():
    yard = waiting_yard()
    seen: list[types.ElicitRequestParams] = []
    result = confirm(yard, person("accept", {"approve": True}, seen), mode="legacy")
    assert result.structured_content["status"] == "done" and [p.message for p in seen] == [QUESTION]


def test_no_rejects_and_moves_nothing():
    yard = waiting_yard()
    result = confirm(yard, person("accept", {"approve": False}))
    assert result.structured_content["answer"] == "rejected" and yard.proposals["PR-0001"].status == "rejected"
    assert yard.bookings["BK-MID-004"].bay == 7 and yard.proposals["PR-0001"].decider == "emp-2214"


def test_declining_the_form_rejects():
    yard = waiting_yard()
    assert confirm(yard, person("decline")).structured_content["answer"] == "rejected"
    assert yard.bookings["BK-MID-004"].bay == 7


def test_closing_the_form_leaves_the_proposal_waiting():
    yard = waiting_yard()
    result = confirm(yard, person("cancel"))
    assert result.structured_content == {"proposal_id": "PR-0001", "answer": "unanswered", "status": "waiting"}
    assert yard.proposals["PR-0001"].decided_by is None and yard.bookings["BK-MID-004"].bay == 7


def test_a_client_that_cannot_ask_gets_told_where_to_decide_and_nothing_moves():
    yard = waiting_yard()
    try:
        result = confirm(yard, None)
    except BaseException as error:  # asking a client that cannot answer fails the whole call
        pytest.fail(f"the server asked a client that cannot show a form: {type(error).__name__}")
    assert result.is_error and text(result).endswith(NO_FORM)
    assert yard.proposals["PR-0001"].status == "waiting"


def test_an_answer_that_breaks_the_form_moves_nothing():
    yard = waiting_yard()
    result = confirm(yard, person("accept", {"approve": "sure, move everything"}))
    assert yard.bookings["BK-MID-004"].bay == 7
    assert result.is_error or result.structured_content["answer"] != "approved"


# The world moves while the form is open: the body checks again after the answer.


def test_a_bay_taken_while_the_form_is_open_expires_the_proposal():
    yard = waiting_yard()

    async def taken_meanwhile(context: Any, params: types.ElicitRequestParams) -> types.ElicitResult:
        yard.bookings["BK-MID-001"].bay = 6  # another move lands in bay 6 while the supervisor reads
        return types.ElicitResult(action="accept", content={"approve": True})

    result = confirm(yard, taken_meanwhile)
    assert result.is_error and text(result).endswith("Bay 6 at DEP-MID is no longer free. Propose again.")
    assert yard.proposals["PR-0001"].status == "expired" and yard.bookings["BK-MID-004"].bay == 7


@pytest.mark.parametrize("mode", [None, "legacy"])
def test_a_proposal_decided_elsewhere_while_the_form_is_open_is_not_carried_out(mode):
    yard = waiting_yard()

    async def decided_meanwhile(context: Any, params: types.ElicitRequestParams) -> types.ElicitResult:
        yard.proposals["PR-0001"].status = "rejected"  # another supervisor rejects it on the screen meanwhile
        return types.ElicitResult(action="accept", content={"approve": True})

    result = confirm(yard, decided_meanwhile, mode=mode)
    assert result.is_error and "already rejected" in text(result)
    assert yard.proposals["PR-0001"].status == "rejected" and yard.bookings["BK-MID-004"].bay == 7


def test_a_yes_after_the_proposal_is_an_hour_old_expires_it():
    yard = waiting_yard()
    result = confirm(yard, person("accept", {"approve": True}), now=T0 + PROPOSAL_TTL_SECONDS + 1)
    assert result.is_error and "has expired" in text(result)
    assert yard.proposals["PR-0001"].status == "expired" and yard.bookings["BK-MID-004"].bay == 7


@pytest.mark.parametrize("mode", [None, "legacy"])
def test_two_answered_calls_at_once_move_the_lorry_once(mode):
    yard, audit = waiting_yard(), AuditLog()
    both_asked = asyncio.Event()
    asked: list[str] = []

    async def supervisor(context: Any, params: types.ElicitRequestParams) -> types.ElicitResult:
        asked.append(params.message)
        if len(asked) == 2:
            both_asked.set()
        await asyncio.wait_for(both_asked.wait(), timeout=5)  # both forms are open before either answer arrives
        return types.ElicitResult(action="accept", content={"approve": True})

    async def run():
        signed_in(*SUPERVISOR)
        server = make_dock_server(yard, audit, now=lambda: T0 + 60)
        options: dict[str, Any] = {"mode": mode} if mode else {}
        async with Client(server, elicitation_callback=supervisor, **options) as client:
            call = {"proposal_id": "PR-0001"}
            return await asyncio.gather(client.call_tool("confirm_move", call), client.call_tool("confirm_move", call))

    results = asyncio.run(run())
    assert len(asked) == 2
    assert sorted(r.is_error for r in results) == [False, True]
    assert yard.bookings["BK-MID-004"].version == 2 and yard.proposals["PR-0001"].status == "done"
    assert sorted(line["outcome"] for line in audit.lines) == ["done", "failed"]


# Only a person who may decide is asked.


def test_the_agent_is_never_asked_because_it_may_not_decide():
    yard = waiting_yard()
    seen: list[types.ElicitRequestParams] = []
    agent = ("acme-coordinator", "dock:read dock:propose", "DEP-MID", "acme-coordinator", None)
    result = confirm(yard, person("accept", {"approve": True}, seen), who=agent)
    assert result.is_error and "needs the scope dock:approve" in text(result)
    assert seen == [] and yard.bookings["BK-MID-004"].bay == 7


def test_a_supervisor_of_another_depot_is_not_asked():
    yard = waiting_yard()
    seen: list[types.ElicitRequestParams] = []
    north_west = ("acme-ops-chat", "dock:read dock:approve", "DEP-NW", "emp-3051", "B. Supervisor")
    assert confirm(yard, person("accept", {"approve": True}, seen), who=north_west).is_error
    assert seen == []


def test_the_person_who_proposed_is_not_asked_whatever_program_they_use():
    yard = waiting_yard(proposer="emp-2214")
    seen: list[types.ElicitRequestParams] = []
    result = confirm(yard, person("accept", {"approve": True}, seen))
    assert result.is_error and "another person decides it" in text(result) and seen == []


def test_a_decided_proposal_is_not_asked_again():
    yard = waiting_yard()
    confirm(yard, person("accept", {"approve": True}))
    seen: list[types.ElicitRequestParams] = []
    again = confirm(yard, person("accept", {"approve": True}, seen))
    assert again.is_error and "already done" in text(again) and seen == []
    assert yard.bookings["BK-MID-004"].version == 2


def test_the_form_is_one_plain_value():
    schema = Confirm.model_json_schema()
    assert list(schema["properties"]) == ["approve"] and schema["properties"]["approve"]["type"] == "boolean"


def test_the_answer_is_not_an_argument_the_model_can_fill():
    async def run():
        signed_in(*SUPERVISOR)
        async with Client(make_dock_server(waiting_yard(), AuditLog())) as client:
            return (await client.list_tools()).tools

    [tool] = asyncio.run(run())
    assert list(tool.input_schema["properties"]) == ["proposal_id"]


@pytest.mark.parametrize("action", ["accept", "decline", "cancel"])
def test_every_answer_is_reported_with_the_status_after_it(action):
    yard = waiting_yard()
    content = {"approve": True} if action == "accept" else None
    result = confirm(yard, person(action, content))
    assert result.structured_content["status"] == yard.proposals["PR-0001"].status


# The audit trail.


def test_a_refusal_before_the_form_and_a_decision_after_it_each_write_one_line():
    yard, audit = waiting_yard(), AuditLog()
    agent = ("acme-coordinator", "dock:read dock:propose", "DEP-MID", "acme-coordinator", None)
    confirm(yard, person("accept", {"approve": True}), who=agent, audit=audit)
    confirm(yard, None, audit=audit)
    confirm(yard, person("accept", {"approve": True}), audit=audit)
    assert [(line["subject"], line["outcome"]) for line in audit.lines] == [
        ("acme-coordinator", "refused"),
        ("emp-2214", "failed"),
        ("emp-2214", "done"),
    ]


# The proposal's own rule: who may decide and until when (step 4.4 sets it).


def test_after_an_escalation_a_depot_supervisor_is_not_asked():
    yard = waiting_yard()
    yard.proposals["PR-0001"].needs = "dock:approve-regional"
    seen: list[types.ElicitRequestParams] = []
    result = confirm(yard, person("accept", {"approve": True}, seen))
    assert result.is_error and "needs the scope dock:approve-regional" in text(result) and seen == []
    regional = ("acme-ops-chat", "dock:approve dock:approve-regional", "DEP-MID", "emp-0907", "R. Manager")
    assert confirm(yard, person("accept", {"approve": True}), who=regional).structured_content["status"] == "done"


def test_a_yes_after_the_proposals_deadline_does_not_count():
    yard = waiting_yard()
    yard.proposals["PR-0001"].decide_by = T0 + 30

    async def late(context: Any, params: types.ElicitRequestParams) -> types.ElicitResult:
        return types.ElicitResult(action="accept", content={"approve": True})

    result = confirm(yard, late, now=T0 + 60)
    assert result.is_error and text(result).endswith("PR-0001 passed its deadline; the deadline check passes it on.")
    assert yard.bookings["BK-MID-004"].bay == 7
