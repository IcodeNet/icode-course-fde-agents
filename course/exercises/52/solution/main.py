"""Step 5.2: your tools and your server. The coordinator gets an in-process telematics tool and the depot's dock
server, under the names the model sees them by.

Everything runs offline: the dock server runs in this program, and `RecordedClaudeCode` (replay.py) plays a recorded
session in Claude Code's place. Run it with `python main.py`.
"""

import asyncio
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    McpSdkServerConfig,
    ResultMessage,
    ToolAnnotations,
    ToolUseBlock,
    create_sdk_mcp_server,
    query,
    tool,
)
from mcp.server.mcpserver import MCPServer

from audit import AuditLog
from dock import sample_yard
from dock_server import in_process, make_dock_server, signed_in
from replay import RecordedClaudeCode, recorded
from telematics import FEED, Position

BRIEF = (
    "You are the depot coordinator for Acme Freight, an invented UK haulier with two depots, DEP-MID (the Midlands "
    "hub) and DEP-NW (the North West hub). When a lorry runs late, find when it will arrive, find a free bay, and "
    "propose the move for a supervisor to decide. You never decide a proposal. Never repeat a driver's name."
)
# The vehicle id on a booking: ACME- and three digits.
VEHICLE = {"type": "string", "pattern": r"^ACME-\d{3}$", "description": "The lorry's vehicle id, such as ACME-104."}
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


def make_telematics_server(feed: dict[str, Position]) -> McpSdkServerConfig:
    """An in-process MCP server, create_sdk_mcp_server("telematics", "1.0.0", tools=[...]), with one tool made with
    @tool:

    - lorry_eta, "Where a lorry is now and when it is expected at its depot.", input schema
      {"type": "object", "properties": {"vehicle": VEHICLE}, "required": ["vehicle"], "additionalProperties": False},
      annotations READ_ONLY. It returns one text block, the JSON of vehicle, road, expected and minutes_late (never
      the driver). A vehicle not on the feed returns is_error True and the text
      "No lorry <vehicle> on the feed. Check the vehicle id on the booking."
    """
    schema = {
        "type": "object",
        "properties": {"vehicle": VEHICLE},
        "required": ["vehicle"],
        "additionalProperties": False,
    }

    @tool("lorry_eta", "Where a lorry is now and when it is expected at its depot.", schema, annotations=READ_ONLY)
    async def lorry_eta(args: dict[str, Any]) -> dict[str, Any]:
        position = feed.get(args["vehicle"])
        if position is None:
            text = f"No lorry {args['vehicle']} on the feed. Check the vehicle id on the booking."
            return {"content": [{"type": "text", "text": text}], "is_error": True}
        facts = {
            "vehicle": position.vehicle,
            "road": position.road,
            "expected": position.expected,
            "minutes_late": position.minutes_late,
        }
        return {"content": [{"type": "text", "text": json.dumps(facts)}]}

    return create_sdk_mcp_server("telematics", "1.0.0", tools=[lorry_eta])


def full_name(server: str, tool_name: str) -> str:
    """The name the model and the options use for a tool on an MCP server: mcp__<server>__<tool>, where <server> is
    the server's key in mcp_servers."""
    return f"mcp__{server}__{tool_name}"


def coordinator_options(dock: MCPServer, feed: dict[str, Position]) -> ClaudeAgentOptions:
    """Step 5.1's options (system_prompt BRIEF, tools [], setting_sources [], permission_mode "dontAsk", max_turns 8,
    max_budget_usd 0.50) with two servers:

    - mcp_servers {"telematics": make_telematics_server(feed), "dock": in_process(dock)};
    - allowed_tools: telematics' lorry_eta and the dock's free_bays, whoami and propose_move, by full name, in that
      order: the read and draft tools, which the coordinator's token may call;
    - disallowed_tools: the dock's waiting and decide, by full name: supervisors' tools, kept out of the model's view.
    """
    return ClaudeAgentOptions(
        system_prompt=BRIEF,
        tools=[],
        setting_sources=[],
        permission_mode="dontAsk",
        max_turns=8,
        max_budget_usd=0.50,
        mcp_servers={"telematics": make_telematics_server(feed), "dock": in_process(dock)},
        allowed_tools=[
            full_name("telematics", "lorry_eta"),
            full_name("dock", "free_bays"),
            full_name("dock", "whoami"),
            full_name("dock", "propose_move"),
        ],
        disallowed_tools=[full_name("dock", "waiting"), full_name("dock", "decide")],
    )


