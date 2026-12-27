"""Tests for step 1.2. The server runs inside the test over a yard made in memory: no network, no key."""

import asyncio
from typing import Any

import pydantic
import pytest
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError

from main import UNEXPECTED, BayPlan, BookingView, ProposalView, make_dock_server, plan_for, to_tool_error
from yard import DATABASE_URL, BookingNotFound, DepotClosed, YardUnavailable, sample_yard

PASSWORD = "acme-demo-not-a-real-password"


def call(yard, name: str, arguments: dict[str, Any]):
    async def run():
        async with Client(make_dock_server(yard)) as client:
            return await client.call_tool(name, arguments)

    return asyncio.run(run())


def tools() -> dict[str, Any]:
    async def run():
        async with Client(make_dock_server(sample_yard())) as client:
            return {tool.name: tool for tool in (await client.list_tools()).tools}

    return asyncio.run(run())


def text(result) -> str:
    return "\n".join(block.text for block in result.content)


# plan_for: one depot's plan, as data.


def test_the_plan_holds_one_depot_in_the_yards_order_and_its_free_bays():
    plan = plan_for(sample_yard(), "DEP-NW")
    assert plan.depot == "DEP-NW" and plan.free_bays == [6, 8]
    assert [b.booking_id for b in plan.bookings[:3]] == ["BK-NW-005", "BK-NW-002", "BK-NW-006"]
    assert plan.bookings[0] == BookingView(booking_id="BK-NW-005", bay=1, vehicle="ACME-205", arrives="07:20")
    assert len(plan.bookings) == 8


def test_free_bays_through_the_server_is_structured_and_follows_the_plan():
    yard = sample_yard()
    result = call(yard, "free_bays", {"depot": "DEP-NW"})
    assert not result.is_error and result.structured_content == {"result": [6, 8]}
    yard.closed["DEP-NW"] = "05:00"
    closed = call(yard, "free_bays", {"depot": "DEP-NW"})
    assert closed.is_error and text(closed).endswith("DEP-NW is closed until 05:00. Ask again after 05:00.")


def test_a_booking_view_refuses_a_field_it_does_not_have():
    with pytest.raises(pydantic.ValidationError):
        BookingView(booking_id="BK-MID-001", bay=4, vehicle="ACME-101", arrives="06:00", driver="J. Okafor")


def test_the_plan_has_no_driver_anywhere():
    yard = sample_yard()
    dumped = plan_for(yard, "DEP-MID").model_dump_json()
    assert "driver" not in dumped and all(b.driver not in dumped for b in yard.bookings.values())


def test_the_plan_lets_the_yards_errors_through_for_the_tool_to_turn():
    yard = sample_yard()
    yard.closed["DEP-MID"] = "05:00"
    with pytest.raises(DepotClosed):
        plan_for(yard, "DEP-MID")


# to_tool_error: what the model sees.


def test_a_missing_booking_says_what_to_do_next():
    error = to_tool_error(BookingNotFound("BK-MID-099"))
    assert isinstance(error, ToolError)
    assert str(error) == "No booking BK-MID-099 today. Call bay_plan to see the depot's bookings."


def test_a_closed_depot_says_when_to_ask_again():
    assert str(to_tool_error(DepotClosed("DEP-NW", "05:00"))) == "DEP-NW is closed until 05:00. Ask again after 05:00."


@pytest.mark.parametrize("error", [YardUnavailable(), RuntimeError("disk full on yard-db"), KeyError("bay")])
def test_any_other_failure_is_the_same_plain_message(error):
    assert str(to_tool_error(error)) == UNEXPECTED


def test_no_message_carries_the_yards_own_words():
    for error in (BookingNotFound("BK-MID-099"), DepotClosed("DEP-NW", "05:00"), YardUnavailable()):
        message = str(to_tool_error(error))
        assert str(error) not in message and "SELECT" not in message and "row 17" not in message
        assert PASSWORD not in message and DATABASE_URL not in message


# The server: structured results with an output schema.


def test_bay_plan_has_the_plans_output_schema():
    schema = tools()["bay_plan"].output_schema or {}
    assert schema.get("title") == "BayPlan" and set(schema["properties"]) == {"depot", "bookings", "free_bays"}
    assert "driver" not in str(schema)


def test_propose_move_has_the_proposals_output_schema():
    schema = tools()["propose_move"].output_schema or {}
    assert schema.get("title") == "ProposalView"
    assert set(schema["properties"]) == {"proposal_id", "booking_id", "from_bay", "to_bay", "status"}


def test_the_server_offers_three_tools_and_says_it_is_version_1_1():
    async def run():
        async with Client(make_dock_server(sample_yard())) as client:
            return client.server_info, sorted(t.name for t in (await client.list_tools()).tools)

    info, names = asyncio.run(run())
    assert (info.name, info.version, names) == ("acme-dock", "1.1.0", ["bay_plan", "free_bays", "propose_move"])


def test_annotations_keep_their_tiers():
    listed = tools()
    assert listed["bay_plan"].annotations.read_only_hint is True
    assert listed["propose_move"].annotations.read_only_hint is False
    assert listed["propose_move"].annotations.destructive_hint is False


def test_a_plan_through_the_server_is_structured_data():
    result = call(sample_yard(), "bay_plan", {"depot": "DEP-MID"})
    assert not result.is_error
    assert set(result.structured_content or {}) == {"depot", "bookings", "free_bays"}
    assert BayPlan.model_validate(result.structured_content) == plan_for(sample_yard(), "DEP-MID")


def test_a_proposal_through_the_server_is_structured_and_moves_nothing():
    yard = sample_yard()
    result = call(yard, "propose_move", {"booking_id": "BK-MID-004", "bay": 6})
    assert ProposalView.model_validate(result.structured_content) == ProposalView(
        proposal_id="PR-0001", booking_id="BK-MID-004", from_bay=7, to_bay=6
    )
    assert yard.bookings["BK-MID-004"].bay == 7


def test_a_closed_depot_reaches_the_model_as_a_helpful_error():
    yard = sample_yard()
    yard.closed["DEP-NW"] = "05:00"
    result = call(yard, "bay_plan", {"depot": "DEP-NW"})
    assert result.is_error and text(result).endswith("DEP-NW is closed until 05:00. Ask again after 05:00.")


def test_an_unknown_booking_reaches_the_model_as_a_helpful_error():
    result = call(sample_yard(), "propose_move", {"booking_id": "BK-NW-099", "bay": 6})
    assert result.is_error and text(result).endswith("Call bay_plan to see the depot's bookings.")


def test_the_same_bay_is_refused_with_its_own_message():
    yard = sample_yard()
    result = call(yard, "propose_move", {"booking_id": "BK-MID-004", "bay": 7})
    assert result.is_error and text(result).endswith("BK-MID-004 is already at bay 7. Choose another bay.")
    assert yard.proposals == []


@pytest.mark.parametrize(
    ("name", "arguments"),
    [("bay_plan", {"depot": "DEP-MID"}), ("propose_move", {"booking_id": "BK-MID-004", "bay": 6})],
)
def test_an_offline_yard_says_what_to_do_and_shows_nothing_internal(name, arguments):
    yard = sample_yard()
    yard.offline = True
    result = call(yard, name, arguments)
    assert result.is_error and text(result).endswith(UNEXPECTED)
    assert PASSWORD not in text(result) and "postgresql" not in text(result)
