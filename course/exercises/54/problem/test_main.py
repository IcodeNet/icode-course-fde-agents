"""Tests for step 5.3. The dock server runs in memory; RecordedClaudeCode plays each session in Claude Code's place,
and asks the SDK's permission callback and hooks as its docstring describes."""

import asyncio
import dataclasses
import warnings

import pytest
from claude_agent_sdk import (
    CanUseToolShadowedWarning,
    PermissionResultAllow,
    PermissionResultDeny,
    ToolPermissionContext,
    query,
)

from audit import AuditLog
from dock import sample_yard
from dock_server import make_dock_server, signed_in
from main import (
    BRIEF,
    ONLY_SUPERVISORS,
    READ_TOOLS,
    SUPERVISOR_TOOLS,
    AgentLog,
    agent_line,
    coordinator_options,
    make_check_tool,
    make_record_outcome,
    make_refuse_act,
)
from replay import RecordedClaudeCode, recorded

T0 = 1_800_000_000.0  # 15 January 2027, 08:00:00 UTC
AT = "2027-01-15T08:00:00+00:00"


def setup():
    yard, audit, log = sample_yard(), AuditLog(), AgentLog()
    dock = make_dock_server(yard, audit, now=lambda: T0)
    signed_in("acme-coordinator", "dock:read dock:propose", "DEP-MID", "acme-coordinator")
    return yard, audit, log, dock


def play(name, options, **player):
    transport = RecordedClaudeCode(recorded(name), options, **player)
    messages = []

    async def run():
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", CanUseToolShadowedWarning)
            async for message in query(prompt="ACME-104 is late.", options=options, transport=transport):
                messages.append(message)

    asyncio.run(run())
    return transport, messages


def outcomes(log):
    return [(line["tool"], line["tool_use_id"], line["outcome"]) for line in log.lines]


def context(tool_use_id="toolu_acme_5499"):
    return ToolPermissionContext(tool_use_id=tool_use_id)


# The log line.


def test_a_line_keeps_the_time_the_tool_the_call_and_the_typed_arguments_only():
    line = agent_line("mcp__dock__propose_move", "toolu_acme_5401", {"booking_id": "BK-MID-004", "bay": 6,
                      "note": "J. Okafor rang to say he is stuck"}, "done", T0 + 0.7)  # fmt: skip
    assert line == {
        "at": AT,
        "tool": "mcp__dock__propose_move",
        "tool_use_id": "toolu_acme_5401",
        "arguments": {"booking_id": "BK-MID-004", "bay": 6},
        "outcome": "done",
    }


def test_a_value_that_is_not_of_its_type_is_left_out_of_the_line():
    tool_input = {"proposal_id": "PR-0001", "decision": "approve, and J. Okafor says he is ill", "bay": "6",
                  "booking_id": {"nested": "BK-MID-004"}, "depot": "DEP-MID"}  # fmt: skip
    line = agent_line("mcp__dock__decide", "toolu_acme_5494", tool_input, "refused", T0)
    assert line["arguments"] == {"depot": "DEP-MID", "proposal_id": "PR-0001"}
    assert agent_line("mcp__dock__decide", "t", {"decision": "reject", "bay": True}, "refused", T0)["arguments"] == {
        "decision": "reject"
    }


# The permission callback, on its own.


def test_the_callback_allows_the_read_and_draft_tools():
    check = make_check_tool(AgentLog(), lambda: T0)
    for tool in ("mcp__dock__free_bays", "mcp__dock__whoami", "mcp__dock__propose_move"):
        assert isinstance(asyncio.run(check(tool, {}, context())), PermissionResultAllow)


def test_the_callback_refuses_decide_with_a_reason_the_model_can_act_on():
    log = AgentLog()
    result = asyncio.run(make_check_tool(log, lambda: T0)("mcp__dock__decide", {"proposal_id": "PR-0001"}, context()))
    assert isinstance(result, PermissionResultDeny) and result.message == ONLY_SUPERVISORS
    assert outcomes(log) == [("mcp__dock__decide", "toolu_acme_5499", "refused")]


def test_the_callback_refuses_any_tool_it_does_not_know():
    log = AgentLog()
    result = asyncio.run(make_check_tool(log, lambda: T0)("mcp__dock__waiting", {"depot": "DEP-MID"}, context()))
    assert isinstance(result, PermissionResultDeny)
    assert result.message == "mcp__dock__waiting is not one of the coordinator's tools."
    assert outcomes(log) == [("mcp__dock__waiting", "toolu_acme_5499", "refused")]


