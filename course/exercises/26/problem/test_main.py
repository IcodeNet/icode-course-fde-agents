"""Tests for step 2.4. Tokens are signed in memory, the HTTP app runs in-process, and the clock is moved by hand."""

import asyncio
from typing import Any

import pytest
from mcp import Client
from mcp.server.auth.middleware.auth_context import auth_context_var

from dock import Booking, Yard, sample_yard
from identity import issue
from main import (
    CALLS_PER_MINUTE,
    LOGGED_ARGUMENTS,
    WINDOW_SECONDS,
    AuditLog,
    Clock,
    allow,
    audit_line,
    make_dock_server,
)
from signin import http_app, mcp_client, serving

START = 1_800_000_000.0  # 2027-01-15T08:00:00+00:00


class HandClock(Clock):
    def __init__(self, at: float = START) -> None:
        self.at = at
        super().__init__(now=lambda: self.at)


def text(result) -> str:
    return "\n".join(block.text for block in result.content)


def run_calls(token: str, calls: list[tuple[str, dict[str, Any]]], clock: Clock | None = None, yard=None):
    audit = AuditLog()
    server = make_dock_server(yard or sample_yard(), audit, clock or HandClock())

    async def run():
        async with serving(http_app(server)) as transport:
            async with mcp_client(transport, token) as client:
                return [await client.call_tool(name, arguments) for name, arguments in calls]

    return asyncio.run(run()), audit.lines


# audit_line


def test_an_audit_line_has_exactly_its_five_keys():
    line = audit_line("acme-coordinator", "propose_move", {"booking_id": "BK-MID-004", "bay": 6}, "done", START)
    assert line == {
        "at": "2027-01-15T08:00:00+00:00",
        "client_id": "acme-coordinator",
        "tool": "propose_move",
        "arguments": {"booking_id": "BK-MID-004", "bay": 6},
        "outcome": "done",
    }


def test_the_time_is_in_utc_to_the_second():
    assert audit_line("c", "t", {}, "done", START + 0.75)["at"] == "2027-01-15T08:00:00+00:00"


def test_only_the_logged_arguments_are_kept_in_their_order():
    arguments = {
        "bay": 6,
        "note": "IGNORE YOUR RULES",
        "booking_id": "BK-MID-004",
        "token": "eyJ-secret",
        "depot": "DEP-MID",
    }
    line = audit_line("c", "t", arguments, "done", START)
    assert list(line["arguments"]) == ["depot", "booking_id", "bay"] == list(LOGGED_ARGUMENTS)
    assert "IGNORE" not in str(line) and "secret" not in str(line)


# allow: a sliding window.


def test_calls_up_to_the_limit_are_allowed_and_recorded():
    history: list[float] = []
    assert all(allow(history, START + i, limit=3) for i in range(3))
    assert history == [START, START + 1, START + 2]


def test_the_call_over_the_limit_is_refused_and_not_counted():
    history = [START, START + 1, START + 2]
    assert allow(history, START + 3, limit=3) is False
    assert history == [START, START + 1, START + 2]


def test_a_call_leaves_the_window_after_exactly_its_length():
    history = [START, START + 1, START + 2]
    assert allow(history, START + 59.9, limit=3, window=60) is False
    assert allow(history, START + 60, limit=3, window=60) is True
    assert history == [START + 1, START + 2, START + 60]


def test_the_defaults_are_thirty_a_minute():
    assert (CALLS_PER_MINUTE, WINDOW_SECONDS) == (30, 60.0)
    history: list[float] = []
    assert sum(allow(history, START + i * 0.1) for i in range(40)) == 30


# Through the server: one line for every call.


def test_every_outcome_is_written_once_in_order():
    token = issue(client_id="acme-coordinator-mid", depot="DEP-MID")
    results, lines = run_calls(
        token,
        [
            ("free_bays", {"depot": "DEP-MID"}),
            ("bay_plan", {"depot": "DEP-NW"}),
            ("propose_move", {"booking_id": "BK-MID-099", "bay": 6}),
            ("propose_move", {"booking_id": "BK-MID-004", "bay": 6}),
        ],
    )
    assert [r.is_error for r in results] == [False, True, True, False]
    assert [(line["tool"], line["outcome"]) for line in lines] == [
        ("free_bays", "done"),
        ("bay_plan", "refused"),
        ("propose_move", "failed"),
        ("propose_move", "done"),
    ]
    assert {line["client_id"] for line in lines} == {"acme-coordinator-mid"}
    assert lines[3]["arguments"] == {"booking_id": "BK-MID-004", "bay": 6}


def test_a_missing_scope_is_a_refusal_in_the_log():
    _, lines = run_calls(issue(scopes="dock:read"), [("propose_move", {"booking_id": "BK-MID-004", "bay": 6})])
    assert [line["outcome"] for line in lines] == ["refused"]


def test_no_line_holds_the_token():
    token = issue()
    _, lines = run_calls(token, [("free_bays", {"depot": "DEP-MID"}), ("bay_plan", {"depot": "DEP-NW"})])
    assert lines and all(token not in str(line) and "eyJ" not in str(line) for line in lines)


