"""Step 6.1: sub-agents. The coordinator hands the question "why is this lorry late, and where can it go?" to a
narrow helper, the delay analyst, which has read-only tools and its own context, and gets back only its report.

Everything runs offline: the dock server runs in this program, and `RecordedClaudeCode` (replay.py) plays a recorded
session, the analyst's turns included, in Claude Code's place. Run it with `python main.py`.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field

from claude_agent_sdk import (
    AgentDefinition,
    AssistantMessage,
    ClaudeAgentOptions,
    Message,
    ResultMessage,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
    query,
)
from mcp.server.mcpserver import MCPServer

from audit import AuditLog
from dock import sample_yard
from dock_server import in_process, make_dock_server, signed_in
from replay import RecordedClaudeCode, recorded
from telematics import FEED, Position
from telematics_server import full_name, make_telematics_server

BRIEF = (
    "You are the depot coordinator for Acme Freight, an invented UK haulier with two depots, DEP-MID (the Midlands "
    "hub) and DEP-NW (the North West hub). When a lorry runs late, ask the delay-analyst agent when it will arrive "
    "and which bays are free, then propose the move for a supervisor to decide. You never decide a proposal."
)
ANALYST = "delay-analyst"  # the sub-agent's name, as the model asks for it
ANALYST_DESCRIPTION = (
    "Use when a lorry is late: finds where it is, when it will reach its depot and which bays are free there. "
    "Read-only: it changes nothing."
)
ANALYST_BRIEF = (
    "You are Acme Freight's delay analyst. For the lorry you are asked about, find where it is and when it will "
    "reach its depot, then which bays are free there. Reply in two sentences: the road, the expected time and the "
    "minutes late, then the free bays. Never name a driver. You change nothing."
)
ANALYST_TURNS = 4  # the analyst's own turn limit: two reads and a report, with one turn to spare
READ_TOOLS = (full_name("telematics", "lorry_eta"), full_name("dock", "free_bays"))
DRAFT_TOOLS = (full_name("dock", "propose_move"),)
SUPERVISOR_TOOLS = (full_name("dock", "waiting"), full_name("dock", "decide"))  # kept out of view, as in step 5.2
AGENT_TOOL = "Agent"  # Claude Code's own tool that runs a sub-agent


@dataclass
class AnalystRun:
    """What one sub-agent call did, read from the messages: the tools it called, the ones refused, and the report
    the coordinator got back."""

    tools_called: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)
    report: str = ""
    is_error: bool = True


def delay_analyst() -> AgentDefinition:
    """The delay analyst: AgentDefinition with description ANALYST_DESCRIPTION, prompt ANALYST_BRIEF, tools
    READ_TOOLS only (as a list), model "inherit" (the coordinator's model) and maxTurns ANALYST_TURNS."""
    return AgentDefinition(
        description=ANALYST_DESCRIPTION,
        prompt=ANALYST_BRIEF,
        tools=list(READ_TOOLS),
        model="inherit",
        maxTurns=ANALYST_TURNS,
    )


def coordinator_options(dock: MCPServer, feed: dict[str, Position]) -> ClaudeAgentOptions:
    """Step 5.2's coordinator with a helper:

    - system_prompt BRIEF, setting_sources [], permission_mode "dontAsk", max_turns 8, max_budget_usd 0.50;
    - tools [AGENT_TOOL]: of Claude Code's own tools, only the one that runs a sub-agent;
    - mcp_servers {"telematics": make_telematics_server(feed), "dock": in_process(dock)};
    - allowed_tools READ_TOOLS, then DRAFT_TOOLS, then AGENT_TOOL; disallowed_tools SUPERVISOR_TOOLS;
    - agents {ANALYST: delay_analyst()}.
    """
    return ClaudeAgentOptions(
        system_prompt=BRIEF,
        tools=[AGENT_TOOL],
        setting_sources=[],
        permission_mode="dontAsk",
        max_turns=8,
        max_budget_usd=0.50,
        mcp_servers={"telematics": make_telematics_server(feed), "dock": in_process(dock)},
        allowed_tools=[*READ_TOOLS, *DRAFT_TOOLS, AGENT_TOOL],
        disallowed_tools=list(SUPERVISOR_TOOLS),
        agents={ANALYST: delay_analyst()},
    )


def result_text(block: ToolResultBlock) -> str:
    """A tool result's text: its content when that is a string, or its text blocks joined by new lines. Given."""
    if isinstance(block.content, str):
        return block.content
    return "\n".join(str(item.get("text", "")) for item in block.content or [] if item.get("type") == "text")


def analyst_run(messages: Sequence[Message], agent_call_id: str) -> AnalystRun:
    """What the sub-agent started by the Agent call `agent_call_id` did:

    - tools_called: the name of every ToolUseBlock in an AssistantMessage whose parent_tool_use_id is agent_call_id,
      in order; refused: those whose ToolResultBlock, in a UserMessage with the same parent, has is_error;
    - report and is_error: from the ToolResultBlock whose tool_use_id is agent_call_id, in a UserMessage with no
      parent (the coordinator's own context), its text (result_text) and bool(is_error). With no such result, the
      report stays "" and is_error True.
    """
    run = AnalystRun()
    names: dict[str, str] = {}
    for message in messages:
        if isinstance(message, AssistantMessage) and message.parent_tool_use_id == agent_call_id:
            for block in message.content:
                if isinstance(block, ToolUseBlock):
                    names[block.id] = block.name
                    run.tools_called.append(block.name)
        elif isinstance(message, UserMessage) and isinstance(message.content, list):
            for block in message.content:
                if not isinstance(block, ToolResultBlock):
                    continue
                if message.parent_tool_use_id == agent_call_id and block.is_error and block.tool_use_id in names:
                    run.refused.append(names[block.tool_use_id])
                elif message.parent_tool_use_id is None and block.tool_use_id == agent_call_id:
                    run.report, run.is_error = result_text(block), bool(block.is_error)
    return run


def seen_by_coordinator(messages: Sequence[Message]) -> list[str]:
    """The text of every tool result in the coordinator's own context, in order: each ToolResultBlock (result_text)
    in a UserMessage whose parent_tool_use_id is None. A sub-agent's results are not in it."""
    return [
        result_text(block)
        for message in messages
        if isinstance(message, UserMessage) and message.parent_tool_use_id is None and isinstance(message.content, list)
        for block in message.content
        if isinstance(block, ToolResultBlock)
    ]


async def show() -> None:
    yard, audit = sample_yard(), AuditLog()
    options = coordinator_options(make_dock_server(yard, audit), FEED)
    signed_in("acme-coordinator", "dock:read dock:propose", "DEP-MID", "acme-coordinator")
    messages: list[Message] = []
    transport = RecordedClaudeCode(recorded("late_lorry"), options)
    async for message in query(prompt="ACME-104 is late. Re-plan its bay.", options=options, transport=transport):
        messages.append(message)
    run = analyst_run(messages, "toolu_acme_6001")
    print("What happened:", ", ".join(transport.events))
    print("The analyst called:", run.tools_called, "| its report:", run.report)
    print("What the coordinator saw:", seen_by_coordinator(messages))
    result = next(m for m in messages if isinstance(m, ResultMessage))
    print("Result:", result.subtype, "| proposals:", sorted(yard.proposals), "| BK-MID-004 at bay",
          yard.bookings["BK-MID-004"].bay)  # fmt: skip


if __name__ == "__main__":
    asyncio.run(show())