def remote_dock_config(folder: Path, url: str, token: str) -> Path:
    """The dock server at a customer: a remote server over HTTP, written to folder / "mcp.json" as
    {"mcpServers": {"dock": {"type": "http", "url": url, "headers": {"Authorization": "Bearer <token>"}}}}.

    The config goes into a new file in the same folder, made by tempfile.mkstemp, which only its owner can read and
    write (mode 0o600); then os.replace puts it in place of mcp.json, so whoever had an old mcp.json open never sees
    the token. On a failure the new file is deleted. The mode is POSIX only: on Windows the file gets the folder's
    access rules (ACL), and this function sets none, so keep the folder readable by the agent's account only.
    Pass the path as mcp_servers=str(path): a dict of servers, or a string of JSON, would put the token on Claude
    Code's command line. Returns the path.
    """
    path = folder / "mcp.json"
    config = {"mcpServers": {"dock": {"type": "http", "url": url, "headers": {"Authorization": f"Bearer {token}"}}}}
    descriptor, temporary = tempfile.mkstemp(dir=folder, prefix=".mcp-", suffix=".json")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            json.dump(config, file)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return path


def describe(options: ClaudeAgentOptions) -> dict[str, Any]:
    """What a log may say about a run's set-up: "servers", "allowed_tools", "disallowed_tools" and "permission_mode".
    "servers" is each server's key and its type when mcp_servers is a dict; {"file": that path} when it is a Path, or
    a string that does not start with "{" (after any spaces); and {"inline": "hidden"} when it is a string of JSON,
    which the SDK also accepts and which holds the servers' headers. Never a server's headers, URL query or instance:
    a header can hold a token."""
    servers: dict[str, Any]
    if isinstance(options.mcp_servers, dict):
        servers = {name: config.get("type", "stdio") for name, config in options.mcp_servers.items()}
    elif isinstance(options.mcp_servers, Path) or not options.mcp_servers.lstrip().startswith("{"):
        servers = {"file": str(options.mcp_servers)}
    else:
        servers = {"inline": "hidden"}  # the servers' config as JSON, headers and tokens included
    return {
        "servers": servers,
        "allowed_tools": list(options.allowed_tools),
        "disallowed_tools": list(options.disallowed_tools),
        "permission_mode": options.permission_mode,
    }


async def show() -> None:
    yard, audit = sample_yard(), AuditLog()
    options = coordinator_options(make_dock_server(yard, audit), FEED)
    # In this program the dock server trusts whoever the program says is signed in, as Module 4's tests do. At a
    # customer it is a remote server that checks the coordinator's own token (Module 2).
    signed_in("acme-coordinator", "dock:read dock:propose", "DEP-MID", "acme-coordinator")
    print("Set-up:", json.dumps(describe(options)))
    async for message in query(prompt="ACME-104 is late. Re-plan its bay.", options=options,
                               transport=RecordedClaudeCode(recorded("late_lorry"), options)):  # fmt: skip
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, ToolUseBlock):
                    print("The model calls", block.name, block.input)
        elif isinstance(message, ResultMessage):
            print("Result:", message.subtype, "| BK-MID-004 is still at bay", yard.bookings["BK-MID-004"].bay)
    for line in audit.lines:
        print("  dock audit:", line)


if __name__ == "__main__":
    asyncio.run(show())