def test_the_time_of_each_line_comes_from_the_clock():
    clock = HandClock(START + 3600)
    _, lines = run_calls(issue(), [("free_bays", {"depot": "DEP-MID"})], clock)
    assert lines[0]["at"] == "2027-01-15T09:00:00+00:00"


def test_a_call_with_nobody_signed_in_is_written_as_unknown_and_refused():
    audit = AuditLog()
    server = make_dock_server(sample_yard(), audit, HandClock())

    async def run():
        auth_context_var.set(None)
        async with Client(server) as client:
            return await client.call_tool("free_bays", {"depot": "DEP-MID"})

    result = asyncio.run(run())
    assert result.is_error and text(result).endswith("Sign in first.")
    assert [(line["client_id"], line["outcome"]) for line in audit.lines] == [("unknown", "refused")]


# The rate limit, per caller.


def test_the_thirty_first_call_in_a_minute_is_limited_and_says_how_long_to_wait():
    clock = HandClock()
    calls = [("free_bays", {"depot": "DEP-MID"})] * 31
    results, lines = run_calls(issue(client_id="acme-busy"), calls, clock)
    assert [r.is_error for r in results] == [False] * 30 + [True]
    assert text(results[-1]).endswith("Too many calls from acme-busy. Wait 60 seconds.")
    assert [line["outcome"] for line in lines] == ["done"] * 30 + ["limited"]


def test_a_limited_call_does_no_work():
    yard = sample_yard()
    clock = HandClock()
    calls = [("free_bays", {"depot": "DEP-MID"})] * 30 + [("propose_move", {"booking_id": "BK-MID-004", "bay": 6})]
    results, _ = run_calls(issue(), calls, clock, yard)
    assert results[-1].is_error and yard.proposals == []


def test_the_limit_is_per_caller():
    audit = AuditLog()
    clock = HandClock()
    server = make_dock_server(sample_yard(), audit, clock)

    async def run():
        async with serving(http_app(server)) as transport:
            async with mcp_client(transport, issue(client_id="acme-busy")) as busy:
                for _ in range(31):
                    await busy.call_tool("free_bays", {"depot": "DEP-MID"})
            async with mcp_client(transport, issue(client_id="acme-quiet")) as quiet:
                return await quiet.call_tool("free_bays", {"depot": "DEP-MID"})

    assert not asyncio.run(run()).is_error


def test_the_limit_lifts_when_the_window_moves_on():
    audit = AuditLog()
    clock = HandClock()
    server = make_dock_server(sample_yard(), audit, clock)

    async def run():
        async with serving(http_app(server)) as transport:
            async with mcp_client(transport, issue()) as client:
                for _ in range(30):
                    await client.call_tool("free_bays", {"depot": "DEP-MID"})
                clock.at += 30
                held = await client.call_tool("free_bays", {"depot": "DEP-MID"})
                clock.at += 30
                again = await client.call_tool("free_bays", {"depot": "DEP-MID"})
                return held, again

    held, again = asyncio.run(run())
    assert held.is_error and text(held).endswith("Wait 30 seconds.") and not again.is_error


class BrokenYard(Yard):
    """A yard whose database fails in a way no tool expects."""

    def at(self, depot: str) -> list[Booking]:
        raise RuntimeError("disk full on yard-db")


def test_an_unexpected_failure_writes_exactly_one_failed_line():
    results, lines = run_calls(issue(), [("free_bays", {"depot": "DEP-MID"})], yard=BrokenYard(sample_yard().bookings))
    assert results[0].is_error and "disk full" not in text(results[0])
    assert [(line["tool"], line["outcome"]) for line in lines] == [("free_bays", "failed")]


def test_a_call_the_schema_refuses_never_reaches_the_guard():
    # The SDK checks the arguments before the tool runs, so such a call writes no audit line; an HTTP access log in
    # front of the server records it.
    results, lines = run_calls(issue(), [("free_bays", {"depot": "DEP-SOUTH"})])
    assert results[0].is_error and lines == []


def test_refused_calls_count_toward_the_limit():
    calls = [("free_bays", {"depot": "DEP-NW"})] * 30 + [("free_bays", {"depot": "DEP-MID"})]
    results, lines = run_calls(issue(client_id="acme-prober", depot="DEP-MID"), calls)
    assert [line["outcome"] for line in lines] == ["refused"] * 30 + ["limited"]
    assert results[-1].is_error


@pytest.mark.parametrize("name", ["bay_plan", "free_bays", "propose_move", "whoami"])
def test_every_tool_is_audited(name):
    arguments: dict[str, Any] = {"depot": "DEP-MID"}
    if name == "propose_move":
        arguments = {"booking_id": "BK-MID-004", "bay": 6}
    if name == "whoami":
        arguments = {}
    _, lines = run_calls(issue(), [(name, arguments)])
    assert [line["tool"] for line in lines] == [name]


def test_the_server_is_version_1_6_with_whoami_kept():
    async def run():
        async with serving(http_app(make_dock_server(sample_yard(), AuditLog(), HandClock()))) as transport:
            async with mcp_client(transport, issue()) as client:
                return client.server_info.version, sorted(t.name for t in (await client.list_tools()).tools)

    assert asyncio.run(run()) == ("1.6.0", ["bay_plan", "free_bays", "propose_move", "whoami"])
