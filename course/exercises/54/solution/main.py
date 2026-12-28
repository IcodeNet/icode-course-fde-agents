"""Step 5.3: permissions and hooks. Code, not the model, decides what the coordinator may do, and every tool call it
makes gets one line in the agent's own log.

Everything runs offline: the dock server runs in this program, and `RecordedClaudeCode` (replay.py) plays a recorded
session in Claude Code's place. Run it with `python main.py`.
"""

import asyncio
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from claude_agent_sdk import (
    ClaudeAgentOptions,
    HookCallback,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    PermissionMode,
    PermissionResult,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    ToolPermissionContext,
    query,
)
from mcp.server.mcpserver import MCPServer

from audit import AuditLog
from dock import sample_yard
from dock_server import in_process, make_dock_server, signed_in
from replay import RecordedClaudeCode, recorded

BRIEF = (
    "You are the depot coordinator for Acme Freight, an invented UK haulier with two depots, DEP-MID (the Midlands "
    "hub) and DEP-NW (the North West hub). When a lorry runs late, find a free bay and propose the move for a "
    "supervisor to decide. You never decide a proposal. Never repeat a driver's name."
)
# The dock server's tools by tier, as the model names them (step 5.2).
READ_TOOLS = ("mcp__dock__free_bays", "mcp__dock__whoami")
DRAFT_TOOLS = ("mcp__dock__propose_move",)
ACT_TOOLS = ("mcp__dock__decide",)
SUPERVISOR_TOOLS = ("mcp__dock__waiting", "mcp__dock__decide")  # kept out of the model's view, as in step 5.2
# The typed arguments a log line may keep, each with the check of its type. The hooks see a call before the server
# checks it, so a model can put any text in any field, such as a note in "decision"; a value that fails its check is
# left out of the line.
LOGGED_ARGUMENTS: dict[str, Callable[[Any], bool]] = {
    "depot": lambda value: value in ("DEP-MID", "DEP-NW"),
    "booking_id": lambda value: isinstance(value, str) and re.fullmatch(r"BK-(MID|NW)-\d{3}", value) is not None,
    "bay": lambda value: type(value) is int and 1 <= value <= 8,
    "proposal_id": lambda value: isinstance(value, str) and re.fullmatch(r"PR-\d{4,}", value) is not None,
    "decision": lambda value: value in ("approve", "reject"),
}
ONLY_SUPERVISORS = "Only a supervisor decides a proposal, on the supervisors' screen. Propose the move instead."
Outcome = Literal["done", "refused", "failed"]


@dataclass
class AgentLog:
    """The agent's own log: one line per tool call, kept once per tool_use_id, so a second delivery of the same event
    writes nothing more."""

    lines: list[dict[str, Any]] = field(default_factory=list)
    seen: set[str] = field(default_factory=set)

    def write(self, line: dict[str, Any]) -> None:
        if line["tool_use_id"] in self.seen:
            return
        self.seen.add(line["tool_use_id"])
        self.lines.append(line)


def agent_line(tool: str, tool_use_id: str, tool_input: dict[str, Any], outcome: Outcome, at: float) -> dict[str, Any]:
    """One line: "at" (the time in UTC, to the second, as ISO 8601), "tool", "tool_use_id", "arguments" (only the keys
    in LOGGED_ARGUMENTS, in that order, and only a value that passes its key's check) and "outcome"."""
    return {
        "at": datetime.fromtimestamp(at, UTC).replace(microsecond=0).isoformat(),
        "tool": tool,
        "tool_use_id": tool_use_id,
        "arguments": {
            key: tool_input[key]
            for key, valid in LOGGED_ARGUMENTS.items()
            if key in tool_input and valid(tool_input[key])
        },
        "outcome": outcome,
    }


def make_check_tool(
    log: AgentLog, now: Callable[[], float]
) -> Callable[[str, dict[str, Any], ToolPermissionContext], Any]:
    """The can_use_tool callback, for a tool call that no rule has allowed:

    - a tool in READ_TOOLS or DRAFT_TOOLS: PermissionResultAllow();
    - a tool in ACT_TOOLS: PermissionResultDeny(message=ONLY_SUPERVISORS);
    - any other tool: PermissionResultDeny(message="<tool> is not one of the coordinator's tools.").

    Every refusal writes a "refused" line for context.tool_use_id, at now().
    """

    async def check_tool(tool: str, tool_input: dict[str, Any], context: ToolPermissionContext) -> PermissionResult:
        if tool in READ_TOOLS or tool in DRAFT_TOOLS:
            return PermissionResultAllow()
        message = ONLY_SUPERVISORS if tool in ACT_TOOLS else f"{tool} is not one of the coordinator's tools."
        log.write(agent_line(tool, context.tool_use_id or "", tool_input, "refused", now()))
        return PermissionResultDeny(message=message)

    return check_tool


