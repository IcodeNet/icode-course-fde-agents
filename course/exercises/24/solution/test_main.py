"""Tests for step 2.3. Tokens are signed in memory by identity.py; the HTTP app runs in-process. Some tests also call
the server in memory with a caller set by hand, to reach checks that the SDK's own scope check stands in front of."""

import asyncio
from typing import Any

import pytest
from mcp import Client
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from mcp.server.mcpserver.exceptions import ToolError

from dock import sample_yard
from identity import issue
from main import ASK_IT, Caller, current_caller, make_dock_server, require_depot, require_scope
from signin import http_app, mcp_client, serving

MID = Caller(client_id="acme-coordinator", scopes=["dock:read", "dock:propose"], depot="DEP-MID")


def text(result) -> str:
    return "\n".join(block.text for block in result.content)


def over_http(token: str, calls: list[tuple[str, dict[str, Any]]], yard=None):
    yard = yard or sample_yard()

    async def run():
        async with serving(http_app(make_dock_server(yard))) as transport:
            async with mcp_client(transport, token) as client:
                return [await client.call_tool(name, arguments) for name, arguments in calls]

    return asyncio.run(run())


def as_caller(access: AccessToken | None, name: str, arguments: dict[str, Any], yard=None):
    """Call a tool in memory, with `access` as the signed-in caller (or nobody), as the SDK's middleware sets it."""
    yard = yard or sample_yard()

    async def run():
        auth_context_var.set(AuthenticatedUser(access) if access else None)
        async with Client(make_dock_server(yard)) as client:
            return await client.call_tool(name, arguments)

    return asyncio.run(run())


# require_scope and require_depot.


def test_a_caller_with_the_scope_passes():
    require_scope(MID, "dock:propose")
    require_scope(MID, "dock:read")


def test_a_missing_scope_says_what_it_allows_and_whom_to_ask():
    screen = Caller(client_id="acme-ops-screen", scopes=["dock:read"], depot="DEP-MID")
    with pytest.raises(ToolError) as raised:
        require_scope(screen, "dock:propose")
    assert str(raised.value) == (
        "This needs the scope dock:propose, to suggest a change to a booking for a person to approve, "
        f"and your sign-in does not have it. {ASK_IT}"
    )


def test_the_callers_own_depot_passes():
    require_depot(MID, "DEP-MID")


def test_another_depot_is_refused_by_name():
    with pytest.raises(ToolError, match=r"^Your sign-in is for DEP-MID only, not DEP-NW\.$"):
        require_depot(MID, "DEP-NW")


def test_a_sign_in_for_no_depot_is_refused():
    nowhere = Caller(client_id="acme-report", scopes=["dock:read"], depot=None)
    with pytest.raises(ToolError, match=r"^Your sign-in is for no depot\. Ask Acme Freight's IT team\.$"):
        require_depot(nowhere, "DEP-MID")


# current_caller


def test_the_caller_comes_from_the_access_token():
    access = AccessToken(token="t", client_id="acme-coordinator", scopes=["dock:read"], claims={"depot": "DEP-NW"})

    async def run():
        auth_context_var.set(AuthenticatedUser(access))
        return current_caller()

    assert asyncio.run(run()) == Caller(client_id="acme-coordinator", scopes=["dock:read"], depot="DEP-NW")


def test_a_token_with_no_depot_claim_gives_no_depot():
    access = AccessToken(token="t", client_id="acme-report", scopes=["dock:read"], claims={})

    async def run():
        auth_context_var.set(AuthenticatedUser(access))
        return current_caller().depot

    assert asyncio.run(run()) is None


def test_with_nobody_signed_in_every_tool_says_sign_in_first():
    for name, arguments in [
        ("bay_plan", {"depot": "DEP-MID"}),
        ("free_bays", {"depot": "DEP-MID"}),
        ("propose_move", {"booking_id": "BK-MID-004", "bay": 6}),
    ]:
        result = as_caller(None, name, arguments)
        assert result.is_error and text(result).endswith("Sign in first.")


# Each tool checks its own scope, even behind the SDK's check of dock:read.


