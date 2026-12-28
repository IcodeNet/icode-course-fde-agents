"""The coordinator's in-process telematics tool, as step 5.2 builds it. Given."""

import json
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, ToolAnnotations, create_sdk_mcp_server, tool

from telematics import Position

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
