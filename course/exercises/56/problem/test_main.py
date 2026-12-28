"""Tests for step 5.4. Both ways play the same recorded replies against the dock server in memory: the Agent SDK
through RecordedClaudeCode, the graph through its own model node."""

import asyncio
import dataclasses
import warnings

import pytest
from claude_agent_sdk import CanUseToolShadowedWarning, query
from langgraph.graph import StateGraph

from audit import AuditLog
from coordinator import ONLY_SUPERVISORS, AgentLog, coordinator_options
from dock import sample_yard
from dock_server import make_dock_server, signed_in
from main import Call, build_graph, graph_cost, graph_trace, run_graph, run_sdk, sdk_trace
from replay import RecordedClaudeCode, recorded

T0 = 1_800_000_000.0


def setup():
    yard, audit = sample_yard(), AuditLog()
    signed_in("acme-coordinator", "dock:read dock:propose", "DEP-MID", "acme-coordinator")
    return yard, audit, make_dock_server(yard, audit, now=lambda: T0)


def graph(name, max_turns=8):
    yard, audit, dock = setup()
    return asyncio.run(run_graph(name, dock, max_turns)), yard, audit


def sdk(name):
    yard, audit, dock = setup()
    messages, log = asyncio.run(run_sdk(name, dock))
    return messages, yard, audit


# The graph.


def test_build_graph_returns_a_graph_to_compile():
    _, _, dock = setup()
    assert isinstance(build_graph(dock), StateGraph)


def test_the_graph_plays_every_turn_and_ends_with_success():
    state, _, _ = graph("late_lorry")
    assert state["outcome"] == "success" and state["turns"] == 3
    assert [reply["id"] for reply in state["played"]] == ["msg_acme_5401", "msg_acme_5402", "msg_acme_5403"]


def test_the_graph_calls_the_dock_server_and_proposes_without_moving_anything():
    state, yard, audit = graph("late_lorry")
    assert graph_trace(state) == [
        Call("mcp__dock__free_bays", '{"depot": "DEP-MID"}', False),
        Call("mcp__dock__propose_move", '{"bay": 6, "booking_id": "BK-MID-004"}', False),
    ]
    assert "PR-0001" in state["results"][1]["text"]
    assert yard.proposals["PR-0001"].status == "waiting" and yard.bookings["BK-MID-004"].bay == 7
    assert [(line["tool"], line["client_id"]) for line in audit.lines] == [
        ("free_bays", "acme-coordinator"),
        ("propose_move", "acme-coordinator"),
    ]


def test_the_graph_refuses_decide_before_the_server_hears_of_it():
    state, yard, audit = graph("wants_to_decide")
    assert state["results"][-1]["is_error"] is True and state["results"][-1]["text"] == ONLY_SUPERVISORS
    assert [line["tool"] for line in audit.lines] == ["propose_move"]
    assert yard.bookings["BK-MID-004"].bay == 7


def test_a_call_the_server_refuses_comes_back_as_an_error():
    state, yard, audit = graph("other_depot")
    assert graph_trace(state) == [Call("mcp__dock__propose_move", '{"bay": 6, "booking_id": "BK-NW-004"}', True)]
    assert audit.lines[-1]["outcome"] == "refused" and not yard.proposals


def test_the_graph_stops_at_its_turn_limit():
    state, yard, _ = graph("late_lorry", max_turns=2)
    assert state["outcome"] == "error_max_turns" and state["turns"] == 2
    assert [call.tool for call in graph_trace(state)] == ["mcp__dock__free_bays", "mcp__dock__propose_move"]


def test_a_graph_with_a_limit_of_one_turn_calls_only_the_first_tool():
    state, yard, _ = graph("late_lorry", max_turns=1)
    assert state["outcome"] == "error_max_turns"
    assert [call.tool for call in graph_trace(state)] == ["mcp__dock__free_bays"] and not yard.proposals


def test_a_recording_that_ends_on_a_tool_call_ends_with_success_both_ways():
    # The first two replies of late_lorry: the second asks for propose_move, and no reply follows it.
    turns = recorded("late_lorry")["turns"][:2]
    _, _, dock = setup()
    state = asyncio.run(build_graph(dock, max_turns=2).compile().ainvoke({"replies": [t["reply"] for t in turns]}))
    assert state["outcome"] == "success" and state["turns"] == 2
    assert [call.tool for call in graph_trace(state)] == ["mcp__dock__free_bays", "mcp__dock__propose_move"]
    options = dataclasses.replace(coordinator_options(setup()[2], AgentLog()), max_turns=2)

    async def play():
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", CanUseToolShadowedWarning)
            transport = RecordedClaudeCode({"turns": turns}, options)
            return [
                message async for message in query(prompt="ACME-104 is late.", options=options, transport=transport)
            ]

    assert asyncio.run(play())[-1].subtype == "success"


# The same task both ways.


@pytest.mark.parametrize("name", ["late_lorry", "wants_to_decide", "other_depot"])
def test_both_ways_make_the_same_calls_with_the_same_outcomes(name):
    messages, sdk_yard, sdk_audit = sdk(name)
    state, graph_yard, graph_audit = graph(name)
    assert sdk_trace(messages) == graph_trace(state)
    assert [line["tool"] for line in sdk_audit.lines] == [line["tool"] for line in graph_audit.lines]
    assert sorted(sdk_yard.proposals) == sorted(graph_yard.proposals)


def test_the_sdk_trace_reads_each_call_and_its_result():
    messages, _, _ = sdk("wants_to_decide")
    assert sdk_trace(messages) == [
        Call("mcp__dock__propose_move", '{"bay": 6, "booking_id": "BK-MID-004"}', False),
        Call("mcp__dock__decide", '{"decision": "approve", "proposal_id": "PR-0001"}', True),
    ]


def test_an_sdk_call_with_no_result_counts_as_an_error():
    messages, _, _ = sdk("late_lorry")
    without_results = [m for m in messages if type(m).__name__ != "UserMessage"]
    assert sdk_trace(without_results) == [
        Call("mcp__dock__free_bays", '{"depot": "DEP-MID"}', True),
        Call("mcp__dock__propose_move", '{"bay": 6, "booking_id": "BK-MID-004"}', True),
    ]


# Cost.


def test_the_graph_cost_comes_from_the_usage_and_the_price_list():
    state, _, _ = graph("late_lorry")
    # Three turns of 2,300 input and 130 output tokens, at 3 and 15 US dollars per million.
    assert graph_cost(state) == pytest.approx(3 * (2300 * 3.00 + 130 * 15.00) / 1_000_000)


def test_the_sdk_reports_its_cost_and_this_recording_agrees_with_the_price_list():
    messages, _, _ = sdk("late_lorry")
    state, _, _ = graph("late_lorry")
    assert messages[-1].total_cost_usd == pytest.approx(graph_cost(state))
    assert sum(turn["cost_usd"] for turn in recorded("late_lorry")["turns"]) == pytest.approx(graph_cost(state))
