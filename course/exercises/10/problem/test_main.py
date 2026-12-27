"""Tests for step 1.1. The server runs inside the test over a yard made in memory: no network, no key."""

import asyncio
from typing import Any

import pytest
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError

from main import bay_plan, free_bays, make_dock_server, propose_move
from yard import Proposal, sample_yard

FREE_FORM_NAMES = {"query", "sql", "statement", "command", "script", "code"}


def listing() -> dict[str, Any]:
    async def run() -> dict[str, Any]:
        async with Client(make_dock_server(sample_yard())) as client:
            return {tool.name: tool for tool in (await client.list_tools()).tools}

    return asyncio.run(run())


def call(yard, name: str, arguments: dict[str, Any]):
    async def run():
        async with Client(make_dock_server(yard)) as client:
            return await client.call_tool(name, arguments)

    return asyncio.run(run())


def text(result) -> str:
    return "\n".join(block.text for block in result.content)


# The functions behind the tools.


def test_bay_plan_lists_one_depot_by_bay_then_arrival():
    lines = bay_plan(sample_yard(), "DEP-NW").splitlines()
    assert lines[:4] == [
        "BK-NW-005: bay 1, ACME-205, due 07:20",
        "BK-NW-002: bay 2, ACME-202, due 06:20",
        "BK-NW-006: bay 3, ACME-206, due 07:40",
        "BK-NW-001: bay 4, ACME-201, due 06:00",
    ]
    assert len(lines) == 8 and all(line.startswith("BK-NW-") for line in lines)


def test_bay_plan_never_shows_a_drivers_name():
    yard = sample_yard()
    plan = bay_plan(yard, "DEP-MID")
    assert all(booking.driver not in plan for booking in yard.bookings.values())


def test_free_bays_are_the_bays_with_no_booking():
    yard = sample_yard()
    assert free_bays(yard, "DEP-MID") == [6, 8]
    yard.bookings["BK-MID-008"].bay = 6
    assert free_bays(yard, "DEP-MID") == [5, 8]


def test_a_proposal_is_recorded_and_the_booking_does_not_move():
    yard = sample_yard()
    answer = propose_move(yard, "BK-MID-004", 6)
    assert answer == (
        "Proposal PR-0001: move BK-MID-004 from bay 7 to bay 6. A supervisor must approve it; nothing has changed yet."
    )
    assert yard.proposals == [Proposal("PR-0001", "BK-MID-004", 7, 6)]
    assert yard.bookings["BK-MID-004"].bay == 7


def test_proposal_ids_count_up():
    yard = sample_yard()
    propose_move(yard, "BK-MID-004", 6)
    assert propose_move(yard, "BK-NW-004", 8).startswith("Proposal PR-0002: ")


def test_an_unknown_booking_says_what_to_do_next():
    with pytest.raises(ToolError, match=r"^No booking BK-MID-099 today\. Call bay_plan to see the depot's bookings\.$"):
        propose_move(sample_yard(), "BK-MID-099", 6)


def test_a_move_to_the_same_bay_is_refused_and_nothing_is_recorded():
    yard = sample_yard()
    with pytest.raises(ToolError, match=r"^BK-MID-004 is already at bay 7\. Choose another bay\.$"):
        propose_move(yard, "BK-MID-004", 7)
    assert yard.proposals == []


# The server's listing: what every client, and every model, sees.


def test_the_server_offers_exactly_three_narrow_tools():
    assert sorted(listing()) == ["bay_plan", "free_bays", "propose_move"]


def test_no_tool_takes_free_form_input():
    for tool in listing().values():
        assert not FREE_FORM_NAMES & set(tool.input_schema["properties"]), tool.name


def test_a_depot_is_one_of_two_values_in_the_schema():
    for name in ("bay_plan", "free_bays"):
        depot = listing()[name].input_schema["properties"]["depot"]
        assert depot["enum"] == ["DEP-MID", "DEP-NW"] and "Midlands" in depot["description"]


def test_a_booking_id_and_a_bay_are_constrained_in_the_schema():
    properties = listing()["propose_move"].input_schema["properties"]
    assert properties["booking_id"]["pattern"] == r"^BK-(MID|NW)-\d{3}$"
    assert (properties["bay"]["minimum"], properties["bay"]["maximum"]) == (1, 8)
    assert listing()["propose_move"].input_schema["required"] == ["booking_id", "bay"]


def test_read_tools_say_they_are_read_only():
    for name in ("bay_plan", "free_bays"):
        hints = listing()[name].annotations
        assert hints.read_only_hint is True and hints.destructive_hint is False and hints.idempotent_hint is True
        assert hints.open_world_hint is False


def test_the_draft_tool_says_it_changes_something_and_destroys_nothing():
    hints = listing()["propose_move"].annotations
    assert hints.read_only_hint is False and hints.destructive_hint is False and hints.idempotent_hint is False
    assert hints.open_world_hint is False


def test_descriptions_steer_the_model():
    tools = listing()
    assert "one depot" in tools["bay_plan"].description and "one depot" in tools["free_bays"].description
    propose = tools["propose_move"].description
    assert propose.startswith("Propose") and "a supervisor" in propose and "changes nothing" in propose
    assert all("\n" not in tool.description for tool in tools.values())


def test_the_server_is_named_and_versioned():
    async def run():
        async with Client(make_dock_server(sample_yard())) as client:
            return client.server_info

    info = asyncio.run(run())
    assert (info.name, info.version) == ("acme-dock", "0.1.0")


# Through the protocol.


def test_bay_plan_through_the_server_answers_for_one_depot():
    result = call(sample_yard(), "bay_plan", {"depot": "DEP-MID"})
    assert not result.is_error and "BK-MID-005: bay 1" in text(result) and "DEP-NW" not in text(result)


def test_a_depot_that_does_not_exist_is_refused_before_our_code_runs():
    result = call(sample_yard(), "bay_plan", {"depot": "DEP-SOUTH"})
    assert result.is_error


@pytest.mark.parametrize(
    "arguments",
    [
        {"booking_id": "BK-MID-4", "bay": 6},
        {"booking_id": "DELETE FROM bookings", "bay": 6},
        {"booking_id": "BK-MID-004", "bay": 9},
    ],
)
def test_arguments_that_break_the_schema_change_nothing(arguments):
    yard = sample_yard()
    assert call(yard, "propose_move", arguments).is_error
    assert yard.proposals == []


def test_free_bays_through_the_server_is_structured():
    assert call(sample_yard(), "free_bays", {"depot": "DEP-NW"}).structured_content == {"result": [6, 8]}


def test_a_proposal_through_the_server_changes_no_booking():
    yard = sample_yard()
    result = call(yard, "propose_move", {"booking_id": "BK-NW-004", "bay": 6})
    assert not result.is_error and text(result).startswith("Proposal PR-0001: move BK-NW-004 from bay 7 to bay 6.")
    assert yard.bookings["BK-NW-004"].bay == 7 and len(yard.proposals) == 1


def test_a_tool_error_reaches_the_model_with_its_message():
    result = call(sample_yard(), "propose_move", {"booking_id": "BK-MID-099", "bay": 6})
    assert result.is_error and text(result).endswith("Call bay_plan to see the depot's bookings.")