@pytest.mark.parametrize("name", ["bay_plan", "free_bays"])
def test_a_read_tool_checks_the_read_scope_itself(name):
    access = AccessToken(token="t", client_id="acme-odd", scopes=["dock:propose"], claims={"depot": "DEP-MID"})
    result = as_caller(access, name, {"depot": "DEP-MID"})
    assert result.is_error and "needs the scope dock:read" in text(result)


# Over HTTP, with real tokens.


def test_the_coordinator_reads_its_own_depot():
    [plan, free] = over_http(
        issue(depot="DEP-MID"), [("bay_plan", {"depot": "DEP-MID"}), ("free_bays", {"depot": "DEP-MID"})]
    )
    assert not plan.is_error and plan.structured_content["depot"] == "DEP-MID"
    assert free.structured_content == {"result": [6, 8]}


@pytest.mark.parametrize("name", ["bay_plan", "free_bays"])
def test_another_depots_plan_is_refused(name):
    [result] = over_http(issue(depot="DEP-NW"), [(name, {"depot": "DEP-MID"})])
    assert result.is_error and text(result).endswith("Your sign-in is for DEP-NW only, not DEP-MID.")
    assert "BK-MID" not in text(result)


def test_a_screen_with_only_read_cannot_propose_and_nothing_is_recorded():
    yard = sample_yard()
    [result] = over_http(
        issue(client_id="acme-ops-screen", scopes="dock:read"),
        [("propose_move", {"booking_id": "BK-MID-004", "bay": 6})],
        yard,
    )
    assert result.is_error and "needs the scope dock:propose" in text(result)
    assert yard.proposals == []


def test_a_proposal_for_another_depots_booking_is_refused_and_nothing_is_recorded():
    yard = sample_yard()
    [result] = over_http(issue(depot="DEP-NW"), [("propose_move", {"booking_id": "BK-MID-004", "bay": 6})], yard)
    assert result.is_error and text(result).endswith("Your sign-in is for DEP-NW only, not DEP-MID.")
    assert yard.proposals == []


def test_the_depot_check_comes_before_the_yard_is_looked_at():
    # BK-MID-099 does not exist. A caller from the other depot learns nothing about the Midlands bookings: it gets the
    # depot refusal, not "No booking".
    [result] = over_http(issue(depot="DEP-NW"), [("propose_move", {"booking_id": "BK-MID-099", "bay": 6})])
    assert text(result).endswith("Your sign-in is for DEP-NW only, not DEP-MID.")


def test_the_scope_check_comes_before_the_depot_check():
    [result] = over_http(
        issue(scopes="dock:read", depot="DEP-NW"), [("propose_move", {"booking_id": "BK-MID-004", "bay": 6})]
    )
    assert "needs the scope dock:propose" in text(result)


def test_a_proposal_records_who_asked_for_it():
    yard = sample_yard()
    [result] = over_http(
        issue(client_id="acme-coordinator-mid", depot="DEP-MID"),
        [("propose_move", {"booking_id": "BK-MID-004", "bay": 6})],
        yard,
    )
    assert not result.is_error and result.structured_content["proposal_id"] == "PR-0001"
    assert [p.proposed_by for p in yard.proposals] == ["acme-coordinator-mid"]
    assert yard.bookings["BK-MID-004"].bay == 7


def test_the_server_is_version_1_5_with_four_tools():
    async def run():
        async with serving(http_app(make_dock_server(sample_yard()))) as transport:
            async with mcp_client(transport, issue()) as client:
                return client.server_info.version, sorted(t.name for t in (await client.list_tools()).tools)

    assert asyncio.run(run()) == ("1.5.0", ["bay_plan", "free_bays", "propose_move", "whoami"])


def test_whoami_is_kept_and_answers_from_the_token():
    [who] = over_http(issue(client_id="acme-ops-screen", scopes="dock:read", depot="DEP-NW"), [("whoami", {})])
    assert who.structured_content == {"client_id": "acme-ops-screen", "scopes": ["dock:read"], "depot": "DEP-NW"}
