"""Tests for step 6.1. The dock server runs in memory; RecordedClaudeCode plays each session, the analyst's own turns
included, in Claude Code's place, as its docstring describes."""

import asyncio
import dataclasses

import pytest
from claude_agent_sdk import AgentDefinition, ResultError, ResultMessage, SystemMessage, UserMessage, query

from audit import AuditLog
from dock import sample_yard
from dock_server import make_dock_server, signed_in
from main import (
    AGENT_TOOL,
    ANALYST,
    ANALYST_BRIEF,
    ANALYST_DESCRIPTION,
    ANALYST_RULE,
    ANALYST_TURNS,
    BRIEF,
    BUILT_IN_RULES,
    DRAFT_TOOLS,
    NO_BUILT_IN_AGENTS,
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
    assert analyst.background is False  # the coordinator waits for the report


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
    assert (
        options.allowed_tools == [*READ_TOOLS, *DRAFT_TOOLS, ANALYST_RULE] and AGENT_TOOL not in options.allowed_tools
    )
    assert tuple(options.disallowed_tools) == SUPERVISOR_TOOLS + BUILT_IN_RULES
    assert options.env == NO_BUILT_IN_AGENTS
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
    # Only Agent(delay-analyst) is allowed, so any other type is refused before anything runs.
    assert run.tools_called == [] and run.is_error is True and run.report == "Permission to use Agent was not granted."


def test_the_analyst_stops_at_its_own_turn_limit_with_a_partial_report():
    _, messages, _, audit = play("analyst_runs_on")
    run = analyst_run(messages, "toolu_acme_6031")
    assert (run.partial, run.is_error, run.launched) == (True, False, False)
    assert run.report == "Where is ACME-104 now?" and len(run.tools_called) == ANALYST_TURNS


def test_a_finished_report_is_not_partial_and_has_no_agent_id_line():
    _, messages, _, _ = play("late_lorry")
    run = analyst_run(messages, "toolu_acme_6001")
    assert run.partial is False and run.launched is False and "agentId" not in run.report


def test_an_analyst_in_the_background_returns_only_a_launch_notice():
    # By default a sub-agent runs in the background, and its report comes in a later turn.
    _, _, dock = setup()
    options = coordinator_options(dock, FEED)
    options = dataclasses.replace(options, agents={ANALYST: dataclasses.replace(delay_analyst(), background=None)})
    _, messages, _, _ = play("late_lorry", options)
    run = analyst_run(messages, "toolu_acme_6001")
    assert (run.launched, run.report, run.is_error) == (True, "", False)


@pytest.mark.parametrize(("name", "call", "rule"), [
    ("general_purpose", "toolu_acme_6041", "Agent(general-purpose)"),
    ("fork", "toolu_acme_6051", "Agent(fork)"),
])  # fmt: skip
def test_claude_codes_own_sub_agents_are_refused_by_rule(name, call, rule):
    transport, messages, yard, audit = play(name)
    run = analyst_run(messages, call)
    assert run.is_error is True and run.report == f"Permission to use {rule} was denied."
    assert run.tools_called == [] and not yard.proposals and audit.lines == []


def test_without_the_rules_a_general_purpose_agent_inherits_the_coordinators_tools():
    # Why the rules matter: a bare "Agent" allows every type, and the built-in helper gets propose_move.
    yard, audit, dock = setup()
    options = dataclasses.replace(
        coordinator_options(dock, FEED), allowed_tools=[*READ_TOOLS, *DRAFT_TOOLS, AGENT_TOOL],
        disallowed_tools=list(SUPERVISOR_TOOLS), env={},
    )  # fmt: skip
    transport = RecordedClaudeCode(recorded("general_purpose"), options)

    async def run():
        return [m async for m in query(prompt="ACME-104 is late.", options=options, transport=transport)]

    messages = asyncio.run(run())
    assert analyst_run(messages, "toolu_acme_6041").tools_called == ["mcp__dock__propose_move"]
    assert yard.proposals["PR-0001"].to_bay == 1  # proposed, never moved: the dock server's approval still holds
    assert yard.bookings["BK-MID-004"].bay == 7


def test_with_no_built_in_agents_a_call_must_name_its_type():
    _, _, dock = setup()
    options = dataclasses.replace(coordinator_options(dock, FEED), allowed_tools=[*READ_TOOLS, AGENT_TOOL],
                                  disallowed_tools=list(SUPERVISOR_TOOLS))  # fmt: skip
    _, messages, _, _ = play("general_purpose", options)
    assert analyst_run(messages, "toolu_acme_6041").report == "subagent_type is required"


def test_the_analysts_spend_counts_towards_the_budget():
    # Three coordinator turns cost less than 0.03 US dollars; with the analyst's three, the first one passes it.
    _, _, dock = setup()
    options = dataclasses.replace(coordinator_options(dock, FEED), max_budget_usd=0.03)
    transport, messages = RecordedClaudeCode(recorded("late_lorry"), options), []

    async def run():
        async for message in query(prompt="ACME-104 is late.", options=options, transport=transport):
            messages.append(message)

    with pytest.raises(ResultError):  # Claude Code exits with an error after an error result (step 5.1)
        asyncio.run(run())
    assert messages[-1].subtype == "error_max_budget_usd" and messages[-1].num_turns == 1


def test_the_start_up_message_lists_the_agent_tool_as_task():
    _, messages, _, _ = play("late_lorry")
    init = next(m for m in messages if isinstance(m, SystemMessage))
    assert "Task" in init.data["tools"] and init.data["agents"] == [ANALYST]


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