def make_refuse_act(log: AgentLog, now: Callable[[], float]) -> HookCallback:
    """A PreToolUse hook. For a tool in ACT_TOOLS: write a "refused" line and return
    {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
    "permissionDecisionReason": ONLY_SUPERVISORS}}. For any other tool: {} (no opinion; the permission rules decide)."""

    async def refuse_act(hook_input: HookInput, tool_use_id: str | None, context: HookContext) -> HookJSONOutput:
        tool = str(hook_input.get("tool_name", ""))
        if tool not in ACT_TOOLS:
            return {}
        tool_input = dict(hook_input.get("tool_input") or {})  # type: ignore[call-overload]
        log.write(agent_line(tool, tool_use_id or "", tool_input, "refused", now()))
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": ONLY_SUPERVISORS,
            }
        }

    return refuse_act


def make_record_outcome(log: AgentLog, now: Callable[[], float]) -> HookCallback:
    """A hook for PostToolUse ("done") and PostToolUseFailure ("failed"), told apart by hook_input["hook_event_name"]:
    write the line and return {}. A PostToolUse whose hook_input["tool_response"] is a dict with "isError" or
    "is_error" true is "failed" too: which event carries an MCP error result is this course's model, not a checked
    fact about Claude Code, so the hook reads the flag either way."""

    async def record_outcome(hook_input: HookInput, tool_use_id: str | None, context: HookContext) -> HookJSONOutput:
        outcome: Outcome = "failed" if hook_input["hook_event_name"] == "PostToolUseFailure" else "done"
        response = hook_input.get("tool_response")
        if isinstance(response, dict) and (response.get("isError") or response.get("is_error")):
            outcome = "failed"  # an MCP error result, delivered as PostToolUse
        tool_input = dict(hook_input.get("tool_input") or {})  # type: ignore[call-overload]
        log.write(agent_line(str(hook_input.get("tool_name", "")), tool_use_id or "", tool_input, outcome, now()))
        return {}

    return record_outcome


def coordinator_options(
    dock: MCPServer, log: AgentLog, now: Callable[[], float] = time.time, permission_mode: PermissionMode = "default"
) -> ClaudeAgentOptions:
    """The coordinator with code deciding what it may do:

    - system_prompt BRIEF, tools [], setting_sources [], max_turns 8, max_budget_usd 0.50,
      mcp_servers {"dock": in_process(dock)}, disallowed_tools SUPERVISOR_TOOLS, permission_mode as given;
    - allowed_tools READ_TOOLS only, so propose_move reaches can_use_tool;
    - can_use_tool make_check_tool(log, now);
    - hooks: "PreToolUse" one HookMatcher (no matcher, so every tool) with make_refuse_act(log, now) and
      on_failure="block", so a hook that fails refuses the call; "PostToolUse" and "PostToolUseFailure" one
      HookMatcher each with make_record_outcome(log, now).
    """
    record = make_record_outcome(log, now)
    return ClaudeAgentOptions(
        system_prompt=BRIEF,
        tools=[],
        setting_sources=[],
        max_turns=8,
        max_budget_usd=0.50,
        mcp_servers={"dock": in_process(dock)},
        disallowed_tools=list(SUPERVISOR_TOOLS),
        permission_mode=permission_mode,
        allowed_tools=list(READ_TOOLS),
        can_use_tool=make_check_tool(log, now),
        hooks={
            "PreToolUse": [HookMatcher(hooks=[make_refuse_act(log, now)], on_failure="block")],
            "PostToolUse": [HookMatcher(hooks=[record])],
            "PostToolUseFailure": [HookMatcher(hooks=[record])],
        },
    )


async def show() -> None:
    yard, audit, log = sample_yard(), AuditLog(), AgentLog()
    options = coordinator_options(make_dock_server(yard, audit), log)
    signed_in("acme-coordinator", "dock:read dock:propose", "DEP-MID", "acme-coordinator")
    for name in ("late_lorry", "wants_to_decide"):
        transport = RecordedClaudeCode(recorded(name), options)
        async for message in query(prompt="ACME-104 is late. Re-plan its bay.", options=options, transport=transport):
            if isinstance(message, ResultMessage):
                print(f"{name}: {message.subtype}. What happened: {', '.join(transport.events)}")
    for line in log.lines:
        print("  agent log:", line)
    print("BK-MID-004 is at bay", yard.bookings["BK-MID-004"].bay, "| proposals:", sorted(yard.proposals))


if __name__ == "__main__":
    asyncio.run(show())
