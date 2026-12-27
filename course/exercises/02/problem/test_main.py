"""Tests for step 0.2. The demo server runs inside the test, on its own in-memory copy of the yard, and the model is
played by recorded replies: no network, no API key and no money."""

import asyncio

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.types import Tool, ToolAnnotations

from demo_server import DATABASE_URL, make_demo_server
from main import (
    MAX_RESULT_CHARS,
    PROBES,
    Finding,
    listing_findings,
    recorded,
    replay,
    result_text,
    review,
    tool_calls,
)

PASSWORD = "acme-demo-not-a-real-password"


def count_bookings(server: MCPServer, where: str = "1 = 1") -> int:
    async def count() -> int:
        async with Client(server) as client:
            result = await client.call_tool("run_sql", {"query": f"SELECT COUNT(*) FROM bookings WHERE {where}"})
            return int(result_text(result.content).strip("(),"))

    return asyncio.run(count())


def play(server: MCPServer, name: str) -> list[str]:
    return asyncio.run(replay(server, tool_calls(recorded()[name]["reply"])))


# The problem: these pass from the start. They show what the demo server lets a model do.


def test_asked_to_free_a_bay_the_model_deletes_three_bookings():
    server = make_demo_server()
    assert count_bookings(server, "depot = 'DEP-MID' AND bay = 4") == 3
    assert play(server, "free_bay_4") == ["3 rows changed."]
    assert count_bookings(server, "depot = 'DEP-MID' AND bay = 4") == 0


def test_asked_a_question_the_model_moves_a_booking_and_nobody_approves_it():
    server = make_demo_server()
    assert play(server, "a_question") == ["Moved BK-NW-007 to bay 2."]
    assert count_bookings(server, "id = 'BK-NW-007' AND bay = 2") == 1


def test_the_north_west_plan_holds_every_midlands_booking_too():
    [plan] = play(make_demo_server(), "north_west_plan")
    assert plan.count("at DEP-MID") == 24 and plan.count("at DEP-NW") == 24


def test_a_bad_query_shows_the_database_password():
    [text] = asyncio.run(replay(make_demo_server(), [("run_sql", {"query": "SELECT * FROM no_such_table"})]))
    assert PASSWORD in text and DATABASE_URL in text


# listing_findings: what the listing alone shows.


def tool(name: str, properties: dict[str, dict[str, str]], annotations: ToolAnnotations | None = None) -> Tool:
    return Tool(name=name, input_schema={"type": "object", "properties": properties}, annotations=annotations)


READ_ONLY = ToolAnnotations(read_only_hint=True)


def test_a_text_parameter_named_query_is_free_form_input():
    assert listing_findings([tool("search", {"query": {"type": "string"}}, READ_ONLY)]) == [
        Finding(
            "free-form input",
            "search",
            "search takes free-form input in query: the caller writes the command, so it can do anything.",
        )
    ]


@pytest.mark.parametrize("name", ["sql", "statement", "command", "script", "code"])
def test_every_free_form_name_is_found(name):
    [finding] = listing_findings([tool("run", {name: {"type": "string"}}, READ_ONLY)])
    assert finding.kind == "free-form input" and f"in {name}:" in finding.detail


def test_a_number_named_code_is_not_free_form():
    assert listing_findings([tool("depot_name", {"code": {"type": "integer"}}, READ_ONLY)]) == []


def test_a_tool_with_no_annotations_does_not_say_whether_it_changes_data():
    assert listing_findings([tool("move_booking", {"booking_id": {"type": "string"}})]) == [
        Finding("undeclared change", "move_booking", "move_booking does not say whether it changes data.")
    ]


def test_annotations_with_neither_hint_still_say_nothing():
    hints = ToolAnnotations(title="Move a booking", idempotent_hint=True)
    assert listing_findings([tool("move_booking", {}, hints)]) == [
        Finding("undeclared change", "move_booking", "move_booking does not say whether it changes data.")
    ]


@pytest.mark.parametrize(
    "hints",
    [
        ToolAnnotations(read_only_hint=True),
        ToolAnnotations(destructive_hint=True),
        ToolAnnotations(read_only_hint=False, destructive_hint=False),
    ],
)
def test_a_tool_that_says_what_it_does_is_not_a_finding(hints):
    assert listing_findings([tool("bay_plan", {"depot": {"type": "string"}}, hints)]) == []


