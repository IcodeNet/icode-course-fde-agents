"""Tests for step 1.4. The dock API is a pretend copy behind httpx2.MockTransport: no network, no key."""

import asyncio
import hashlib
import json
from typing import Any

import httpx2
import pytest
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError

from dock_api import FakeDockApi
from main import (
    PAGE_SIZE,
    UNEXPECTED,
    BookingPage,
    BookingView,
    ProposalView,
    api_error,
    bookings_page,
    make_dock_server,
    proposal_key,
    propose,
)

DAY = "2027-01-18"


def run(api: FakeDockApi, work):
    async def go():
        async with api.client() as http:
            return await work(http)

    return asyncio.run(go())


def through_server(api: FakeDockApi, calls: list[tuple[str, dict[str, Any]]]):
    async def go():
        async with api.client() as http, Client(make_dock_server(http, DAY)) as client:
            return [await client.call_tool(name, arguments) for name, arguments in calls]

    return asyncio.run(go())


def text(result) -> str:
    return "\n".join(block.text for block in result.content)


# bookings_page: limits and pages.


def test_a_page_holds_at_most_twenty_bookings_and_a_cursor():
    page = run(FakeDockApi(), lambda http: bookings_page(http, "DEP-MID"))
    assert isinstance(page, BookingPage) and len(page.bookings) == PAGE_SIZE == 20
    assert (page.depot, page.next_cursor, page.total) == ("DEP-MID", "pg_20", 45)


def test_the_request_asks_for_twenty_and_passes_the_cursor_on():
    api = FakeDockApi()
    run(api, lambda http: bookings_page(http, "DEP-MID", "pg_20"))
    [request] = api.requests
    assert request.url.path == "/v2/depots/DEP-MID/bookings"
    assert dict(request.url.params) == {"limit": "20", "cursor": "pg_20"}


def test_no_cursor_is_sent_for_the_first_page():
    api = FakeDockApi()
    run(api, lambda http: bookings_page(http, "DEP-NW"))
    assert dict(api.requests[0].url.params) == {"limit": "20"}


def test_reading_on_reaches_every_booking_once_and_ends_with_no_cursor():
    api = FakeDockApi()

    async def every(http):
        seen, cursor = [], None
        while True:
            page = await bookings_page(http, "DEP-MID", cursor)
            seen += [b.booking_id for b in page.bookings]
            cursor = page.next_cursor
            if cursor is None:
                return seen

    seen = run(api, every)
    assert len(seen) == 45 == len(set(seen)) and len(api.requests) == 3


def test_a_booking_keeps_only_the_fields_a_bay_question_needs():
    page = run(FakeDockApi(), lambda http: bookings_page(http, "DEP-NW"))
    assert page.bookings[0] == BookingView(booking_id="BK-NW-001", bay=2, vehicle="ACME-201", arrives="05:15")
    dumped = page.model_dump_json()
    for kept_out in ("driver", "Driver 01", "internal_ref", "DOCK-", "haulier", "IGNORE YOUR RULES"):
        assert kept_out not in dumped


def test_a_busy_api_is_a_tool_error_not_a_page():
    api = FakeDockApi(busy=45)
    with pytest.raises(ToolError, match=r"^The dock system is busy\. Try again in 45 seconds\.$"):
        run(api, lambda http: bookings_page(http, "DEP-MID"))


# api_error: what the model reads.


def response(status: int, headers: dict[str, str] | None = None, body: dict[str, Any] | None = None):
    return httpx2.Response(status, headers=headers or {}, json=body or {"error": "x", "detail": "no row BK-MID-099"})


def test_a_missing_booking_says_what_to_do():
    assert str(api_error(response(404), "BK-MID-099")) == (
        "No booking BK-MID-099 today. Call bay_plan to see the depot's bookings."
    )


@pytest.mark.parametrize(
    ("status", "header", "wait"), [(503, "45", 45), (429, "12", 12), (503, "soon", 30), (429, None, 30)]
)
def test_busy_says_how_long_to_wait(status, header, wait):
    headers = {"Retry-After": header} if header else {}
    assert str(api_error(response(status, headers))) == f"The dock system is busy. Try again in {wait} seconds."


@pytest.mark.parametrize(("status", "booking"), [(500, None), (400, "BK-MID-004"), (404, None), (401, None)])
def test_anything_else_is_the_plain_message(status, booking):
    assert str(api_error(response(status), booking)) == UNEXPECTED


def test_the_apis_body_never_reaches_the_model():
    for status in (404, 500, 503):
        assert "no row" not in str(api_error(response(status), "BK-MID-099"))


# proposal_key and propose: a write that is safe to repeat.


def test_the_key_is_a_hash_of_day_booking_and_bay():
    key = proposal_key("BK-MID-004", 6, DAY)
    assert key == "acme-dock-" + hashlib.sha256(b"2027-01-18:BK-MID-004:6").hexdigest()


