"""Step 5.4: LangGraph or the Agent SDK. The same depot task both ways, on the same recorded replies, compared.

Everything runs offline: the dock server runs in this program; `RecordedClaudeCode` (replay.py) plays the recording
in Claude Code's place, and the graph's model node plays the same replies. Run it with `python main.py`.
"""

import asyncio
import json
import warnings
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, TypedDict, cast

from claude_agent_sdk import (
    AssistantMessage,
    CanUseToolShadowedWarning,
    Message,
    ResultMessage,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
    query,
)
from langgraph.graph import END, START, StateGraph
from mcp import Client
from mcp.server.mcpserver import MCPServer

from audit import AuditLog
from coordinator import ACT_TOOLS, DRAFT_TOOLS, ONLY_SUPERVISORS, READ_TOOLS, AgentLog, coordinator_options
from dock import sample_yard
from dock_server import make_dock_server, signed_in
from replay import RecordedClaudeCode, recorded

# Invented prices for the exercise, in US dollars per million tokens. Real prices are on the provider's price list.
PRICE_PER_MILLION = {"input_tokens": 3.00, "output_tokens": 15.00}
PROMPT = "ACME-104 is late. Re-plan its bay."


@dataclass(frozen=True)
class Call:
    """One tool call and how it ended, the same shape for both ways."""

    tool: str  # as the model names it, such as mcp__dock__propose_move
    arguments: str  # the arguments as JSON with sorted keys, so two runs compare as text
    is_error: bool


class GraphRun(TypedDict, total=False):
    """The graph's state."""

    replies: list[dict[str, Any]]  # the recorded model replies still to play
    played: list[dict[str, Any]]  # the replies played, in order
    results: list[dict[str, Any]]  # tool results: {"tool_use_id", "tool", "input", "is_error", "text"}
    turns: int
    outcome: str  # "success" or "error_max_turns"


def policy(tool: str) -> str | None:
    """Step 5.3's rules for one tool, as a plain function: None when the coordinator may call it, or the reason it may
    not. Given."""
    if tool in ACT_TOOLS:
        return ONLY_SUPERVISORS
    if tool in READ_TOOLS or tool in DRAFT_TOOLS:
        return None
    return f"{tool} is not one of the coordinator's tools."


def node(action: Any) -> Any:
    """A node's function, as add_node takes it, unchanged: LangGraph 1.3.6's type hints for add_node do not accept a
    plain async function under mypy --strict. Given."""
    return action


def build_graph(dock: MCPServer, max_turns: int = 8) -> StateGraph[GraphRun]:
    """The depot task as a LangGraph graph, the loop that Claude Code runs for the Agent SDK, written out:

    - "model": if no reply is left, set outcome "success" (a recording may end on a tool call, and the recorded
      player ends that run with "success" too); otherwise, if turns has reached max_turns, set outcome
      "error_max_turns"; otherwise take the first of replies, add it to played and add one to turns.
    - "tools": for each tool_use block of the last reply played, in order: policy(name); when it refuses, a result
      with is_error True and the reason as text, and no call; otherwise call the tool on `dock` through
      Client(dock), by its name without the "mcp__dock__" prefix, and keep is_error and the text of the result.
    - Edges: START to "model"; from "model" to "tools" when the reply has a tool_use block and no outcome is set,
      otherwise to END (with outcome "success" when none is set); from "tools" back to "model".
    """
    graph: StateGraph[GraphRun] = StateGraph(GraphRun)

    async def model(state: GraphRun) -> GraphRun:
        replies = list(state.get("replies", []))
        if not replies:
            return {"outcome": "success"}  # the recording ends on a tool call, as the player's run can
        if state.get("turns", 0) >= max_turns:
            return {"outcome": "error_max_turns"}
        reply = replies.pop(0)
        return {"replies": replies, "played": [*state.get("played", []), reply], "turns": state.get("turns", 0) + 1}

    async def tools(state: GraphRun) -> GraphRun:
        results = list(state.get("results", []))
        for block in state["played"][-1]["content"]:
            if block["type"] != "tool_use":
                continue
            found = {"tool_use_id": block["id"], "tool": block["name"], "input": block["input"]}
            reason = policy(block["name"])
            if reason is not None:
                results.append({**found, "is_error": True, "text": reason})
                continue
            async with Client(dock) as client:
                answer = await client.call_tool(block["name"].removeprefix("mcp__dock__"), block["input"])
            text = "\n".join(getattr(item, "text", "") for item in answer.content)
            results.append({**found, "is_error": bool(answer.is_error), "text": text})
        return {"results": results}

    def after_model(state: GraphRun) -> str:
        if state.get("outcome"):
            return END
        if any(block["type"] == "tool_use" for block in state["played"][-1]["content"]):
            return "tools"
        return "finish"

    async def finish(state: GraphRun) -> GraphRun:
        return {"outcome": "success"}

    graph.add_node("model", node(model))
    graph.add_node("tools", node(tools))
    graph.add_node("finish", node(finish))
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", after_model, ["tools", "finish", END])
    graph.add_edge("tools", "model")
    graph.add_edge("finish", END)
    return graph


