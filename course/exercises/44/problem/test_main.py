"""Tests for step 4.3. The server runs in memory and the person at the client is a callback that the test writes."""

import asyncio
from typing import Any

import mcp.types as types
import pytest
from mcp import Client

from dock import propose, sample_yard
from main import NO_FORM, Confirm, confirmation_message, make_dock_server, signed_in

SUPERVISOR = ("acme-ops-chat-sup-17", "dock:read dock:approve", "DEP-MID", "A. Supervisor")
CHANGE = {"depot": "DEP-MID", "booking_id": "BK-MID-004", "vehicle": "ACME-104", "from_bay": 7, "to_bay": 6}
QUESTION = "Move ACME-104 (BK-MID-004) at DEP-MID from bay 7 to bay 6? Yes moves it now; no rejects it."


def text(result) -> str:
    return "\n".join(block.text for block in result.content)


def person(action: str, content: dict[str, Any] | None = None, seen: list[types.ElicitRequestParams] | None = None):
    async def answer(context: Any, params: types.ElicitRequestParams) -> types.ElicitResult:
        if seen is not None:
            seen.append(params)
        return types.ElicitResult(action=action, content=content)  # type: ignore[arg-type]

    return answer


def confirm(yard, answer=None, who=SUPERVISOR, proposal_id: str = "PR-0001"):
    async def run():
        signed_in(*who)
        async with Client(make_dock_server(yard), mode="legacy", elicitation_callback=answer) as client:
            return await client.call_tool("confirm_move", {"proposal_id": proposal_id})

    return asyncio.run(run())


def waiting_yard():
    yard = sample_yard()
    propose(yard, "BK-MID-004", 6, "acme-coordinator")
    return yard


# confirmation_message


def test_the_question_names_every_fact_of_the_change():
    assert confirmation_message(CHANGE) == QUESTION


def test_the_question_uses_the_change_it_is_given():
    other = {**CHANGE, "vehicle": "ACME-201", "booking_id": "BK-NW-001", "depot": "DEP-NW", "from_bay": 4, "to_bay": 8}
    assert confirmation_message(other) == (
        "Move ACME-201 (BK-NW-001) at DEP-NW from bay 4 to bay 8? Yes moves it now; no rejects it."
    )


# The person answers.


def test_the_person_reads_the_question_and_a_yes_no_form():
    seen: list[types.ElicitRequestParams] = []
    confirm(waiting_yard(), person("accept", {"approve": True}, seen))
    [asked] = seen
    assert asked.message == QUESTION
    assert asked.requested_schema["properties"]["approve"]["type"] == "boolean"
    assert asked.requested_schema["required"] == ["approve"]


def test_yes_moves_the_lorry_and_names_who_said_yes():
    yard = waiting_yard()
    result = confirm(yard, person("accept", {"approve": True}))
    assert result.structured_content == {"proposal_id": "PR-0001", "answer": "approved", "status": "done"}
    assert yard.bookings["BK-MID-004"].bay == 6 and yard.proposals["PR-0001"].decided_by == "A. Supervisor"


def test_no_rejects_and_moves_nothing():
    yard = waiting_yard()
    result = confirm(yard, person("accept", {"approve": False}))
    assert result.structured_content["answer"] == "rejected" and yard.proposals["PR-0001"].status == "rejected"
    assert yard.bookings["BK-MID-004"].bay == 7 and yard.proposals["PR-0001"].decided_by == "A. Supervisor"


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


# Only a person who may decide is asked.


def test_the_agent_is_never_asked_because_it_may_not_decide():
    yard = waiting_yard()
    seen: list[types.ElicitRequestParams] = []
    agent = ("acme-coordinator", "dock:read dock:propose", "DEP-MID", None)
    result = confirm(yard, person("accept", {"approve": True}, seen), who=agent)
    assert result.is_error and "needs the scope dock:approve" in text(result)
    assert seen == [] and yard.bookings["BK-MID-004"].bay == 7


def test_a_supervisor_of_another_depot_is_not_asked():
    yard = waiting_yard()
    seen: list[types.ElicitRequestParams] = []
    north_west = ("acme-ops-chat-sup-21", "dock:read dock:approve", "DEP-NW", "B. Supervisor")
    assert confirm(yard, person("accept", {"approve": True}, seen), who=north_west).is_error
    assert seen == []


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


@pytest.mark.parametrize("action", ["accept", "decline", "cancel"])
def test_every_answer_is_reported_with_the_status_after_it(action):
    yard = waiting_yard()
    content = {"approve": True} if action == "accept" else None
    result = confirm(yard, person(action, content))
    assert result.structured_content["status"] == yard.proposals["PR-0001"].status