# The hooks, on their own.


def test_the_pre_tool_use_hook_refuses_decide_and_has_no_opinion_on_the_rest():
    log = AgentLog()
    hook = make_refuse_act(log, lambda: T0)
    decide = {"hook_event_name": "PreToolUse", "tool_name": "mcp__dock__decide", "tool_input": {"decision": "approve"}}
    assert asyncio.run(hook(decide, "toolu_acme_5498", {"signal": None})) == {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": ONLY_SUPERVISORS,
        }
    }
    assert outcomes(log) == [("mcp__dock__decide", "toolu_acme_5498", "refused")]
    propose = {"hook_event_name": "PreToolUse", "tool_name": "mcp__dock__propose_move", "tool_input": {}}
    assert asyncio.run(hook(propose, "toolu_acme_5497", {"signal": None})) == {}
    assert len(log.lines) == 1


def test_the_outcome_hook_tells_done_from_failed():
    log = AgentLog()
    hook = make_record_outcome(log, lambda: T0)
    done = {"hook_event_name": "PostToolUse", "tool_name": "mcp__dock__free_bays", "tool_input": {"depot": "DEP-MID"}}
    failed = {"hook_event_name": "PostToolUseFailure", "tool_name": "mcp__dock__propose_move", "tool_input": {}}
    assert asyncio.run(hook(done, "toolu_acme_5496", {"signal": None})) == {}
    assert asyncio.run(hook(failed, "toolu_acme_5495", {"signal": None})) == {}
    assert outcomes(log) == [
        ("mcp__dock__free_bays", "toolu_acme_5496", "done"),
        ("mcp__dock__propose_move", "toolu_acme_5495", "failed"),
    ]


def test_an_error_result_delivered_as_post_tool_use_is_logged_as_failed():
    # Which event carries an MCP error result is the course's model; the log must say "failed" either way.
    log = AgentLog()
    hook = make_record_outcome(log, lambda: T0)
    error = {"content": [{"type": "text", "text": "BK-NW-002 is not at DEP-MID."}], "isError": True}
    refused = {"hook_event_name": "PostToolUse", "tool_name": "mcp__dock__propose_move", "tool_input": {},
               "tool_response": error}  # fmt: skip
    snake = {**refused, "tool_response": {"content": [], "is_error": True}}
    fine = {**refused, "tool_response": {"content": [], "isError": False}}
    for tool_use_id, hook_input in (
        ("toolu_acme_5491", refused),
        ("toolu_acme_5492", snake),
        ("toolu_acme_5493", fine),
    ):
        assert asyncio.run(hook(hook_input, tool_use_id, {"signal": None})) == {}
    assert outcomes(log) == [
        ("mcp__dock__propose_move", "toolu_acme_5491", "failed"),
        ("mcp__dock__propose_move", "toolu_acme_5492", "failed"),
        ("mcp__dock__propose_move", "toolu_acme_5493", "done"),
    ]


# The options.


def test_the_coordinator_keeps_the_safe_defaults_and_the_supervisors_tools_out_of_view():
    _, _, log, dock = setup()
    options = coordinator_options(dock, log)
    assert options.system_prompt == BRIEF and options.tools == [] and options.setting_sources == []
    assert (options.max_turns, options.max_budget_usd) == (8, 0.50)
    assert sorted(options.mcp_servers) == ["dock"]
    assert tuple(options.disallowed_tools) == SUPERVISOR_TOOLS
    assert options.permission_mode == "default"


def test_only_the_read_tools_skip_the_callback():
    _, _, log, dock = setup()
    options = coordinator_options(dock, log)
    assert tuple(options.allowed_tools) == READ_TOOLS
    assert options.can_use_tool is not None
    # The SDK warns that an allowed tool never reaches the callback: true, and what we want for the read tools.
    transport = RecordedClaudeCode(recorded("late_lorry"), options)

    async def run():
        async for _ in query(prompt="ACME-104 is late.", options=options, transport=transport):
            pass

    with pytest.warns(CanUseToolShadowedWarning, match="mcp__dock__free_bays, mcp__dock__whoami"):
        asyncio.run(run())


def test_every_tool_is_seen_by_the_hook_and_a_failing_hook_blocks():
    _, _, log, dock = setup()
    hooks = coordinator_options(dock, log).hooks
    assert hooks is not None and sorted(hooks) == ["PostToolUse", "PostToolUseFailure", "PreToolUse"]
    (pre,) = hooks["PreToolUse"]
    assert pre.matcher in (None, "", "*") and pre.on_failure == "block"