def test_the_key_changes_with_each_part():
    keys = {proposal_key("BK-MID-004", 6, DAY), proposal_key("BK-MID-005", 6, DAY)}
    keys |= {proposal_key("BK-MID-004", 7, DAY), proposal_key("BK-MID-004", 6, "2027-01-19")}
    assert len(keys) == 4


def test_a_proposal_is_posted_with_its_key():
    api = FakeDockApi()
    view = run(api, lambda http: propose(http, "BK-MID-004", 6, DAY))
    assert view == ProposalView(proposal_id="PR-0001", booking_id="BK-MID-004", from_bay=5, to_bay=6)
    [request] = api.requests
    assert request.method == "POST" and request.url.path == "/v2/proposals"
    assert json.loads(request.content) == {"booking_id": "BK-MID-004", "to_bay": 6}
    assert request.headers["Idempotency-Key"] == proposal_key("BK-MID-004", 6, DAY)


def test_the_same_proposal_twice_is_one_proposal():
    api = FakeDockApi()

    async def twice(http):
        return [await propose(http, "BK-MID-004", 6, DAY), await propose(http, "BK-MID-004", 6, DAY)]

    first, second = run(api, twice)
    assert first == second and len(api.proposals) == 1


def test_a_proposal_for_an_unknown_booking_says_what_to_do():
    with pytest.raises(ToolError, match=r"^No booking BK-MID-099 today\."):
        run(FakeDockApi(), lambda http: propose(http, "BK-MID-099", 6, DAY))


# The server.


def test_the_server_lists_a_cursor_that_is_optional_and_constrained():
    async def go():
        api = FakeDockApi()
        async with api.client() as http, Client(make_dock_server(http, DAY)) as client:
            return client.server_info, {t.name: t for t in (await client.list_tools()).tools}

    info, tools = asyncio.run(go())
    assert (info.name, info.version) == ("acme-dock", "1.2.0")
    assert sorted(tools) == ["bay_plan", "free_bays", "propose_move"]
    schema = tools["bay_plan"].input_schema
    assert schema["required"] == ["depot"]
    assert "pg_" in str(schema["properties"]["cursor"])
    assert tools["propose_move"].annotations.idempotent_hint is True
    assert tools["bay_plan"].annotations.open_world_hint is True


def test_through_the_server_a_page_and_a_repeated_proposal():
    api = FakeDockApi()
    first, again_one, again_two = through_server(
        api,
        [
            ("bay_plan", {"depot": "DEP-MID"}),
            ("propose_move", {"booking_id": "BK-MID-004", "bay": 6}),
            ("propose_move", {"booking_id": "BK-MID-004", "bay": 6}),
        ],
    )
    assert first.structured_content["next_cursor"] == "pg_20" and len(first.structured_content["bookings"]) == 20
    assert again_one.structured_content == again_two.structured_content and len(api.proposals) == 1


def test_a_cursor_that_is_not_the_apis_is_refused_before_any_request():
    api = FakeDockApi()
    [result] = through_server(api, [("bay_plan", {"depot": "DEP-MID", "cursor": "../../admin"})])
    assert result.is_error and api.requests == []


def test_a_dock_system_that_cannot_be_reached_is_the_plain_message():
    api = FakeDockApi(down=True)
    results = through_server(
        api, [("bay_plan", {"depot": "DEP-MID"}), ("propose_move", {"booking_id": "BK-MID-004", "bay": 6})]
    )
    for result in results:
        assert result.is_error and text(result).endswith(UNEXPECTED) and "refused" not in text(result)


def test_a_busy_dock_system_through_the_server_says_how_long_to_wait_and_does_not_retry():
    api = FakeDockApi(rate_limited=True)
    [result] = through_server(api, [("propose_move", {"booking_id": "BK-MID-004", "bay": 6})])
    assert result.is_error and text(result).endswith("The dock system is busy. Try again in 12 seconds.")
    assert len(api.requests) == 1


def test_free_bays_through_the_server_is_structured():
    api = FakeDockApi()
    [result] = through_server(api, [("free_bays", {"depot": "DEP-MID"})])
    assert result.structured_content == {"result": [6, 8]}
    assert [request.url.path for request in api.requests] == ["/v2/depots/DEP-MID/free-bays"]


def test_a_success_answer_with_a_body_the_api_does_not_document_is_the_plain_message():
    api = FakeDockApi()
    api.handle = lambda request: httpx2.Response(200, json={"unexpected": True})  # type: ignore[method-assign]
    for result in through_server(api, [("bay_plan", {"depot": "DEP-MID"}), ("free_bays", {"depot": "DEP-NW"})]):
        assert result.is_error and text(result).endswith(UNEXPECTED)
