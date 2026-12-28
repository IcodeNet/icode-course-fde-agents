"""Tests for step 6.1. The dock server runs in memory; RecordedClaudeCode plays each session, the analyst's own turns
included, in Claude Code's place, as its docstring describes."""

import asyncio
import dataclasses

from claude_agent_sdk import AgentDefinition, ResultMessage, UserMessage, query

from audit import AuditLog
from dock import sample_yard
from dock_server import make_dock_server, signed_in
from main import (
    AGENT_TOOL,
    ANALYST,
    ANALYST_BRIEF,
    ANALYST_DESCRIPTION,
    ANALYST_TURNS,
    BRIEF,
    DRAFT_TOOLS,
    READ_TOOLS,
    SUPERVISOR_TOOLS,
    analyst_run,
    coordinator_options,
    delay_analyst,
    seen_by_coordinator,
)
from replay import RecordedClaudeCode, recorded
from telematics import FEED

T0 = 1_800_000_000.0


def setup():
    yard, audit = sample_yard(), AuditLog()
    dock = make_dock_server(yard, audit, now=lambda: T0)
    signed_in("acme-coordinator", "dock:read dock:propose", "DEP-MID", "acme-coordinator")
    return yard, audit, dock


def play(name, options=None):
    yard, audit, dock = setup()
    options = options or coordinator_options(dock, FEED)
    transport = RecordedClaudeCode(recorded(name), options)
    messages = []

    async def run():
        async for message in query(prompt="ACME-104 is late.", options=options, transport=transport):
            messages.append(message)

    asyncio.run(run())
    return transport, messages, yard, audit


# The sub-agent's definition.


def test_the_analyst_is_defined_with_its_own_brief_and_a_turn_limit():
    analyst = delay_analyst()
    assert isinstance(analyst, AgentDefinition)
    assert (analyst.description, analyst.prompt) == (ANALYST_DESCRIPTION, ANALYST_BRIEF)
    assert (analyst.model, analyst.maxTurns) == ("inherit", ANALYST_TURNS)


def test_the_analyst_has_read_tools_only():
    tools = delay_analyst().tools
    assert tools == list(READ_TOOLS)
    assert not set(tools) & set(DRAFT_TOOLS + SUPERVISOR_TOOLS) and AGENT_TOOL not in tools


def test_its_description_says_when_to_use_it():
    # The coordinator's model picks a sub-agent by its description, so the description says when, not only what.
    assert ANALYST_DESCRIPTION.startswith("Use when a lorry is late") and "changes nothing" in ANALYST_DESCRIPTION


# The coordinator's options.


def test_the_coordinator_gets_the_analyst_and_only_the_agent_tool_of_claude_codes_own():
    _, _, dock = setup()
    options = coordinator_options(dock, FEED)
    assert options.tools == [AGENT_TOOL] and sorted(options.agents or {}) == [ANALYST]
    assert options.allowed_tools == [*READ_TOOLS, *DRAFT_TOOLS, AGENT_TOOL]
    assert tuple(options.disallowed_tools) == SUPERVISOR_TOOLS
    assert options.system_prompt == BRIEF and options.setting_sources == [] and options.permission_mode == "dontAsk"
    assert (options.max_turns, options.max_budget_usd) == (8, 0.50) and sorted(options.mcp_servers) == [
        "dock",
        "telematics",
    ]


# Whole runs.


def test_the_analyst_reads_and_the_coordinator_proposes():
    transport, messages, yard, audit = play("late_lorry")
    assert messages[-1].subtype == "success"
    assert transport.events[0] == f"agent {ANALYST}"
    run = analyst_run(messages, "toolu_acme_6001")
    assert run.tools_called == list(READ_TOOLS) and run.refused == [] and run.is_error is False
    assert run.report.startswith("ACME-104 is on the M6") and run.report.endswith("Bay 6 is free at DEP-MID.")
    assert yard.proposals["PR-0001"].status == "waiting" and yard.bookings["BK-MID-004"].bay == 7
    assert [line["tool"] for line in audit.lines] == ["free_bays", "propose_move"]


def test_the_coordinator_sees_the_report_and_not_the_analysts_tool_results():
    _, messages, _, _ = play("late_lorry")
    seen = seen_by_coordinator(messages)
    assert seen[0] == analyst_run(messages, "toolu_acme_6001").report and "PR-0001" in seen[1]
    assert len(seen) == 2 and not any('"minutes_late"' in text for text in seen)  # the feed's raw answer stayed out
    analyst_results = [m for m in messages if isinstance(m, UserMessage) and m.parent_tool_use_id == "toolu_acme_6001"]
    assert len(analyst_results) == 2


def test_the_analyst_cannot_propose_a_move():
    transport, messages, yard, audit = play("analyst_overreaches")
    run = analyst_run(messages, "toolu_acme_6011")
    assert run.tools_called == ["mcp__dock__propose_move"] and run.refused == ["mcp__dock__propose_move"]
    assert "call mcp__dock__propose_move" not in transport.events and not yard.proposals and audit.lines == []


def test_an_agent_that_is_not_defined_is_refused():
    transport, messages, _, _ = play("unknown_agent")
    run = analyst_run(messages, "toolu_acme_6021")
    assert run.tools_called == [] and run.is_error is True and run.report == "Agent type 'fleet-admin' not found."


def test_the_analyst_stops_at_its_own_turn_limit():
    _, messages, _, audit = play("analyst_runs_on")
    run = analyst_run(messages, "toolu_acme_6031")
    assert run.is_error is True and run.report == f"The {ANALYST} agent reached its limit of {ANALYST_TURNS} turns."
    assert len(run.tools_called) == ANALYST_TURNS


def test_a_sub_agent_call_with_no_result_counts_as_an_error():
    _, messages, _, _ = play("late_lorry")
    without_results = [m for m in messages if not (isinstance(m, UserMessage) and m.parent_tool_use_id is None)]
    run = analyst_run(without_results, "toolu_acme_6001")
    assert (run.report, run.is_error) == ("", True) and run.tools_called == list(READ_TOOLS)


def test_without_the_agent_tool_the_coordinator_cannot_start_the_analyst():
    _, _, dock = setup()
    options = dataclasses.replace(coordinator_options(dock, FEED), tools=[])
    transport, messages, yard, _ = play("late_lorry", options)
    assert "refused Agent" in transport.events and not analyst_run(messages, "toolu_acme_6001").tools_called


def test_no_drivers_name_reaches_any_message():
    _, messages, _, _ = play("late_lorry")
    assert isinstance(messages[-1], ResultMessage)
    assert not any(position.driver in repr(messages) for position in FEED.values())