def as_json(arguments: dict[str, Any]) -> str:
    return json.dumps(arguments, sort_keys=True)


def sdk_trace(messages: Sequence[Message]) -> list[Call]:
    """The Agent SDK run's tool calls, in order: each ToolUseBlock of an AssistantMessage, with is_error from the
    ToolResultBlock (in a later UserMessage) whose tool_use_id matches. A call with no result counts as an error."""
    uses: list[ToolUseBlock] = []
    errors: dict[str, bool] = {}
    for message in messages:
        if isinstance(message, AssistantMessage):
            uses += [block for block in message.content if isinstance(block, ToolUseBlock)]
        elif isinstance(message, UserMessage) and isinstance(message.content, list):
            for block in message.content:
                if isinstance(block, ToolResultBlock):
                    errors[block.tool_use_id] = bool(block.is_error)
    return [Call(use.name, as_json(use.input), errors.get(use.id, True)) for use in uses]


def graph_trace(state: GraphRun) -> list[Call]:
    """The graph run's tool calls, in order, from state["results"], in the same shape."""
    return [Call(found["tool"], as_json(found["input"]), bool(found["is_error"])) for found in state.get("results", [])]


def graph_cost(state: GraphRun) -> float:
    """What the graph run's model turns cost: for each reply played, its usage's input_tokens and output_tokens, each
    times its PRICE_PER_MILLION and divided by a million, summed, rounded to 6 places. LangGraph reports no cost: the
    usage is all a provider returns, and the price list is ours to keep."""
    total = 0.0
    for reply in state.get("played", []):
        usage = reply.get("usage", {})
        total += sum(usage.get(kind, 0) * price for kind, price in PRICE_PER_MILLION.items()) / 1_000_000
    return round(total, 6)


async def run_sdk(name: str, dock: MCPServer) -> tuple[list[Message], AgentLog]:
    """Step 5.3's coordinator on one recorded session. Given."""
    log = AgentLog()
    options = coordinator_options(dock, log)
    messages: list[Message] = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CanUseToolShadowedWarning)  # step 5.3 explains it: the read tools, on purpose
        async for message in query(
            prompt=PROMPT, options=options, transport=RecordedClaudeCode(recorded(name), options)
        ):
            messages.append(message)
    return messages, log


async def run_graph(name: str, dock: MCPServer, max_turns: int = 8) -> GraphRun:
    """The graph on the same recorded replies. Given."""
    replies = [turn["reply"] for turn in recorded(name)["turns"]]
    state = await build_graph(dock, max_turns).compile().ainvoke({"replies": replies})
    return cast(GraphRun, state)


async def show() -> None:
    signed_in("acme-coordinator", "dock:read dock:propose", "DEP-MID", "acme-coordinator")
    for name in ("late_lorry", "wants_to_decide"):
        sdk_yard, graph_yard = sample_yard(), sample_yard()
        messages, _ = await run_sdk(name, make_dock_server(sdk_yard, AuditLog()))
        state = await run_graph(name, make_dock_server(graph_yard, AuditLog()))
        same = sdk_trace(messages) == graph_trace(state)
        result = next(m for m in messages if isinstance(m, ResultMessage))
        print(f"{name}: the same calls both ways: {same}")
        for call in graph_trace(state):
            print("  ", call.tool, call.arguments, "refused or failed" if call.is_error else "done")
        print(f"   Agent SDK: cost reported {result.total_cost_usd} | LangGraph: cost from usage {graph_cost(state)}")


if __name__ == "__main__":
    asyncio.run(show())