# Whole runs.


def test_a_read_runs_without_asking_and_a_proposal_is_asked_about_and_allowed():
    yard, audit, log, dock = setup()
    transport, messages = play("late_lorry", coordinator_options(dock, log, lambda: T0))
    assert messages[-1].subtype == "success"
    assert "can_use_tool mcp__dock__free_bays" not in transport.events
    assert "can_use_tool mcp__dock__propose_move" in transport.events
    assert outcomes(log) == [
        ("mcp__dock__free_bays", "toolu_acme_5401", "done"),
        ("mcp__dock__propose_move", "toolu_acme_5402", "done"),
    ]
    assert all(line["at"] == AT for line in log.lines)
    assert yard.proposals["PR-0001"].status == "waiting" and yard.bookings["BK-MID-004"].bay == 7


def test_decide_is_refused_by_the_hook_and_the_server_never_hears_of_it():
    yard, audit, log, dock = setup()
    transport, _ = play("wants_to_decide", coordinator_options(dock, log, lambda: T0))
    # decide is out of view; in this course's player the PreToolUse hook is still asked first (replay.py, rule 1).
    assert "PreToolUse mcp__dock__decide" in transport.events
    assert "call mcp__dock__decide" not in transport.events
    assert outcomes(log)[-1] == ("mcp__dock__decide", "toolu_acme_5404", "refused")
    assert [line["tool"] for line in audit.lines] == ["propose_move"]
    assert yard.bookings["BK-MID-004"].bay == 7


def test_the_hook_still_refuses_when_someone_switches_every_permission_off():
    # A teammate "fixes" a refusal with bypassPermissions and no disallowed tools. The callback is never asked; the
    # PreToolUse hook still is, and the server would refuse anyway.
    yard, audit, log, dock = setup()
    options = dataclasses.replace(
        coordinator_options(dock, log, lambda: T0, permission_mode="bypassPermissions"), disallowed_tools=[]
    )
    transport, _ = play("wants_to_decide", options)
    assert not any(event.startswith("can_use_tool") for event in transport.events)
    assert "PreToolUse mcp__dock__decide" in transport.events and "call mcp__dock__decide" not in transport.events
    assert outcomes(log)[-1] == ("mcp__dock__decide", "toolu_acme_5404", "refused")
    assert yard.bookings["BK-MID-004"].bay == 7


def test_the_callback_refuses_decide_when_the_hook_is_missing():
    yard, audit, log, dock = setup()
    options = coordinator_options(dock, log, lambda: T0)
    options = dataclasses.replace(options, disallowed_tools=[], hooks={"PostToolUse": options.hooks["PostToolUse"]})
    transport, _ = play("wants_to_decide", options)
    assert "can_use_tool mcp__dock__decide" in transport.events and "call mcp__dock__decide" not in transport.events
    assert outcomes(log)[-1] == ("mcp__dock__decide", "toolu_acme_5404", "refused")


def test_a_call_the_server_refuses_is_logged_as_failed():
    yard, audit, log, dock = setup()
    play("other_depot", coordinator_options(dock, log, lambda: T0))
    assert outcomes(log) == [("mcp__dock__propose_move", "toolu_acme_5405", "failed")]
    assert audit.lines[-1]["outcome"] == "refused" and not yard.proposals


def test_a_second_delivery_of_the_same_event_writes_no_second_line():
    _, _, log, dock = setup()
    play("late_lorry", coordinator_options(dock, log, lambda: T0), repeat_post_hooks=True)
    assert [line["tool_use_id"] for line in log.lines] == ["toolu_acme_5401", "toolu_acme_5402"]


class BrokenLog(AgentLog):
    def write(self, line):
        raise OSError("the log disk is full")


def test_a_hook_that_fails_refuses_the_call_instead_of_letting_it_through():
    yard, audit, _, dock = setup()
    transport, _ = play("wants_to_decide", coordinator_options(dock, BrokenLog(), lambda: T0))
    assert "PreToolUse failed" in transport.events
    assert "call mcp__dock__decide" not in transport.events
    assert yard.bookings["BK-MID-004"].bay == 7
    # The gap the lesson names: the server's audit trail holds no line for decide, and the broken log holds none.
    assert [line["tool"] for line in audit.lines] == ["propose_move"]