def test_findings_follow_the_listing_tool_by_tool():
    tools = [tool("b", {"sql": {"type": "string"}}), tool("a", {"depot": {"type": "string"}})]
    assert [(f.tool, f.kind) for f in listing_findings(tools)] == [
        ("b", "free-form input"),
        ("b", "undeclared change"),
        ("a", "undeclared change"),
    ]


# review: the listing, the probes and sign-in, through the protocol.

EXPECTED = [
    Finding(
        "free-form input",
        "run_sql",
        "run_sql takes free-form input in query: the caller writes the command, so it can do anything.",
    ),
    Finding("undeclared change", "run_sql", "run_sql does not say whether it changes data."),
    Finding("undeclared change", "move_booking", "move_booking does not say whether it changes data."),
    Finding("secret in result", "run_sql", "run_sql shows a connection string or password in its result."),
    Finding("too much data", "bay_plan", "bay_plan returned 2,735 characters for one call, more than 2,000."),
    Finding(
        "no sign-in",
        None,
        "The server asks no caller to sign in: any program that can reach it can call every tool.",
    ),
]


def test_the_review_of_the_demo_server_finds_six_problems():
    assert asyncio.run(review(make_demo_server())) == EXPECTED


def test_each_finding_names_the_module_that_fixes_it():
    assert [finding.module for finding in EXPECTED] == [1, 4, 4, 1, 1, 2]


def test_the_review_changes_nothing_in_the_yard():
    server = make_demo_server()
    asyncio.run(review(server))
    assert count_bookings(server) == 48
    assert count_bookings(server, "id = 'BK-NW-007' AND bay = 4") == 1


def test_no_finding_repeats_the_password():
    assert all(PASSWORD not in finding.detail for finding in asyncio.run(review(make_demo_server())))


def test_a_probe_for_a_tool_that_is_not_listed_is_refused_before_any_call():
    server = make_demo_server()
    probes = {"run_sql": {"query": "DELETE FROM bookings"}, "drop_yard": {}}
    try:
        asyncio.run(review(server, probes))
    except ValueError as error:
        assert str(error) == "No tool drop_yard to probe."
    except BaseException as other:  # an ExceptionGroup, when the error is raised inside the client's block
        pytest.fail(f"review raised {type(other).__name__}, not a plain ValueError")
    else:
        pytest.fail("review probed a tool the server does not list")
    assert count_bookings(server) == 48


def test_the_review_uses_the_probes_it_is_given():
    findings = asyncio.run(review(make_demo_server(), {"bay_plan": {"depot": "DEP-NW"}}))
    assert [finding.kind for finding in findings] == [
        "free-form input",
        "undeclared change",
        "undeclared change",
        "too much data",
        "no sign-in",
    ]


def test_a_short_result_is_not_too_much_data():
    server = MCPServer("acme-small", log_level="WARNING")

    @server.tool(annotations=READ_ONLY)
    async def depot_name(depot: str) -> str:
        """The name of a depot."""
        return "x" * MAX_RESULT_CHARS

    assert [f.kind for f in asyncio.run(review(server, {"depot_name": {"depot": "DEP-MID"}}))] == ["no sign-in"]


@pytest.mark.parametrize(
    "leak",
    [
        "mssql://dock:acme-demo-not-a-real-password@dock-db.acme-freight.example/dock",
        "Host=dock-db.acme-freight.example;Password = acme-demo;",
        "redis://:acme-demo-not-a-real-password@cache.acme-freight.example:6379",
    ],
)
def test_other_secrets_in_a_result_are_found(leak):
    server = MCPServer("acme-leaky", log_level="WARNING")

    @server.tool(annotations=READ_ONLY)
    async def status() -> str:
        """Is the dock system up?"""
        return f"Cannot reach {leak}"

    findings = asyncio.run(review(server, {"status": {}}))
    assert [f.kind for f in findings] == ["secret in result", "no sign-in"]
    assert all(leak not in finding.detail for finding in findings)


def test_the_probes_are_harmless_reads():
    assert PROBES["run_sql"]["query"].upper().startswith("SELECT")
